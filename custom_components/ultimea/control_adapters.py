"""Reusable guarded transaction adapters over the shared BLE runtime.

Standard ACK/readback transactions stay in device.py. The two stricter
strategies cannot fall back to that path, retry a SET, or reconnect after it.
Profiles supply the allowed values, verified command map and session identity.
"""
from __future__ import annotations

import asyncio
import logging

from .const import CAP_FETCH_ABILITIES, GROUP_CAPABILITIES, GROUP_CONTROL, GROUP_INFO, INFO_FIRMWARE, INFO_POWER, INFO_PROTOCOL, INFO_VOLUME, Feature
from .device import UltimeaCommandError, UltimeaError
from .eq_style import build_style_payload, parse_curve_profile
from .profiles import ControlStrategy, profile_for_model
from .protocol import EQ_CUSTOM_PROFILE, EQ_STYLE_PROFILE, EQ_FREQUENCIES_HZ, EQ_GAIN_STEP_TENTHS_DB, UltimeaFrame, build_command

_LOGGER = logging.getLogger(__name__)


class GuardedEchoAdapter:
    """Verified live identity and exact same-session echo."""

    @staticmethod
    async def execute(
        self, feature: Feature, command: int, data: bytes | None, *,
        timeout: float = 2.0, delta: int | None = None, maximum: int | None = None,
        expected_custom_curve: tuple[int, ...] | None = None,
        expected_custom_generation: int | None = None,
    ) -> UltimeaFrame | None:
        # The app capture includes exact echoes for every supported SET.
        # Require the V36/v1 session and one matching echo, never a cached
        # state or a retry/reconnect after sending. Connecting *before* a
        # power-on SET is allowed: the app demonstrated that on link 2/3.
        model = profile_for_model(self.identity.model)
        policy = model.control
        spec = model.wire_spec(feature)
        if maximum is None:
            maximum = model.raw_volume_ceiling or model.default_volume_max
        relative = feature is Feature.VOLUME and delta in (-1, 1) and data is None
        profile_id = {Feature.STYLE: EQ_STYLE_PROFILE, Feature.EQUALIZER: EQ_CUSTOM_PROFILE}.get(feature)
        profile_select = profile_id is not None and data == bytes([profile_id])
        if feature is Feature.STYLE:
            valid_value = profile_select or any(
                data == build_style_payload(preset, presets=model.style_presets) for preset in model.style_presets
            )
        elif feature is Feature.EQUALIZER:
            eq = parse_curve_profile(data) if data is not None else None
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
            valid_value = data is not None and len(data) == 1 and data[0] in policy.values.get(feature, ())
        if (policy.strategy is not ControlStrategy.GUARDED_ECHO
                or not self.control_feature_available(feature) or spec is None
                or spec.write is None or (GROUP_CONTROL, command) != (spec.write.group, spec.write.command)
                or (not relative and not valid_value)):
            raise UltimeaCommandError("Apollo V36 control or value is not verified")
        async with self._guarded_control_lock:
            with self._connection_activity():
                await self.async_ensure_connected()
                client = self._client
                generation = self._session_generation
                if (feature is Feature.EQUALIZER and not profile_select
                        and expected_custom_generation != generation):
                    raise UltimeaCommandError("Apollo Custom EQ Bluetooth session changed")
                if await self.async_query(GROUP_INFO, INFO_PROTOCOL) != policy.protocol_version.to_bytes(2, "little"):
                    raise UltimeaCommandError("Apollo control requires live protocol v1")
                if feature is Feature.POWER and data == b"\x01":
                    # The app performed protocol/abilities GETs before waking
                    # on a new BLE link; a firmware GET before wake was not
                    # observed. Match its exact ability block and cached V36.
                    if await self.async_query(GROUP_CAPABILITIES, CAP_FETCH_ABILITIES) != policy.wake_abilities:
                        raise UltimeaCommandError("Apollo wake capability block does not match V36")
                elif await self.async_query(GROUP_INFO, INFO_FIRMWARE) != policy.firmware_reply:
                    raise UltimeaCommandError("Apollo control requires live V36 firmware")
                if self.model_profile is not model or not self.control_feature_available(feature):
                    raise UltimeaCommandError("Verified identity changed during control")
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
                    if target not in policy.values[Feature.VOLUME]:
                        raise UltimeaCommandError("Apollo volume step exceeds the tested ceiling")
                    data = bytes([target])
                assert data is not None
                async with self._command_lock:
                    if (not self.connected or self._client is not client
                            or self._session_generation != generation
                            or not self._safe_code_authenticated or not self._write_uuid
                            or self.model_profile is not model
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


class LiveReadbackAdapter:
    """A single verified live SET followed by independent fresh INFO."""

    @staticmethod
    async def execute(
        self, feature: Feature, *, target: int | None = None, delta: int | None = None,
    ) -> bool:
        """Single same-session SET, independent INFO verification, no retry."""
        model = profile_for_model(self.identity.model)
        policy = model.control
        async with self._live_control_lock:
            allowed = policy.values.get(feature, frozenset())
            if (not self.live_control_available(feature)
                    or (feature is Feature.VOLUME and (delta not in (-1, 1) or target is not None))
                    or (feature is not Feature.VOLUME and (delta is not None or target not in allowed))):
                raise UltimeaCommandError("X40 live V18 control is unavailable or not verified for this value")
            spec = policy.live_wire[feature]
            client = self._client
            generation = self._session_generation

            def same_session() -> bool:
                return (
                    self.model_profile is model and self.live_control_available(feature) and self._client is client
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
                    if target < policy.volume_trial_range[0]:
                        return False
                    if delta > 0 and target > policy.volume_increase_ceiling:
                        raise UltimeaCommandError(f"Volume increase would exceed the tested ceiling (raw {policy.volume_increase_ceiling})")
                    if target > policy.volume_trial_range[1]:
                        raise UltimeaCommandError("X40 volume step would exceed the trial range")
                if current[0] == target:
                    # Fresh matching INFO is sufficient for a true no-op.
                    return False
                payload = bytes([target])
                async with self._command_lock:
                    if (not same_session() or not self._safe_code_authenticated
                            or self._write_uuid is None or self._live_current_raw(feature) != current[0]):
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

