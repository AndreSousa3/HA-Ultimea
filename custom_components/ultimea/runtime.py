"""Runtime lifecycle, safe-code, and hardware-verified D80 advanced audio."""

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
    CAP_FETCH_ABILITIES,
    CMD_BRIGHTNESS,
    Brightness,
    CMD_SOUND_MODE,
    CMD_POWER,
    CMD_SOURCE,
    CMD_VOLUME,
    F40_CMD_PLAYBACK,
    Source,
    CMD_XUPMIX,
    GROUP_CAPABILITIES,
    GROUP_CONTROL,
    GROUP_INFO,
    INFO_AUTO_STANDBY,
    INFO_BRIGHTNESS,
    INFO_FIRMWARE,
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
    SoundMode,
    TRANSPORT_COMMON,
)
from .device import UltimeaCommandError, UltimeaDevice as BaseUltimeaDevice, UltimeaError
from .profiles import (
    APOLLO_S40_PRO_PROFILE, APOLLO_CONTROL_VALUES, APOLLO_VOLUME_CEILING, APOLLO_V36_WAKE_ABILITIES,
    APOLLO_CMD_AUTO_STANDBY, APOLLO_STANDBY_VALUES, APOLLO_STANDBY_MINUTES,
    F40_PROFILE, M20_PRO_PROFILE, M20_VOLUME_MAX, X40_PROFILE, X40_LIVE_WIRE, X40_LIVE_VALUES,
    X40_VOLUME_TRIAL_MIN, X40_VOLUME_TRIAL_MAX, X40_VOLUME_INCREASE_CEILING,
    LEVEL_CHANNELS, LEVEL_LIMITS, LEVEL_WIRE_FEATURES, can_write_feature,
    decode_sound_mode_value, decode_source_value, profile_for_model,
    sound_mode_value_for_model, source_value_for_model,
)
from .eq_style import APOLLO_STYLE_PRESETS, build_style_payload, parse_d80_profile
from .protocol import (
    EQ_CUSTOM_PROFILE,
    EQ_FREQUENCIES_HZ,
    EQ_GAIN_MAX_TENTHS_DB,
    EQ_GAIN_MIN_TENTHS_DB,
    EQ_GAIN_STEP_TENTHS_DB,
    EQ_STYLE_PROFILE,
    SAFE_CODE_COMMAND,
    build_command,
    build_equalizer_payload,
    build_safe_code_pair,
    UltimeaEqualizerPayload,
    UltimeaFrame,
    safe_code_response_complements,
    validate_safe_code_pair,
)

_LOGGER = logging.getLogger(__name__)
_M20_TONE_RETRY_DELAYS = (0.8, 1.5, 3.0)


class UltimeaDevice(BaseUltimeaDevice):
    """ULTIMEA device with deferred startup and D80 advanced-audio support."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._sound_mode_lock = asyncio.Lock()
        self._safe_code_lock = asyncio.Lock()
        self._session_generation = 0
        self._input_lock = asyncio.Lock()
        self._x40_control_lock = asyncio.Lock()
        self._apollo_control_lock = asyncio.Lock()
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
            if profile_for_model(self.identity.model) is M20_PRO_PROFILE:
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
        if not preserve_mode or (profile_for_model(self.identity.model) is not APOLLO_S40_PRO_PROFILE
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

    def _clear_profile_curve(self) -> None:
        """Discard values that must not be reused across modes or BLE sessions."""
        self.state.eq_profile_id = None
        self.state.eq_band_gains_tenths_db = None

    def _apply_sound_mode(self, value: int) -> None:
        if value != self.state.raw_sound_mode or value not in (EQ_CUSTOM_PROFILE, EQ_STYLE_PROFILE):
            self._clear_profile_curve()
        self.state.raw_sound_mode = value
        mode = decode_sound_mode_value(self.identity.model, value)
        if (
            mode is SoundMode.STYLE
            and not self.supports(Feature.STYLE)
            and mode not in profile_for_model(self.identity.model).sound_mode_values
        ):
            mode = None
        self.state.sound_mode = mode

    def _apply_custom_profile(self, profile: int, gains: tuple[int, ...]) -> None:
        """Publish a validated full device curve, never a guessed cached preset."""
        self.state.eq_profile_id = profile
        self.state.eq_band_gains_tenths_db = gains
        self.state.raw_sound_mode = profile
        self.state.sound_mode = SoundMode.STYLE if profile == EQ_STYLE_PROFILE else SoundMode.CUSTOM

    def _profile_info_curve(self, data: bytes) -> UltimeaEqualizerPayload | None:
        """Accept complete INFO-mode curves only for verified advanced audio.

        Apollo V36 returns the complete active curve in INFO 01:08. Other
        verified EQ/Style models can consume the same validated format if
        returned, without assuming that their firmware supports this reply.
        """
        eq = parse_d80_profile(data)
        if eq is None:
            return None
        feature = Feature.STYLE if eq.profile == EQ_STYLE_PROFILE else Feature.EQUALIZER
        if (
            feature not in profile_for_model(self.identity.model).verified_features
            or not self.control_feature_available(feature)
            or self.transport != TRANSPORT_COMMON
            or not self.connected or not self._safe_code_authenticated
            or self.state.power is not True
        ):
            return None
        return eq

    def _mode_table_value(self, frame: UltimeaFrame) -> int | None:
        """Validate a captured selector ACK without publishing writable EQ gains."""
        if (frame.group, frame.command) != (GROUP_CONTROL, CMD_SOUND_MODE):
            return None
        values = profile_for_model(self.identity.model).mode_table_ack_values
        if not values:
            return None
        eq = parse_d80_profile(frame.data)
        return eq.profile if eq is not None and eq.profile in values else None

    def _resolve_pending(self, frame: UltimeaFrame) -> None:
        """A profile read needs its full matching curve, not a one-byte mode ACK."""
        pending = self._pending
        # M60 and D50 acknowledge ordinary Custom/Style mode selection
        # with a complete frequency table, not a separate one-byte echo.
        mode_value = self._mode_table_value(frame)
        if (
            mode_value is not None
            and pending is not None
            and pending[:3] == (GROUP_CONTROL, CMD_SOUND_MODE, bytes([mode_value]))
        ):
            if not pending[3].done():
                pending[3].set_result(frame)
            return
        if (
            self._profile_reply_expected is not None
            and pending is not None
            and pending[:3] == (GROUP_CONTROL, CMD_SOUND_MODE, None)
            and (frame.group, frame.command) == (GROUP_CONTROL, CMD_SOUND_MODE)
        ):
            eq = parse_d80_profile(frame.data)
            if eq is None or eq.profile != self._profile_reply_expected:
                return
        super()._resolve_pending(frame)

    @property
    def bluetooth_playback_available(self) -> bool:
        return (
            profile_for_model(self.identity.model) is F40_PROFILE
            and self.state.source is Source.BLUETOOTH
            and self.state.power is not False
        )

    async def async_set_source(self, source: Source) -> None:
        async with self._input_lock:
            if profile_for_model(self.identity.model) is X40_PROFILE:
                await self._async_x40_control(
                    Feature.SOURCE, target=source_value_for_model(self.identity.model, source))
                return
            await super().async_set_source(source)

    async def async_set_power(self, enabled: bool) -> None:
        if profile_for_model(self.identity.model) is X40_PROFILE:
            changed = await self._async_x40_control(Feature.POWER, target=int(enabled))
            if changed and enabled:
                self._async_create_runtime_task(
                    self._async_delayed_post_power_refresh(), "ULTIMEA post-power refresh")
            return
        await super().async_set_power(enabled)

    async def async_set_volume(self, raw_volume: int) -> None:
        if (profile_for_model(self.identity.model) is M20_PRO_PROFILE
                and not 0 <= raw_volume <= M20_VOLUME_MAX):
            raise UltimeaCommandError("M20 Pro volume is outside the confirmed 0–31 range")
        await super().async_set_volume(raw_volume)

    def _m20_tone_read_needed(self) -> bool:
        return (
            profile_for_model(self.identity.model) is M20_PRO_PROFILE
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
        async with self._refresh_lock, self._sound_mode_lock, self._apollo_control_lock:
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
                        GROUP_CONTROL, F40_CMD_PLAYBACK, data,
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
                            self._write_uuid, build_command(GROUP_CONTROL, F40_CMD_PLAYBACK, data),
                            response=False,
                        )
                    except Exception as err:
                        raise UltimeaCommandError(str(err)) from err

    def control_feature_available(self, feature: Feature) -> bool:
        """Ordinary capture-backed features; Apollo is scoped to V36/v1."""
        if profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE:
            if self.identity.firmware != "V36" or self.identity.protocol_version != 1:
                return False
            if feature is Feature.EQUALIZER and self.transport != TRANSPORT_COMMON:
                return False
        return can_write_feature(self.identity.model, feature, self.capabilities.features)

    async def _async_write_verified(
        self, command, data, *, feature, refresh, is_expected, timeout=2.0,
    ) -> None:
        if profile_for_model(self.identity.model) is not APOLLO_S40_PRO_PROFILE:
            await super()._async_write_verified(
                command, data, feature=feature, refresh=refresh,
                is_expected=is_expected, timeout=timeout,
            )
            return

        await self._async_apollo_control(feature, command, data, timeout=timeout)

    async def async_set_brightness(self, brightness: Brightness) -> None:
        if brightness is Brightness.OFF:
            if profile_for_model(self.identity.model) is not APOLLO_S40_PRO_PROFILE:
                raise UltimeaCommandError("Display Off is not verified for this model")
            await self._async_apollo_control(Feature.BRIGHTNESS, CMD_BRIGHTNESS, b"\x00")
            return
        await super().async_set_brightness(brightness)

    async def async_set_standby_minutes(self, minutes: int) -> None:
        if profile_for_model(self.identity.model) is not APOLLO_S40_PRO_PROFILE:
            await super().async_set_standby_minutes(minutes)
            return
        value = APOLLO_STANDBY_VALUES.get(minutes)
        if value is None:
            raise UltimeaCommandError("Apollo standby interval is not verified")
        await self._async_apollo_control(
            Feature.AUTO_STANDBY, APOLLO_CMD_AUTO_STANDBY, bytes([value]),
        )

    async def async_apollo_adjust_volume(self, delta: int, maximum: int) -> None:
        """One relative step from the live volume, not a stale cached value."""
        if delta not in (-1, 1):
            raise UltimeaCommandError("Apollo volume adjustment must be one step")
        await self._async_apollo_control(
            Feature.VOLUME, CMD_VOLUME, None, delta=delta, maximum=maximum,
        )

    async def _async_apollo_control(
        self, feature: Feature, command: int, data: bytes | None, *,
        timeout: float = 2.0, delta: int | None = None, maximum: int = APOLLO_VOLUME_CEILING,
        expected_custom_curve: tuple[int, ...] | None = None,
        expected_custom_generation: int | None = None,
    ) -> UltimeaFrame | None:
        # The app capture includes exact echoes for every supported SET.
        # Require the V36/v1 session and one matching echo, never a cached
        # state or a retry/reconnect after sending. Connecting *before* a
        # power-on SET is allowed: the app demonstrated that on link 2/3.
        spec = APOLLO_S40_PRO_PROFILE.wire_spec(feature)
        relative = feature is Feature.VOLUME and delta in (-1, 1) and data is None
        profile_id = {Feature.STYLE: EQ_STYLE_PROFILE, Feature.EQUALIZER: EQ_CUSTOM_PROFILE}.get(feature)
        profile_select = profile_id is not None and data == bytes([profile_id])
        if feature is Feature.STYLE:
            valid_value = profile_select or any(
                data == build_style_payload(preset, apollo=True) for preset in APOLLO_STYLE_PRESETS
            )
        elif feature is Feature.EQUALIZER:
            eq = parse_d80_profile(data) if data is not None else None
            # Only a one-band edit of a freshly read Custom EQ curve may
            # send a full table. Never accept arbitrary blind curve writes.
            valid_value = profile_select or (
                eq is not None and eq.profile == EQ_CUSTOM_PROFILE
                and expected_custom_curve is not None and len(expected_custom_curve) == len(EQ_FREQUENCIES_HZ)
                and expected_custom_generation is not None
                and sum(a != b for a, b in zip(eq.gains_tenths_db, expected_custom_curve, strict=True)) == 1
                and all(a == b or a % EQ_GAIN_STEP_TENTHS_DB == 0
                        for a, b in zip(eq.gains_tenths_db, expected_custom_curve, strict=True))
            )
        else:
            valid_value = data is not None and len(data) == 1 and data[0] in APOLLO_CONTROL_VALUES.get(feature, ())
        if (profile_for_model(self.identity.model) is not APOLLO_S40_PRO_PROFILE
                or not self.control_feature_available(feature) or spec is None
                or spec.write is None or command != spec.write.command
                or (not relative and not valid_value)):
            raise UltimeaCommandError("Apollo V36 control or value is not verified")
        async with self._apollo_control_lock:
            with self._connection_activity():
                await self.async_ensure_connected()
                client = self._client
                generation = self._session_generation
                if (feature is Feature.EQUALIZER and not profile_select
                        and expected_custom_generation != generation):
                    raise UltimeaCommandError("Apollo Custom EQ Bluetooth session changed")
                if await self.async_query(GROUP_INFO, INFO_PROTOCOL) != b"\x01\x00":
                    raise UltimeaCommandError("Apollo control requires live protocol v1")
                if feature is Feature.POWER and data == b"\x01":
                    # The app performed protocol/abilities GETs before waking
                    # on a new BLE link; a firmware GET before wake was not
                    # observed. Match its exact ability block and cached V36.
                    if await self.async_query(GROUP_CAPABILITIES, CAP_FETCH_ABILITIES) != APOLLO_V36_WAKE_ABILITIES:
                        raise UltimeaCommandError("Apollo wake capability block does not match V36")
                elif await self.async_query(GROUP_INFO, INFO_FIRMWARE) != b"\x24\x00":
                    raise UltimeaCommandError("Apollo control requires live V36 firmware")
                if not self.control_feature_available(feature):
                    raise UltimeaCommandError("Apollo identity changed during control")
                if feature is not Feature.POWER:
                    # No attempt to wake the device implicitly for settings.
                    if await self.async_query(GROUP_INFO, INFO_POWER) != b"\x01":
                        raise UltimeaCommandError("Apollo control requires the soundbar to be on")
                require_curve = profile_id is not None and not profile_select
                current_volume = None
                if relative:
                    raw = await self.async_query(GROUP_INFO, INFO_VOLUME)
                    if len(raw) != 1:
                        raise UltimeaCommandError("Apollo current volume is unknown")
                    current_volume = raw[0]
                    target = current_volume + delta
                    if target < 0 or (delta > 0 and target > maximum):
                        return
                    if target not in APOLLO_CONTROL_VALUES[Feature.VOLUME]:
                        raise UltimeaCommandError("Apollo volume step exceeds the tested ceiling")
                    data = bytes([target])
                assert data is not None
                async with self._command_lock:
                    if (not self.connected or self._client is not client
                            or self._session_generation != generation
                            or not self._safe_code_authenticated or not self._write_uuid
                            or not self.control_feature_available(feature)
                            or (relative and self.state.raw_volume != current_volume)
                            or (require_curve and self.state.raw_sound_mode != profile_id)
                            or (require_curve and (self.state.eq_profile_id != profile_id
                                     or self.state.eq_band_gains_tenths_db is None))
                            or (feature is Feature.EQUALIZER and not profile_select
                                and (self.state.eq_band_gains_tenths_db != expected_custom_curve
                                     or generation != expected_custom_generation))
                            or (feature is not Feature.POWER and self.state.power is not True)):
                        raise UltimeaCommandError("Apollo Bluetooth session changed before control")
                    if profile_id is not None:
                        self._clear_profile_curve()
                    future = asyncio.get_running_loop().create_future()
                    self._pending = (GROUP_CONTROL, command, None if profile_select else data, future)
                    if profile_select:
                        self._profile_reply_expected = profile_id
                    try:
                        await client.write_gatt_char(
                            self._write_uuid, build_command(GROUP_CONTROL, command, data),
                            response=False,
                        )
                        frame = await asyncio.wait_for(future, timeout=timeout)
                        if (not self.connected or self._client is not client
                                or self._session_generation != generation):
                            raise UltimeaCommandError("Apollo Bluetooth session changed before acknowledgement")
                        return frame
                    except TimeoutError as err:
                        raise UltimeaCommandError("Apollo control was not acknowledged") from err
                    except Exception as err:
                        if isinstance(err, UltimeaError):
                            raise
                        raise UltimeaCommandError(str(err)) from err
                    finally:
                        if profile_select:
                            self._profile_reply_expected = None
                        if self._pending and self._pending[3] is future:
                            self._pending = None
                        if not future.done():
                            future.cancel()
                        elif not future.cancelled():
                            future.exception()

    def x40_live_control_available(self, feature: Feature) -> bool:
        """Verified V18 trial controls require the same live common-v1 session."""
        return (
            profile_for_model(self.identity.model) is X40_PROFILE
            and self.identity.firmware == "V18"
            and self.identity.protocol_version == 1
            and self.transport == TRANSPORT_COMMON
            and self.connected
            and not self._stopping
            and feature in X40_LIVE_WIRE
            and self.supports(feature)
            and (self.state.power is not None if feature is Feature.POWER
                 else self.state.power is True)
        )

    @property
    def x40_volume_step_available(self) -> bool:
        return self.x40_live_control_available(Feature.VOLUME)

    def _x40_current_raw(self, feature: Feature) -> int | None:
        if feature is Feature.POWER:
            return None if self.state.power is None else int(self.state.power)
        return {
            Feature.SOURCE: self.state.raw_source,
            Feature.SOUND_MODE: self.state.raw_sound_mode,
            Feature.VOLUME: self.state.raw_volume,
        }.get(feature)

    async def async_x40_adjust_volume(self, delta: int) -> None:
        """Only one step from fresh volume; never write a percentage."""
        await self._async_x40_control(Feature.VOLUME, delta=delta)

    async def _async_x40_control(
        self, feature: Feature, *, target: int | None = None, delta: int | None = None,
    ) -> bool:
        """Single same-session SET, independent INFO verification, no retry."""
        async with self._x40_control_lock:
            allowed = X40_LIVE_VALUES.get(feature, frozenset())
            if (not self.x40_live_control_available(feature)
                    or (feature is Feature.VOLUME and (delta not in (-1, 1) or target is not None))
                    or (feature is not Feature.VOLUME and (delta is not None or target not in allowed))):
                raise UltimeaCommandError("X40 live V18 control is unavailable or not verified for this value")
            spec = X40_LIVE_WIRE[feature]
            client = self._client
            generation = self._session_generation

            def same_session() -> bool:
                return (
                    self.x40_live_control_available(feature) and self._client is client
                    and self._session_generation == generation
                )

            with self._connection_activity():
                # Power SETs themselves read the current power state, including
                # standby. All other operations require freshly confirmed ON.
                if feature is not Feature.POWER:
                    if await self.async_query(GROUP_INFO, INFO_POWER) != b"\x01" or not same_session():
                        raise UltimeaCommandError("X40 is no longer powered on in this session")
                current = await self.async_query(spec.read.group, spec.read.command)
                if not same_session() or len(current) != 1 or current[0] not in allowed:
                    raise UltimeaCommandError("X40 control requires known fresh INFO within its trial range")
                if feature is Feature.VOLUME:
                    target = current[0] + delta
                    if target < X40_VOLUME_TRIAL_MIN:
                        return False
                    if delta > 0 and target > X40_VOLUME_INCREASE_CEILING:
                        raise UltimeaCommandError("X40 volume increase would exceed the tested ceiling (raw 11)")
                    if target > X40_VOLUME_TRIAL_MAX:
                        raise UltimeaCommandError("X40 volume step would exceed the trial range")
                if current[0] == target:
                    # Fresh matching INFO is sufficient for a true no-op.
                    return False
                payload = bytes([target])
                async with self._command_lock:
                    if (not same_session() or not self._safe_code_authenticated
                            or self._write_uuid is None or self._x40_current_raw(feature) != current[0]):
                        raise UltimeaCommandError("X40 Bluetooth session or current state changed")
                    # An ordinary request could reconnect while queued. Send
                    # precisely once on the checked peer instead. For selectors
                    # and power, wait for the possible echo before the INFO GET.
                    future = None
                    if feature is not Feature.VOLUME:
                        future = asyncio.get_running_loop().create_future()
                        self._pending = (spec.write.group, spec.write.command, payload, future)
                    try:
                        await client.write_gatt_char(
                            self._write_uuid,
                            build_command(spec.write.group, spec.write.command, payload),
                            response=False,
                        )
                        if future is not None:
                            try:
                                await asyncio.wait_for(future, timeout=3.0)
                            except TimeoutError:
                                pass  # A missed echo is never a reason to resend.
                    except Exception as err:
                        if isinstance(err, UltimeaError):
                            raise
                        raise UltimeaCommandError(str(err)) from err
                    finally:
                        if future is not None:
                            if self._pending and self._pending[3] is future:
                                self._pending = None
                            if not future.done():
                                future.cancel()
                            elif not future.cancelled():
                                future.exception()
                await asyncio.sleep(0.15)
                if not same_session():
                    raise UltimeaCommandError("X40 Bluetooth session changed during control")
                actual = await self.async_query(spec.read.group, spec.read.command)
                if not same_session() or actual != payload:
                    raise UltimeaCommandError("X40 control was not confirmed by fresh readback")
                # Night mode can change the volume without an explicit user SET.
                # Read the new level rather than restoring the previous volume.
                if feature is Feature.SOUND_MODE and same_session():
                    try:
                        volume = await self.async_query(GROUP_INFO, INFO_VOLUME, timeout=1.5)
                        if len(volume) != 1 or not same_session():
                            self.state.raw_volume = None
                    except UltimeaError as err:
                        self.state.raw_volume = None
                        _LOGGER.debug("X40 post-mode volume read failed: %s", err)
                    self._async_notify_listeners()
                return True

    @staticmethod
    def _decode_audio_levels(feature: Feature, data: bytes, *, info: bool) -> tuple[int, ...] | None:
        count = len(LEVEL_CHANNELS[feature])
        limit = LEVEL_LIMITS[feature]
        if info:
            expected = bytes([(-limit) & 255, 10, limit]) * count
            if len(data) != count * 4 or data[:count * 3] != expected:
                return None
            data = data[count * 3:]
        if len(data) != count:
            return None
        values = tuple(int.from_bytes(bytes([v]), "little", signed=True) for v in data)
        if any(v % 10 or abs(v) > limit * 10 for v in values):
            return None
        return tuple(v // 10 for v in values)

    def _handle_audio_levels(self, frame: UltimeaFrame, *, info: bool) -> bool:
        profile = profile_for_model(self.identity.model)
        for feature, spec in LEVEL_WIRE_FEATURES.items():
            wire = spec.read if info else spec.write
            if frame.command != wire.command or feature not in profile.verified_features or not self.supports(feature):
                continue
            if (profile is M20_PRO_PROFILE and feature is Feature.TONE
                    and self.state.power is False):
                # Straggling replies while off cannot establish post-wake levels.
                self.state.audio_levels.pop(feature, None)
                return True
            values = self._decode_audio_levels(feature, frame.data, info=info)
            if values is not None:
                self.state.audio_levels[feature] = values
                return True
            if info:
                self.state.audio_levels.pop(feature, None)
                return True
        return False

    async def async_set_audio_level(self, feature: Feature, index: int, value: float) -> None:
        if feature not in LEVEL_WIRE_FEATURES or not can_write_feature(
            self.identity.model, feature, self.capabilities.features
        ):
            raise UltimeaCommandError("Audio level write is not verified for this model")
        limit = LEVEL_LIMITS[feature]
        if not 0 <= index < len(LEVEL_CHANNELS[feature]) or not -limit <= value <= limit or int(value) != value:
            raise UltimeaCommandError("Audio level is outside the verified range")
        async with self._sound_mode_lock:
            with self._connection_activity():
                await self.async_ensure_connected()
                generation = self._session_generation
                if self.state.power is False:
                    raise UltimeaCommandError("Soundbar is off")
                spec = profile_for_model(self.identity.model).wire_spec(feature)
                raw = await self.async_query(spec.read.group, spec.read.command)
                current = self._decode_audio_levels(feature, raw, info=True)
                if current is None or generation != self._session_generation or self.state.power is False:
                    raise UltimeaCommandError("Fresh audio level readback unavailable")
                updated = list(current)
                updated[index] = int(value)
                payload = bytes((n * 10) & 255 for n in updated)
                if tuple(updated) == current:
                    return
                # Exact echo or a fresh matching readback, never cached state.
                async def refresh() -> None:
                    reply = await self.async_query(spec.read.group, spec.read.command)
                    if generation != self._session_generation or self._decode_audio_levels(feature, reply, info=True) != tuple(updated):
                        raise UltimeaCommandError("Audio level readback did not match")

                await self._async_write_verified(
                    spec.write.command, payload, feature=feature, refresh=refresh,
                    is_expected=lambda: self.state.audio_levels.get(feature) == tuple(updated),
                    timeout=3.0,
                )
                if generation != self._session_generation:
                    raise UltimeaCommandError("Audio level write was not confirmed in the same Bluetooth session")

    def _handle_control_frame(self, frame: UltimeaFrame) -> bool:
        if (profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE
                and frame.command == APOLLO_CMD_AUTO_STANDBY):
            if (self.control_feature_available(Feature.AUTO_STANDBY)
                    and len(frame.data) == 1 and frame.data[0] in APOLLO_STANDBY_MINUTES):
                self.state.standby_minutes = APOLLO_STANDBY_MINUTES[frame.data[0]]
                return True
            return False
        if (profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE
                and frame.command == CMD_BRIGHTNESS and frame.data == b"\x00"):
            self.state.brightness = Brightness.OFF
            self.state.screen_on = False
            return True
        if self._handle_audio_levels(frame, info=False):
            return True
        if profile_for_model(self.identity.model) is F40_PROFILE:
            if frame.command == F40_CMD_PLAYBACK:
                if self.bluetooth_playback_available and frame.data in (b"\x02\x01", b"\x02\x02"):
                    self.state.bluetooth_playing = frame.data[1] == 1
                    return True
                return False
        if profile_for_model(self.identity.model) in (F40_PROFILE, X40_PROFILE, APOLLO_S40_PRO_PROFILE):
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
            eq = parse_d80_profile(frame.data)
            if eq is not None:
                feature = Feature.STYLE if eq.profile == EQ_STYLE_PROFILE else Feature.EQUALIZER
                if not self.supports(feature) or (
                    profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE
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
        if (profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE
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
                if profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE:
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
                if (feature is Feature.TONE and profile_for_model(self.identity.model) is M20_PRO_PROFILE
                        and self.state.power is False):
                    continue
                if self.supports(feature):
                    reply = await self._async_try_query(command)
                    if feature is Feature.POWER:
                        power_confirmed_on = reply == b"\x01"
                    if command == INFO_SOUND_MODE:
                        mode_reply = reply
                        if profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE:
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
                  and profile_for_model(self.identity.model) is not APOLLO_S40_PRO_PROFILE):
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

    async def async_set_sound_mode(self, mode: SoundMode) -> None:
        async with self._sound_mode_lock:
            if profile_for_model(self.identity.model) is X40_PROFILE:
                await self._async_x40_control(
                    Feature.SOUND_MODE, target=sound_mode_value_for_model(self.identity.model, mode))
                return
            # The M60's CUSTOM=08 is an ordinary selector. Only profiles with
            # the D80 full-curve capability may enter the curve reader.
            if mode is SoundMode.CUSTOM and self.supports(Feature.EQUALIZER):
                await self._async_read_profile_locked(EQ_CUSTOM_PROFILE, activate=True)
                return
            if mode is SoundMode.STYLE and self.supports(Feature.STYLE):
                await self._async_read_profile_locked(EQ_STYLE_PROFILE, activate=True)
                return
            await super().async_set_sound_mode(mode)

    async def _async_read_profile_locked(self, profile: int, *, activate: bool) -> tuple[int, ...]:
        """Read/select a profile while holding the sound-mode operation lock."""
        feature = {EQ_CUSTOM_PROFILE: Feature.EQUALIZER, EQ_STYLE_PROFILE: Feature.STYLE}.get(profile)
        if feature is None or not self.supports(feature):
            raise UltimeaCommandError("Custom profile is not hardware-verified on this device")
        if profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE:
            if not activate:
                # Hardware-confirmed in b4: INFO 01:08 supplies the complete
                # active curve. A passive read or band edit must not select
                # a different mode to retrieve it.
                with self._connection_activity():
                    await self.async_ensure_connected()
                    generation = self._session_generation
                    if await self.async_query(GROUP_INFO, INFO_POWER) != b"\x01":
                        raise UltimeaCommandError("Apollo control requires the soundbar to be on")
                    if generation != self._session_generation:
                        raise UltimeaCommandError("Apollo Bluetooth session changed")
                    data = await self.async_query(GROUP_INFO, INFO_SOUND_MODE)
                    eq = self._profile_info_curve(data)
                    if (eq is None or eq.profile != profile
                            or generation != self._session_generation
                            or self.state.eq_profile_id != profile
                            or self.state.eq_band_gains_tenths_db != eq.gains_tenths_db):
                        raise UltimeaCommandError("Apollo sound profile is not confirmed active")
                    return eq.gains_tenths_db
            frame = await self._async_apollo_control(
                feature, CMD_SOUND_MODE, bytes([profile]), timeout=2.5,
            )
            eq = parse_d80_profile(frame.data) if frame is not None else None
            if eq is None or eq.profile != profile:
                raise UltimeaCommandError("Apollo did not return the expected full profile curve")
            self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
            self._async_notify_listeners()
            return eq.gains_tenths_db
        await self.async_ensure_connected()
        generation = self._session_generation
        if not activate:
            mode = await self.async_query(GROUP_INFO, INFO_SOUND_MODE, timeout=1.5)
            eq = self._profile_info_curve(mode)
            if (eq is not None and eq.profile == profile
                    and generation == self._session_generation
                    and self.state.eq_profile_id == profile
                    and self.state.eq_band_gains_tenths_db == eq.gains_tenths_db):
                return eq.gains_tenths_db
            if mode != bytes([profile]) or generation != self._session_generation:
                raise UltimeaCommandError("Custom profile is not confirmed active in this Bluetooth session")
        self._clear_profile_curve()
        self._profile_reply_expected = profile
        try:
            frame = await self._async_request(
                GROUP_CONTROL, CMD_SOUND_MODE, bytes([profile]),
                expected_data=None, timeout=2.5,
            )
            eq = parse_d80_profile(frame.data)
            if eq is None or eq.profile != profile or generation != self._session_generation:
                raise UltimeaCommandError("D80 did not return the expected complete custom profile")
            self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
            self._async_notify_listeners()
            return eq.gains_tenths_db
        finally:
            self._profile_reply_expected = None

    async def async_read_custom_eq(self, *, activate: bool) -> tuple[int, ...]:
        async with self._sound_mode_lock:
            return await self._async_read_profile_locked(EQ_CUSTOM_PROFILE, activate=activate)

    async def async_read_style(self, *, activate: bool) -> tuple[int, ...]:
        async with self._sound_mode_lock:
            return await self._async_read_profile_locked(EQ_STYLE_PROFILE, activate=activate)

    async def async_set_style_preset(self, preset: str) -> None:
        """Apply a labelled captured curve; acknowledge the entire 41-byte echo."""
        if not self.supports(Feature.STYLE):
            raise UltimeaCommandError("Style is not hardware-verified on this device")
        apollo = profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE
        try:
            payload = build_style_payload(preset, apollo=apollo)
        except ValueError as err:
            raise UltimeaCommandError(str(err)) from err
        async with self._sound_mode_lock:
            if apollo:
                # A preset request explicitly selects Style. Follow the
                # captured selector/full-curve reply then full-table write,
                # without relying on an unverified scalar mode readback.
                with self._connection_activity():
                    await self._async_read_profile_locked(EQ_STYLE_PROFILE, activate=True)
                    frame = await self._async_apollo_control(
                        Feature.STYLE, CMD_SOUND_MODE, payload, timeout=2.5,
                    )
                eq = parse_d80_profile(frame.data) if frame is not None else None
                if eq is None or eq.profile != EQ_STYLE_PROFILE:
                    raise UltimeaCommandError("Apollo Style curve was not confirmed")
                self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
                self._async_notify_listeners()
                return
            await self.async_ensure_connected()
            generation = self._session_generation
            self._clear_profile_curve()
            frame = await self._async_request(
                GROUP_CONTROL, CMD_SOUND_MODE, payload,
                expected_data=payload, timeout=2.5,
            )
            if frame.data != payload or generation != self._session_generation:
                raise UltimeaCommandError("Style curve was not confirmed by the current Bluetooth session")
            eq = parse_d80_profile(frame.data)
            if eq is None:
                raise UltimeaCommandError("Style response is not a valid D80 profile")
            self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
            self._async_notify_listeners()

    async def async_reset_style(self) -> None:
        """Select Style and reset its curve to the recorded neutral/center values."""
        await self.async_set_style_preset("flat")

    async def async_set_eq_band(self, index: int, gain_tenths_db: int) -> None:
        """Edit Custom EQ only, never silently replace a selected Style curve."""
        if not 0 <= int(index) < len(EQ_FREQUENCIES_HZ):
            raise ValueError(f"Invalid EQ band index: {index}")
        if not self.supports(Feature.EQUALIZER):
            raise UltimeaCommandError("10-band equalizer is not supported by this device")
        if profile_for_model(self.identity.model) is APOLLO_S40_PRO_PROFILE:
            if (not self.control_feature_available(Feature.EQUALIZER)
                    or not EQ_GAIN_MIN_TENTHS_DB <= gain_tenths_db <= EQ_GAIN_MAX_TENTHS_DB
                    or gain_tenths_db % EQ_GAIN_STEP_TENTHS_DB):
                raise UltimeaCommandError("Apollo EQ requires a verified V36/v1 profile and whole dB from -6 to +6")
            async with self._sound_mode_lock:
                with self._connection_activity():
                    # Obtain a complete current curve in the same BLE session,
                    # without activating Custom EQ if another mode is selected.
                    await self.async_ensure_connected()
                    generation = self._session_generation
                    if (self.state.raw_sound_mode != EQ_CUSTOM_PROFILE
                            or self.state.eq_profile_id != EQ_CUSTOM_PROFILE
                            or self.state.eq_band_gains_tenths_db is None):
                        raise UltimeaCommandError("Select Custom EQ before changing EQ bands")
                    gains = await self._async_read_profile_locked(EQ_CUSTOM_PROFILE, activate=False)
                    if generation != self._session_generation:
                        raise UltimeaCommandError("Apollo Custom EQ Bluetooth session changed")
                    updated = list(gains)
                    updated[int(index)] = int(gain_tenths_db)
                    if tuple(updated) == gains:
                        return
                    payload = build_equalizer_payload(updated, profile=EQ_CUSTOM_PROFILE)
                    frame = await self._async_apollo_control(
                        Feature.EQUALIZER, CMD_SOUND_MODE, payload, timeout=2.5,
                        expected_custom_curve=gains, expected_custom_generation=generation,
                    )
                    eq = parse_d80_profile(frame.data) if frame is not None else None
                    if eq is None or eq.profile != EQ_CUSTOM_PROFILE or eq.gains_tenths_db != tuple(updated):
                        raise UltimeaCommandError("Apollo Custom EQ edit was not confirmed")
                    self._apply_custom_profile(eq.profile, eq.gains_tenths_db)
                    self._async_notify_listeners()
            return
        gain = max(EQ_GAIN_MIN_TENTHS_DB, min(EQ_GAIN_MAX_TENTHS_DB, int(gain_tenths_db)))
        async with self._sound_mode_lock:
            mode = await self.async_query(GROUP_INFO, INFO_SOUND_MODE, timeout=1.5)
            eq = self._profile_info_curve(mode)
            if mode != bytes([EQ_CUSTOM_PROFILE]) and (
                eq is None or eq.profile != EQ_CUSTOM_PROFILE
                or self.state.eq_profile_id != EQ_CUSTOM_PROFILE
                or self.state.eq_band_gains_tenths_db != eq.gains_tenths_db
            ):
                raise UltimeaCommandError("Select Custom EQ before changing EQ bands")
            gains = self.state.eq_band_gains_tenths_db
            if gains is None or self.state.eq_profile_id != EQ_CUSTOM_PROFILE:
                gains = await self._async_read_profile_locked(EQ_CUSTOM_PROFILE, activate=False)
            updated = list(gains)
            updated[int(index)] = gain
            payload = build_equalizer_payload(updated, profile=EQ_CUSTOM_PROFILE)
            frame = await self._async_request(
                GROUP_CONTROL, CMD_SOUND_MODE, payload,
                expected_data=payload, timeout=2.5,
            )
            if frame.data != payload:
                raise UltimeaCommandError("Custom EQ write was not confirmed")
            self._apply_custom_profile(EQ_CUSTOM_PROFILE, tuple(updated))
            self._async_notify_listeners()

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
