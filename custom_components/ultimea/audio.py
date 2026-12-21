"""Common signed-level and full-curve EQ/Style operations.

Model profiles define allowed capabilities, presets, and the passive curve-read
policy; control adapters define transaction confirmation. Mode-table ACKs for
ordinary selectors are never treated as proof of editable gain support.
"""
from __future__ import annotations

from .const import CMD_SOUND_MODE, GROUP_CONTROL, GROUP_INFO, INFO_POWER, INFO_SOUND_MODE, Feature, SoundMode, TRANSPORT_COMMON
from .device import UltimeaCommandError
from .eq_style import build_style_payload, parse_curve_profile
from .profiles import ControlStrategy, LEVEL_CHANNELS, LEVEL_LIMITS, LEVEL_WIRE_FEATURES, can_write_feature, decode_sound_mode_value, profile_for_model, sound_mode_value_for_model
from .protocol import EQ_CUSTOM_PROFILE, EQ_STYLE_PROFILE, EQ_FREQUENCIES_HZ, EQ_GAIN_MIN_TENTHS_DB, EQ_GAIN_MAX_TENTHS_DB, EQ_GAIN_STEP_TENTHS_DB, UltimeaEqualizerPayload, UltimeaFrame, build_equalizer_payload


class AdvancedAudioMixin:
    """Shared audio implementation for the runtime, over its BLE primitives."""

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
        eq = parse_curve_profile(data)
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
        eq = parse_curve_profile(frame.data)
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
            eq = parse_curve_profile(frame.data)
            if eq is None or eq.profile != self._profile_reply_expected:
                return
        super()._resolve_pending(frame)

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
            if (profile.tone_reads_awake_only and feature is Feature.TONE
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

    async def async_set_sound_mode(self, mode: SoundMode) -> None:
        async with self._sound_mode_lock:
            if self.model_profile.control.strategy is ControlStrategy.LIVE_READBACK:
                await self._async_live_control(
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
        if feature is None or not self.control_feature_available(feature):
            raise UltimeaCommandError("Custom profile is not hardware-verified on this device")
        if self.model_profile.full_curve_info_only:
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
            frame = await self._async_guarded_control(
                feature, self.model_profile.wire_spec(feature).write.command, bytes([profile]), timeout=2.5,
            )
            eq = parse_curve_profile(frame.data) if frame is not None else None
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
                self.model_profile.wire_spec(feature).write.group,
                self.model_profile.wire_spec(feature).write.command, bytes([profile]),
                expected_data=None, timeout=2.5,
            )
            eq = parse_curve_profile(frame.data)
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

    async def _async_write_curve_locked(
        self, feature: Feature, payload: bytes, *,
        expected_custom_curve: tuple[int, ...] | None = None,
        expected_custom_generation: int | None = None,
    ) -> None:
        """Shared full-table setter. Dispatch through the profile's transaction policy."""
        spec = self.model_profile.wire_spec(feature)
        if not self.control_feature_available(feature) or spec is None or spec.write is None:
            raise UltimeaCommandError("Curve write is not hardware-verified on this device")
        requested = parse_curve_profile(payload)
        expected_profile = {Feature.EQUALIZER: EQ_CUSTOM_PROFILE, Feature.STYLE: EQ_STYLE_PROFILE}.get(feature)
        if requested is None or requested.profile != expected_profile:
            raise UltimeaCommandError("Invalid sound profile table")
        if self.model_profile.control.strategy is ControlStrategy.GUARDED_ECHO:
            frame = await self._async_guarded_control(
                feature, spec.write.command, payload, timeout=2.5,
                expected_custom_curve=expected_custom_curve,
                expected_custom_generation=expected_custom_generation,
            )
        else:
            if feature is Feature.STYLE:
                await self.async_ensure_connected()
                self._clear_profile_curve()
            generation = self._session_generation
            frame = await self._async_request(
                spec.write.group, spec.write.command, payload,
                expected_data=payload, timeout=2.5,
            )
            if generation != self._session_generation:
                raise UltimeaCommandError("Sound profile Bluetooth session changed")
        confirmed = parse_curve_profile(frame.data) if frame is not None else None
        if confirmed != requested:
            raise UltimeaCommandError("Sound profile curve was not confirmed")
        self._apply_custom_profile(confirmed.profile, confirmed.gains_tenths_db)
        self._async_notify_listeners()

    async def async_set_style_preset(self, preset: str) -> None:
        """Apply an exact captured preset using the shared curve writer."""
        if not self.control_feature_available(Feature.STYLE):
            raise UltimeaCommandError("Style is not hardware-verified on this device")
        try:
            payload = build_style_payload(preset, presets=self.model_profile.style_presets)
        except ValueError as err:
            raise UltimeaCommandError(str(err)) from err
        async with self._sound_mode_lock:
            if self.model_profile.control.strategy is ControlStrategy.GUARDED_ECHO:
                # The guarded profile explicitly selects Style before editing.
                with self._connection_activity():
                    await self._async_read_profile_locked(EQ_STYLE_PROFILE, activate=True)
                    await self._async_write_curve_locked(Feature.STYLE, payload)
            else:
                await self._async_write_curve_locked(Feature.STYLE, payload)

    async def async_reset_style(self) -> None:
        """Select Style and reset its curve to the recorded neutral/center values."""
        await self.async_set_style_preset("flat")

    async def async_set_eq_band(self, index: int, gain_tenths_db: int) -> None:
        """Edit Custom EQ only, never silently replace a selected Style curve."""
        if not 0 <= int(index) < len(EQ_FREQUENCIES_HZ):
            raise ValueError(f"Invalid EQ band index: {index}")
        if not self.control_feature_available(Feature.EQUALIZER):
            raise UltimeaCommandError("10-band equalizer is not supported by this device")
        if self.model_profile.full_curve_info_only:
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
                    await self._async_write_curve_locked(
                        Feature.EQUALIZER, payload, expected_custom_curve=gains,
                        expected_custom_generation=generation,
                    )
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
            await self._async_write_curve_locked(Feature.EQUALIZER, payload)

