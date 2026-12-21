"""Shared runtime lifecycle, session authentication and control dispatch."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import datetime, timezone
import logging
import secrets
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.core import callback

from .const import (
    CMD_BRIGHTNESS,
    Brightness,
    CMD_SOUND_MODE,
    CMD_POWER,
    CMD_SOURCE,
    CMD_VOLUME,
    Source,
    CMD_XUPMIX,
    GROUP_CAPABILITIES,
    GROUP_CONTROL,
    GROUP_INFO,
    INFO_AUTO_STANDBY,
    INFO_BRIGHTNESS,
    INFO_MODEL,
    INFO_MUTE,
    INFO_POWER,
    INFO_PROMPT_SOUND,
    INFO_PROTOCOL,
    INFO_SCREEN_TIMEOUT,
    INFO_SOUND_MODE,
    INFO_SOURCE,
    INFO_TONE,
    INFO_VOLUME,
    INFO_XUPMIX,
    Feature,
    TRANSPORT_COMMON,
)
from .audio import AdvancedAudioMixin
from .control_adapters import GuardedEchoAdapter, LiveReadbackAdapter
from .device import UltimeaCommandError, UltimeaDevice as BaseUltimeaDevice, UltimeaError
from .profiles import (
    ControlStrategy,
    LEVEL_WIRE_FEATURES, can_write_feature, UltimeaModelProfile,
    decode_source_value, profile_for_model,
    source_value_for_model,
)
from .eq_style import parse_curve_profile
from .protocol import (
    EQ_CUSTOM_PROFILE,
    EQ_STYLE_PROFILE,
    SAFE_CODE_COMMAND,
    build_command,
    build_safe_code_pair,
    UltimeaFrame,
    safe_code_response_complements,
    validate_safe_code_pair,
)

_LOGGER = logging.getLogger(__name__)
_M20_TONE_RETRY_DELAYS = (0.8, 1.5, 3.0)


class UltimeaDevice(AdvancedAudioMixin, BaseUltimeaDevice):
    """ULTIMEA device with deferred startup and profile-driven control."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._sound_mode_lock = asyncio.Lock()
        self._safe_code_lock = asyncio.Lock()
        self._session_generation = 0
        self._input_lock = asyncio.Lock()
        self._live_control_lock = asyncio.Lock()
        self._x40_control_lock = self._live_control_lock
        self._guarded_control_lock = asyncio.Lock()
        self._apollo_control_lock = self._guarded_control_lock
        self._profile_reply_expected: int | None = None
        self._runtime_ready = False
        self._observed_poll_task: asyncio.Task[None] | None = None
        self.observed_poll_attempts = 0
        self.last_observed_poll_success: str | None = None
        self.last_observed_poll_error: str | None = None
        self._safe_code_authenticated = False
        self._safe_code_in_progress = False
        self._safe_code_protocol_checked = False
        self.safe_code_last_request: bytes | None = None
        self.safe_code_last_response: bytes | None = None
        self.safe_code_complement_match: bool | None = None

    @property
    def model_profile(self) -> UltimeaModelProfile:
        return profile_for_model(self.identity.model)

    def restore_capabilities(self, **kwargs: Any) -> None:
        """Restore persisted data and immediately restore verified model features."""
        super().restore_capabilities(**kwargs)
        profile = profile_for_model(self.identity.model)
        self.identity.profile = profile.key
        # Advanced audio capabilities cannot survive a change to an unrelated
        # profile (e.g. a cached Boom X-Upmix capability on a non-Boom D80).
        self.capabilities.features.difference_update(
            {Feature.EQUALIZER, Feature.STYLE, Feature.XUPMIX, *LEVEL_WIRE_FEATURES} - profile.verified_features
        )
        self.capabilities.features.update(profile.verified_features | profile.confirmed_read_features)

    async def async_start(self) -> None:
        """Prime cached reachability without BLE I/O during HA boot."""
        info = bluetooth.async_last_service_info(self.hass, self.address, connectable=True)
        if info is not None:
            self._available = True
            self.rssi = info.rssi
            self.last_seen_name = info.name
            self._async_notify_listeners()

    async def async_post_start(self, *, reprobe_capabilities: bool = True) -> None:
        """Start runtime work and perform the first full refresh after HA started."""
        if self._stopping:
            return
        self._runtime_ready = True
        self._ensure_observed_poll_task()
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = self._async_create_runtime_task(
                self._async_heartbeat_loop(),
                "ULTIMEA unavailable heartbeat",
                eager_start=False,
            )
        if not self._available:
            self._heartbeat_wakeup.set()
            return
        try:
            await self.async_ensure_connected()
            await self.async_refresh_all(reprobe_capabilities=reprobe_capabilities)
        finally:
            self._schedule_disconnect()

    async def async_refresh_all(self, *, reprobe_capabilities: bool = False) -> None:
        """Always finish identity/capability refresh with a complete state snapshot."""
        async with self._refresh_lock:
            await self.async_ensure_connected()
            await self.async_refresh_identity()
            if reprobe_capabilities or not self.capabilities.features:
                await self.async_detect_capabilities()
            await self.async_refresh_state()
            self._async_notify_listeners()
        self._ensure_observed_poll_task()

    @callback
    def async_handle_advertisement(
        self,
        service_info: bluetooth.BluetoothServiceInfoBleak,
        _change: bluetooth.BluetoothChange,
    ) -> None:
        """Refresh after a real unavailable->available transition, never during boot."""
        was_available = self.available
        self._available = True
        self.rssi = service_info.rssi
        self.last_seen_name = service_info.name
        self.last_heartbeat_error = None
        self._heartbeat_wakeup.set()
        self._async_notify_listeners()
        if self._runtime_ready and not self.connected and not self._stopping:
            if self.keep_connected or not was_available:
                self._schedule_connect_and_refresh()

    async def _async_heartbeat_once(self) -> None:
        if not self._runtime_ready:
            return
        await super()._async_heartbeat_once()

    def _observed_poll_enabled(self) -> bool:
        """Use a model-specific fallback only on the confirmed wire family."""
        return (
            self.keep_connected
            and profile_for_model(self.identity.model).poll_observed_state
            and self.identity.protocol_version == 1
            and self.transport == TRANSPORT_COMMON
        )

    def _ensure_observed_poll_task(self) -> None:
        if not self._runtime_ready or self._stopping or not self._observed_poll_enabled():
            return
        if self._observed_poll_task is None or self._observed_poll_task.done():
            self._observed_poll_task = self._async_create_runtime_task(
                self._async_observed_poll_loop(),
                "ULTIMEA observed-state readback",
                eager_start=False,
            )

    async def _async_observed_poll_loop(self) -> None:
        """Low-rate fallback for models that do not push physical-remote changes."""
        while not self._stopping and self._runtime_ready and self._observed_poll_enabled():
            await asyncio.sleep(self.heartbeat_interval)
            await self._async_poll_observed_state_once()

    async def _async_poll_observed_state_once(self) -> None:
        """Refresh only capability-proven core states on an existing connection."""
        def ready() -> bool:
            return (
                self._runtime_ready and not self._stopping
                and self._observed_poll_enabled() and self.connected
                and not self._active_requests
            )

        if not ready() or self._refresh_lock.locked() or self._sound_mode_lock.locked():
            return
        async with self._refresh_lock, self._sound_mode_lock:
            if not ready():
                return
            client = self._client
            generation = self._session_generation
            fields = (
                (Feature.POWER, INFO_POWER),
                (Feature.MUTE, INFO_MUTE),
                (Feature.VOLUME, INFO_VOLUME),
                (Feature.SOURCE, INFO_SOURCE),
                (Feature.SOUND_MODE, INFO_SOUND_MODE),
            )
            # Issue #46: power-off clears observed levels. Retry the captured
            # read-only TONE query while awake only if the cache is missing.
            if self.model_profile.tone_reads_awake_only:
                fields += ((Feature.TONE, INFO_TONE),)
            requested = [(feature, command) for feature, command in fields if self.supports(feature)]
            if not requested:
                return
            self.observed_poll_attempts += 1
            errors: list[str] = []
            successful = 0
            power_confirmed_on = False
            # A single readback batch is not allowed to start a new connection
            # after an old peer disappears. Normal recovery handles reconnect.
            with self._connection_activity():
                for feature, command in requested:
                    if (
                        not self.connected or self._client is not client
                        or generation != self._session_generation or self._stopping
                    ):
                        errors.append("connection_changed")
                        break
                    if feature is Feature.TONE and (
                        not power_confirmed_on or not self._m20_tone_read_needed()
                    ):
                        continue
                    try:
                        data = await self.async_query(GROUP_INFO, command, timeout=1.5)
                        if feature is Feature.TONE:
                            valid = self._decode_audio_levels(feature, data, info=True) is not None
                        else:
                            valid = len(data) == 1 and (
                                feature not in (Feature.POWER, Feature.MUTE) or data[0] in (0, 1)
                            )
                        if not valid:
                            errors.append(f"{feature.value}: invalid or empty reply")
                        else:
                            successful += 1
                            if feature is Feature.POWER:
                                power_confirmed_on = data == b"\x01"
                    except UltimeaError as err:
                        errors.append(f"{feature.value}: {err}")
                if successful:
                    self.last_observed_poll_success = datetime.now(timezone.utc).isoformat()
                self.last_observed_poll_error = "; ".join(errors) or None
                if errors:
                    _LOGGER.debug("ULTIMEA observed-state readback: %s", self.last_observed_poll_error)
            self._async_notify_listeners()

    async def _async_activate_transport(self, transport: str) -> None:
        previous = self._transport
        await super()._async_activate_transport(transport)
        if previous != self._transport:
            self._reset_safe_code_session()

    def _disconnected(self, client: Any) -> None:
        if client is not self._client:
            return
        self._reset_safe_code_session(preserve_mode=True)
        self._notify_uuid = None
        self._write_uuid = None
        super()._disconnected(client)

    async def _async_disconnect_locked(self) -> None:
        # Keep cleanup (including UUID reset) inside the same lock as connect.
        self._reset_safe_code_session(preserve_mode=True)
        await super()._async_disconnect_locked()
        self._notify_uuid = None
        self._write_uuid = None

    async def async_stop(self) -> None:
        self._runtime_ready = False
        if self._observed_poll_task is not None:
            self._observed_poll_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._observed_poll_task
            self._observed_poll_task = None
        await super().async_stop()

    def _reset_safe_code_session(self, *, preserve_mode: bool = False) -> None:
        self._session_generation += 1
        self.state.bluetooth_playing = None
        self._clear_profile_curve()
        # Scalar mode state is last-observed, just like volume and mute.
        # Profiles with editable EQ/Style retain their existing strict
        # invalidation policy; no session-bound curve can survive disconnect.
        if not preserve_mode:
            self.state.audio_levels.clear()
        if not preserve_mode or (not self.model_profile.retain_scalar_mode_on_disconnect
                and (self.supports(Feature.EQUALIZER) or self.supports(Feature.STYLE))):
            self.state.raw_sound_mode = None
            self.state.sound_mode = None
        self._safe_code_authenticated = False
        self._safe_code_in_progress = False
        self._safe_code_protocol_checked = False
        self.safe_code_last_request = None
        self.safe_code_last_response = None
        self.safe_code_complement_match = None

    async def _async_safe_code_handshake(self, *, timeout: float = 2.0) -> None:
        """Complete one handshake per BLE session before any dependent command."""
        async with self._safe_code_lock:
            if self._safe_code_authenticated:
                return
            generation = self._session_generation
            challenge = secrets.randbelow(0x100)
            request = build_safe_code_pair(challenge)
            self.safe_code_last_request = request
            self._safe_code_in_progress = True
            try:
                if not self._safe_code_protocol_checked:
                    protocol_frame = await super()._async_request(
                        GROUP_INFO, INFO_PROTOCOL, expected_data=None,
                        timeout=min(timeout, 1.5),
                    )
                    if protocol_frame.data:
                        self.identity.protocol_version = int.from_bytes(protocol_frame.data, "little")
                    self._safe_code_protocol_checked = True
                frame = await super()._async_request(
                    GROUP_CAPABILITIES, SAFE_CODE_COMMAND, request,
                    expected_data=None, timeout=timeout,
                )
            finally:
                self._safe_code_in_progress = False

            if generation != self._session_generation:
                raise UltimeaCommandError("Bluetooth session changed during safe-code exchange")
            response = frame.data
            self.safe_code_last_response = response
            if not validate_safe_code_pair(response):
                raise UltimeaCommandError("ULTIMEA safe-code response failed pair-integrity validation")
            self.safe_code_complement_match = safe_code_response_complements(challenge, response)
            if not self.safe_code_complement_match:
                _LOGGER.debug(
                    "Valid safe-code pair without observed D80 complement relation: request=%s response=%s",
                    request.hex(" "), response.hex(" "),
                )
            self._safe_code_authenticated = True

    async def _async_request(
        self,
        group: int,
        command: int,
        data: bytes = b"",
        *,
        expected_data: bytes | None,
        timeout: float = 2.0,
    ):
        bootstrap_query = group == GROUP_INFO and command in (INFO_PROTOCOL, INFO_MODEL)
        safe_code_command = group == GROUP_CAPABILITIES and command == SAFE_CODE_COMMAND
        # The idle timeout covers the whole authenticated transaction, not
        # the gaps between safe-code and the actual INFO/CONTROL request.
        with self._connection_activity():
            await self.async_ensure_connected()
            if not bootstrap_query and not safe_code_command:
                await self._async_safe_code_handshake()
            frame = await super()._async_request(
                group, command, data, expected_data=expected_data,
                timeout=timeout,
            )
            if group == GROUP_INFO and command == INFO_PROTOCOL:
                self._safe_code_protocol_checked = True
            return frame

    @property
    def bluetooth_playback_available(self) -> bool:
        return (
            self.model_profile.playback_command is not None
            and self.state.source is Source.BLUETOOTH
            and self.state.power is not False
        )

    async def async_set_source(self, source: Source) -> None:
        async with self._input_lock:
            if self.model_profile.control.strategy is ControlStrategy.LIVE_READBACK:
                await self._async_live_control(
                    Feature.SOURCE, target=source_value_for_model(self.identity.model, source))
                return
            await super().async_set_source(source)

    async def async_set_power(self, enabled: bool) -> None:
        if self.model_profile.control.strategy is ControlStrategy.LIVE_READBACK:
            changed = await self._async_live_control(Feature.POWER, target=int(enabled))
            if changed and enabled:
                self._async_create_runtime_task(
                    self._async_delayed_post_power_refresh(), "ULTIMEA post-power refresh")
            return
        await super().async_set_power(enabled)

    async def async_set_volume(self, raw_volume: int) -> None:
        if (self.model_profile.enforce_raw_volume_ceiling
                and not 0 <= raw_volume <= self.model_profile.raw_volume_ceiling):
            raise UltimeaCommandError("M20 Pro volume is outside the confirmed 0–31 range")
        await super().async_set_volume(raw_volume)

    def _m20_tone_read_needed(self) -> bool:
        return (
            self.model_profile.tone_reads_awake_only
            and self.identity.protocol_version == 1
            and self.transport == TRANSPORT_COMMON
            and self.state.power is True
            and self.supports(Feature.TONE)
            and Feature.TONE not in self.state.audio_levels
        )

    async def _async_delayed_post_power_refresh(self) -> None:
        await super()._async_delayed_post_power_refresh()
        # The first refresh can run before the M20 Pro's tone registers respond.
        # Retry only INFO, not a guessed BassMX activation or a cached SET.
        if self._stopping or not self.connected or not self._m20_tone_read_needed():
            return
        client, generation = self._client, self._session_generation
        with self._connection_activity():
            for delay in _M20_TONE_RETRY_DELAYS:
                await asyncio.sleep(delay)
                async with self._sound_mode_lock:
                    if (self._stopping or not self.connected or self._client is not client
                            or self._session_generation != generation or not self._m20_tone_read_needed()):
                        return
                    await self._async_try_query(INFO_TONE, timeout=1.2)
                    if not self._m20_tone_read_needed():
                        return

    def _notification(self, sender: Any, payload: bytearray) -> None:
        """Refresh Apollo standby and active mode after a physical wake."""
        was_on = self.state.power is True
        super()._notification(sender, payload)
        if (not was_on and self.state.power is True and self._runtime_ready
                and not self._stopping and self.connected and not self._active_requests
                and self._apollo_standby_read_supported()):
            # Regular HA power operations and refreshes already perform the GET.
            self._async_create_runtime_task(
                self._async_apollo_wake_standby(self._client, self._session_generation),
                "ULTIMEA Apollo settings read after physical wake",
                eager_start=False,
            )

    async def _async_apollo_wake_standby(self, client: Any, generation: int) -> None:
        """Read settings on the still-connected awake peer; never send a SET."""
        await asyncio.sleep(0.8)
        async with self._refresh_lock, self._sound_mode_lock, self._guarded_control_lock:
            def same_peer() -> bool:
                return (not self._stopping and self.connected and self._client is client
                        and self._session_generation == generation
                        and self._apollo_standby_read_supported()
                        and self.state.power is True)
            if not same_peer():
                return
            with self._connection_activity():
                power = await self._async_try_query(INFO_POWER)
                command = self._standby_read_command(power_confirmed_on=power == b"\x01")
                if same_peer() and command is not None:
                    await self._async_try_query(command)
                if same_peer() and power == b"\x01" and self.supports(Feature.SOUND_MODE):
                    await self._async_try_query(INFO_SOUND_MODE)

    async def async_bluetooth_playback(self, action: int) -> None:
        """F40 only. Recheck the input after reconnect before forwarding a key."""
        async with self._input_lock:
            if action not in (1, 2, 3, 4) or not self.bluetooth_playback_available:
                raise UltimeaCommandError("Playback requires Skywave F40 Bluetooth input")
            with self._connection_activity():
                if await self.async_query(GROUP_INFO, INFO_SOURCE) != b"\x02":
                    raise UltimeaCommandError("Bluetooth input is no longer active")
                data = bytes([action])
                if action in (1, 2):
                    await self._async_request(
                        GROUP_CONTROL, self.model_profile.playback_command, data,
                        expected_data=b"\x02" + data, timeout=3.0,
                    )
                    return
                # Next/Previous send AVRCP Forward/Backward without BLE status.
                # Never retry a skip or change the cached playing state.
                client = self._client
                generation = self._session_generation
                async with self._command_lock:
                    if not (self.connected and self._safe_code_authenticated
                            and self._client is client and self._session_generation == generation
                            and self._write_uuid and self.bluetooth_playback_available):
                        raise UltimeaCommandError("Bluetooth session changed")
                    try:
                        await client.write_gatt_char(
                            self._write_uuid, build_command(GROUP_CONTROL, self.model_profile.playback_command, data),
                            response=False,
                        )
                    except Exception as err:
                        raise UltimeaCommandError(str(err)) from err

    def control_feature_available(self, feature: Feature) -> bool:
        """Ordinary capture-backed features; Apollo is scoped to V36/v1."""
        if not self.model_profile.control.identity_matches(
            self.identity.firmware, self.identity.protocol_version, self.transport, feature
        ):
            return False
        return can_write_feature(self.identity.model, feature, self.capabilities.features)

    def control_policy_diagnostics(self) -> dict:
        profile = self.model_profile
        if profile.control.strategy is ControlStrategy.GUARDED_ECHO and profile.raw_volume_ceiling is not None:
            return {"experimental_volume_write_ceiling": profile.raw_volume_ceiling}
        if profile.control.strategy is ControlStrategy.LIVE_READBACK:
            return {
                "verified_live_controls": sorted(
                    "volume_step" if f is Feature.VOLUME else f.value
                    for f in profile.control.live_wire if self.live_control_available(f)
                ),
                "experimental_volume_step_range": list(profile.control.volume_trial_range),
                "experimental_volume_increase_ceiling": profile.control.volume_increase_ceiling,
            }
        return {}

    async def _async_write_verified(
        self, command, data, *, feature, refresh, is_expected, timeout=2.0,
    ) -> None:
        if self.model_profile.control.strategy is not ControlStrategy.GUARDED_ECHO:
            await super()._async_write_verified(
                command, data, feature=feature, refresh=refresh,
                is_expected=is_expected, timeout=timeout,
            )
            return

        await self._async_guarded_control(feature, command, data, timeout=timeout)

    async def async_set_brightness(self, brightness: Brightness) -> None:
        if brightness is Brightness.OFF:
            if not self.model_profile.display_off:
                raise UltimeaCommandError("Display Off is not verified for this model")
            await self._async_guarded_control(Feature.BRIGHTNESS, CMD_BRIGHTNESS, b"\x00")
            return
        await super().async_set_brightness(brightness)

    async def async_set_standby_minutes(self, minutes: int) -> None:
        if not self.model_profile.standby_values:
            await super().async_set_standby_minutes(minutes)
            return
        value = self.model_profile.standby_values.get(minutes)
        if value is None:
            raise UltimeaCommandError("Apollo standby interval is not verified")
        await self._async_guarded_control(
            Feature.AUTO_STANDBY, self.model_profile.wire_spec(Feature.AUTO_STANDBY).write.command, bytes([value]),
        )

    async def async_apollo_adjust_volume(self, delta: int, maximum: int) -> None:
        """One relative step from the live volume, not a stale cached value."""
        if delta not in (-1, 1):
            raise UltimeaCommandError("Apollo volume adjustment must be one step")
        await self._async_guarded_control(
            Feature.VOLUME, CMD_VOLUME, None, delta=delta, maximum=maximum,
        )

    async def _async_guarded_control(self, feature: Feature, command: int, data: bytes | None,
                                    **kwargs: Any) -> UltimeaFrame | None:
        """Dispatch a profile-selected guarded-echo transaction."""
        return await GuardedEchoAdapter.execute(self, feature, command, data, **kwargs)

    def live_control_available(self, feature: Feature) -> bool:
        """Verified V18 trial controls require the same live common-v1 session."""
        return (
            self.model_profile.control.strategy is ControlStrategy.LIVE_READBACK
            and self.model_profile.control.identity_matches(
                self.identity.firmware, self.identity.protocol_version, self.transport, feature)

            and self.connected
            and not self._stopping
            and feature in self.model_profile.control.live_wire
            and self.supports(feature)
            and (self.state.power is not None if feature is Feature.POWER
                 else self.state.power is True)
        )

    # Narrow compatibility aliases for earlier internal callers/tests.
    _async_apollo_control = _async_guarded_control
    x40_live_control_available = live_control_available

    @property
    def live_volume_step_available(self) -> bool:
        return self.live_control_available(Feature.VOLUME)

    x40_volume_step_available = live_volume_step_available

    def _live_current_raw(self, feature: Feature) -> int | None:
        if feature is Feature.POWER:
            return None if self.state.power is None else int(self.state.power)
        return {
            Feature.SOURCE: self.state.raw_source,
            Feature.SOUND_MODE: self.state.raw_sound_mode,
            Feature.VOLUME: self.state.raw_volume,
        }.get(feature)

    _x40_current_raw = _live_current_raw

    async def async_x40_adjust_volume(self, delta: int) -> None:
        """Only one step from fresh volume; never write a percentage."""
        await self._async_live_control(Feature.VOLUME, delta=delta)

    async def _async_live_control(self, feature: Feature, **kwargs: Any) -> bool:
        """Dispatch a profile-selected live-readback transaction."""
        return await LiveReadbackAdapter.execute(self, feature, **kwargs)

    _async_x40_control = _async_live_control

    async def async_adjust_verified_volume(self, delta: int, maximum: int) -> None:
        """Relative adjustment for the strategies requiring a fresh live read."""
        strategy = self.model_profile.control.strategy
        if strategy is ControlStrategy.GUARDED_ECHO:
            await self.async_apollo_adjust_volume(delta, maximum)
        elif strategy is ControlStrategy.LIVE_READBACK:
            await self.async_x40_adjust_volume(delta)
        else:
            raise UltimeaCommandError("This control strategy does not require live relative volume")

    def _handle_control_frame(self, frame: UltimeaFrame) -> bool:
        if (self.model_profile.standby_values
                and frame.command == self.model_profile.wire_spec(Feature.AUTO_STANDBY).write.command):
            if (self.control_feature_available(Feature.AUTO_STANDBY)
                    and len(frame.data) == 1 and frame.data[0] in self.model_profile.standby_minutes):
                self.state.standby_minutes = self.model_profile.standby_minutes[frame.data[0]]
                return True
            return False
        if (self.model_profile.display_off
                and frame.command == CMD_BRIGHTNESS and frame.data == b"\x00"):
            self.state.brightness = Brightness.OFF
            self.state.screen_on = False
            return True
        if self._handle_audio_levels(frame, info=False):
            return True
        if self.model_profile.playback_command is not None:
            if frame.command == self.model_profile.playback_command:
                if self.bluetooth_playback_available and frame.data in (b"\x02\x01", b"\x02\x02"):
                    self.state.bluetooth_playing = frame.data[1] == 1
                    return True
                return False
        if self.model_profile.source_push_values:
            if frame.command == CMD_SOURCE and len(frame.data) == 1:
                self.state.raw_source = frame.data[0]
                self.state.source = decode_source_value(self.identity.model, frame.data[0], info=False)
                if self.state.source is not Source.BLUETOOTH:
                    self.state.bluetooth_playing = None
                return True
        if frame.command == CMD_POWER and frame.data == b"\x00":
            self.state.bluetooth_playing = None
            self.state.audio_levels.clear()
        if (
            frame.command == CMD_XUPMIX and len(frame.data) == 1
            and frame.data[0] in (0, 1)
            and profile_for_model(self.identity.model).xupmix_ack_echo
            and can_write_feature(self.identity.model, Feature.XUPMIX, self.capabilities.features)
        ):
            self.state.xupmix_enabled = bool(frame.data[0])
            return True
        if frame.command == CMD_POWER and frame.data == b"\x00":
            self._clear_profile_curve()
            self.state.raw_sound_mode = None
            self.state.sound_mode = None
        if frame.command == CMD_SOUND_MODE:
            mode_value = self._mode_table_value(frame)
            if mode_value is not None:
                self._clear_profile_curve()
                self._apply_sound_mode(mode_value)
                return True
            eq = parse_curve_profile(frame.data)
            if eq is not None:
                feature = Feature.STYLE if eq.profile == EQ_STYLE_PROFILE else Feature.EQUALIZER
                if not self.supports(feature) or (
                    self.model_profile.full_curve_info_only
                    and not self.control_feature_available(feature)
                ):
                    return False
                self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
                return True
            if len(frame.data) == 1:
                self._apply_sound_mode(frame.data[0])
                return True
            return False
        return super()._handle_control_frame(frame)

    def _handle_info_frame(self, frame: UltimeaFrame) -> bool:
        """Decode GET responses; unknown modes must not retain stale Style state."""
        data = frame.data
        if (self.model_profile.display_off
                and frame.command == INFO_BRIGHTNESS and data == b"\x00"):
            self.state.brightness = Brightness.OFF
            self.state.screen_on = False
            return True
        if self._handle_audio_levels(frame, info=True):
            return True
        if frame.command == INFO_POWER and data == b"\x00":
            self.state.bluetooth_playing = None
            self.state.audio_levels.clear()
            self._clear_profile_curve()
            self.state.raw_sound_mode = None
            self.state.sound_mode = None
        if frame.command == INFO_MUTE and len(data) == 1 and data[0] in (0, 1):
            self.state.muted = data[0] == 0
            return True
        if frame.command == INFO_SOURCE and len(data) == 1:
            self.state.raw_source = data[0]
            self.state.source = decode_source_value(self.identity.model, data[0], info=True)
            if self.state.source is not Source.BLUETOOTH:
                self.state.bluetooth_playing = None
            return True
        if frame.command == INFO_SOUND_MODE:
            if len(data) == 1:
                # Apollo's advanced mode readback is a full table, not a
                # scalar. Never retain editable gains from a scalar reply.
                if self.model_profile.full_curve_info_only:
                    self._clear_profile_curve()
                self._apply_sound_mode(data[0])
                return True
            eq = self._profile_info_curve(data)
            if eq is not None:
                self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
                return True
            if profile_for_model(self.identity.model).verified_features & {Feature.EQUALIZER, Feature.STYLE}:
                self._clear_profile_curve()
                self.state.sound_mode = None
                self.state.raw_sound_mode = None
                return True
        if (
            frame.command == INFO_XUPMIX
            and self.supports(Feature.XUPMIX)
            and Feature.XUPMIX in profile_for_model(self.identity.model).verified_features
            and len(data) == 1 and data[0] in (0, 1)
        ):
            self.state.xupmix_enabled = bool(data[0])
            return True
        return super()._handle_info_frame(frame)

    async def async_refresh_state(self):
        """Read all exposed statuses without activating a stored sound profile."""
        async with self._sound_mode_lock:
            await self.async_ensure_connected()
            refresh_generation = self._session_generation
            query_for_feature = {
                Feature.POWER: INFO_POWER,
                Feature.MUTE: INFO_MUTE,
                Feature.VOLUME: INFO_VOLUME,
                Feature.SOURCE: INFO_SOURCE,
                Feature.SOUND_MODE: INFO_SOUND_MODE,
                Feature.BRIGHTNESS: INFO_BRIGHTNESS,
                Feature.SCREEN_TIMEOUT: INFO_SCREEN_TIMEOUT,
                Feature.PROMPT_SOUND: INFO_PROMPT_SOUND,
                Feature.AUTO_STANDBY: INFO_AUTO_STANDBY,
                Feature.XUPMIX: INFO_XUPMIX,
                **{f: spec.read.command for f, spec in LEVEL_WIRE_FEATURES.items()
                   if f in profile_for_model(self.identity.model).verified_features},
            }
            mode_reply = None
            power_confirmed_on = False
            for feature, command in query_for_feature.items():
                if feature is Feature.AUTO_STANDBY:
                    standby_command = self._standby_read_command(
                        power_confirmed_on=power_confirmed_on)
                    if standby_command is None:
                        continue
                    command = standby_command
                if (feature is Feature.TONE and self.model_profile.tone_reads_awake_only
                        and self.state.power is False):
                    continue
                if self.supports(feature):
                    reply = await self._async_try_query(command)
                    if feature is Feature.POWER:
                        power_confirmed_on = reply == b"\x01"
                    if command == INFO_SOUND_MODE:
                        mode_reply = reply
                        if self.model_profile.full_curve_info_only:
                            _LOGGER.debug("Apollo INFO 01:08 mode readback: %s",
                                          reply.hex(" ") if reply is not None else "no reply")

            if mode_reply is not None and self._profile_info_curve(mode_reply) is not None:
                # Already decoded on receipt. Do not reapply a stale table
                # over a later mode/power push, and never send a selector.
                if not power_confirmed_on or refresh_generation != self._session_generation:
                    self._clear_profile_curve()
                    self.state.sound_mode = None
                    self.state.raw_sound_mode = None
            elif mode_reply is None or len(mode_reply) != 1:
                self._clear_profile_curve()
                self.state.sound_mode = None
                self.state.raw_sound_mode = None
            elif (self.state.power is not False
                  and not self.model_profile.full_curve_info_only):
                profile = mode_reply[0]
                feature = {EQ_CUSTOM_PROFILE: Feature.EQUALIZER, EQ_STYLE_PROFILE: Feature.STYLE}.get(profile)
                if feature is not None and self.supports(feature):
                    try:
                        # The helper rechecks the current mode immediately before
                        # the profile read. No stale pre-disconnect mode is used.
                        await self._async_read_profile_locked(profile, activate=False)
                    except UltimeaError as err:
                        self._clear_profile_curve()
                        _LOGGER.debug("ULTIMEA profile %02x readback failed: %s", profile, err)
            self._async_notify_listeners()
            self._schedule_disconnect()
            return self.state

    async def async_set_xupmix(self, enabled: bool) -> None:
        """Set X-Upmix using the model's captured acknowledgement policy."""
        if not can_write_feature(self.identity.model, Feature.XUPMIX, self.capabilities.features):
            raise UltimeaCommandError("X-Upmix is not hardware-verified on this device")

        if profile_for_model(self.identity.model).xupmix_ack_echo:
            # F40 and M100 send exact echoes. If it is missed, only a new matching
            # INFO reply may confirm success, never a cached toggle value.
            data = bytes([1 if enabled else 0])

            async def refresh_xupmix() -> None:
                reply = await self.async_query(GROUP_INFO, INFO_XUPMIX, timeout=1.5)
                if reply != data:
                    raise UltimeaCommandError("X-Upmix readback did not confirm the requested state")

            await self._async_write_verified(
                CMD_XUPMIX, data, feature=Feature.XUPMIX,
                refresh=refresh_xupmix, is_expected=lambda: self.state.xupmix_enabled is enabled,
                timeout=3.0,
            )
            return

        with self._connection_activity():
            await self.async_query(GROUP_INFO, INFO_XUPMIX, timeout=1.5)
            client = await self.async_ensure_connected()
            if self._write_uuid is None:
                raise UltimeaCommandError("No active ULTIMEA write characteristic")
            data = bytes([1 if enabled else 0])
            packet = build_command(GROUP_CONTROL, CMD_XUPMIX, data)

            # Hardware validation shows 02:16 changes state without a dependable
            # same-command ACK. Verify the actual state through 01:18 instead.
            async with self._command_lock:
                try:
                    await client.write_gatt_char(self._write_uuid, packet, response=False)
                except Exception as err:
                    raise UltimeaCommandError(str(err)) from err

            for _ in range(3):
                await asyncio.sleep(0.25)
                await self._async_try_query(INFO_XUPMIX, timeout=1.2)
                if self.state.xupmix_enabled is enabled:
                    self._schedule_disconnect()
                    return
            raise UltimeaCommandError("X-Upmix command was sent but 01:18 did not confirm the requested state")
