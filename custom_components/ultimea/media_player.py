"""Media player platform for ULTIMEA soundbars."""

from __future__ import annotations

from urllib.parse import quote

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import UltimeaRuntimeData
from .const import Feature, SoundMode, Source
from .device import UltimeaError
from .entity import UltimeaEntity
from .eq_style import identify_style_preset
from .profiles import (
    APOLLO_S40_PRO_PROFILE, APOLLO_VOLUME_CEILING, M20_PRO_PROFILE, M20_VOLUME_MAX, X40_PROFILE,
    profile_for_model,
    can_turn_on,
    source_for_name_for_model,
    source_name_for_model,
    source_options_for_model,
    sound_modes_for_model,
    default_volume_max_for_model,
)

SOURCE_NAMES = {
    Source.EARC: "eARC",
    Source.HDMI: "HDMI",
    Source.OPTICAL: "Optical",
    Source.AUX: "AUX",
    Source.BLUETOOTH: "Bluetooth",
    Source.USB: "USB",
}
SOUND_MODE_NAMES = {
    SoundMode.MOVIE: "Movie",
    SoundMode.MUSIC: "Music",
    SoundMode.VOICE: "Voice",
    SoundMode.SPORT: "Sport",
    SoundMode.STANDARD: "Standard",
    SoundMode.NIGHT: "Night",
    SoundMode.GAME: "Game",
    SoundMode.CUSTOM: "Custom EQ",
    SoundMode.STYLE: "Style",
}
NAME_TO_SOUND_MODE = {value: key for key, value in SOUND_MODE_NAMES.items()}

SOURCE_ICONS = {
    Source.EARC: "mdi:television-speaker",
    Source.HDMI: "mdi:hdmi-port",
    Source.OPTICAL: "mdi:toslink",
    Source.AUX: "mdi:audio-input-stereo-minijack",
    Source.BLUETOOTH: "mdi:bluetooth-audio",
    Source.USB: "mdi:usb-port",
}
SOURCE_BADGES = {
    Source.EARC: "ARC",
    Source.HDMI: "HDMI",
    Source.OPTICAL: "OPT",
    Source.AUX: "AUX",
    Source.BLUETOOTH: "BT",
    Source.USB: "USB",
}
EQ_BADGES = {
    SoundMode.MOVIE: "MOV",
    SoundMode.MUSIC: "MUS",
    SoundMode.VOICE: "VOX",
    SoundMode.SPORT: "SPT",
    SoundMode.STANDARD: "STD",
    SoundMode.NIGHT: "NGT",
    SoundMode.GAME: "GAME",
    SoundMode.CUSTOM: "EQ",
    SoundMode.STYLE: "STY",
}
EQ_ACCENTS = {
    SoundMode.MOVIE: "#ec407a",
    SoundMode.MUSIC: "#7e57c2",
    SoundMode.VOICE: "#26c6da",
    SoundMode.SPORT: "#66bb6a",
    SoundMode.STANDARD: "#78909c",
    SoundMode.NIGHT: "#5c6bc0",
    SoundMode.GAME: "#ffa726",
    SoundMode.CUSTOM: "#00acc1",
    SoundMode.STYLE: "#ab47bc",
}


def _dynamic_media_picture(
    source: Source | None,
    sound_mode: SoundMode | None,
    raw_sound_mode: int | None,
) -> str:
    """Build a compact local SVG showing input and EQ mode together."""
    source_badge = SOURCE_BADGES.get(source, "IN")
    if raw_sound_mode == 0x08 and sound_mode is None:
        eq_badge = "STY"
        accent = "#ab47bc"
    else:
        eq_badge = EQ_BADGES.get(sound_mode, "EQ")
        accent = EQ_ACCENTS.get(sound_mode, "#42a5f5")

    svg = f"""
<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 96 96'>
  <rect width='96' height='96' rx='22' fill='#151a23'/>
  <rect x='8' y='8' width='42' height='22' rx='9' fill='#263241'/>
  <text x='29' y='23' text-anchor='middle' font-family='Arial,sans-serif' font-size='11' font-weight='700' fill='#ffffff'>{source_badge}</text>
  <rect x='49' y='66' width='39' height='22' rx='9' fill='{accent}'/>
  <text x='68.5' y='81' text-anchor='middle' font-family='Arial,sans-serif' font-size='10' font-weight='700' fill='#ffffff'>{eq_badge}</text>
  <path d='M22 43h12l14-12v34L34 53H22z' fill='#ffffff'/>
  <path d='M57 40c5 4 5 12 0 16' fill='none' stroke='{accent}' stroke-width='5' stroke-linecap='round'/>
  <path d='M65 33c10 10 10 20 0 30' fill='none' stroke='{accent}' stroke-width='5' stroke-linecap='round'/>
</svg>""".strip()
    return "data:image/svg+xml," + quote(svg, safe="")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime: UltimeaRuntimeData = entry.runtime_data
    async_add_entities([UltimeaMediaPlayer(runtime.device, runtime.volume_max)])


class UltimeaMediaPlayer(UltimeaEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _unrecorded_attributes = frozenset({"entity_picture"})

    def __init__(self, device, volume_max: int | None) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.identity.serial or device.address}_media_player"
        self._configured_volume_max = volume_max

    @property
    def _volume_max(self) -> int:
        # Profile can be identified after entity setup (existing nickname entries).
        value = self._configured_volume_max
        maximum = max(1, value if value is not None else default_volume_max_for_model(self.device.identity.model))
        profile = profile_for_model(self.device.identity.model)
        if profile is APOLLO_S40_PRO_PROFILE:
            maximum = min(maximum, APOLLO_VOLUME_CEILING)
        elif profile is M20_PRO_PROFILE:
            maximum = min(maximum, M20_VOLUME_MAX)
        return maximum

    def _can_write(self, feature: Feature) -> bool:
        if profile_for_model(self.device.identity.model) is X40_PROFILE:
            # VOLUME is special: only relative steps, never VOLUME_SET.
            return feature is not Feature.VOLUME and self.device.x40_live_control_available(feature)
        return self.device.control_feature_available(feature)

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        features = MediaPlayerEntityFeature(0)
        if self._can_write(Feature.POWER):
            features |= MediaPlayerEntityFeature.TURN_OFF
        if ((self._can_write(Feature.POWER)
                and can_turn_on(self.device.identity.model, self.device.capabilities.features))
                or self.device.x40_live_control_available(Feature.POWER)):
            features |= MediaPlayerEntityFeature.TURN_ON
        if self._can_write(Feature.VOLUME):
            features |= MediaPlayerEntityFeature.VOLUME_SET | MediaPlayerEntityFeature.VOLUME_STEP
        elif self.device.x40_volume_step_available:
            features |= MediaPlayerEntityFeature.VOLUME_STEP
        if self._can_write(Feature.MUTE):
            features |= MediaPlayerEntityFeature.VOLUME_MUTE
        if self._can_write(Feature.SOURCE):
            features |= MediaPlayerEntityFeature.SELECT_SOURCE
        if self._can_write(Feature.SOUND_MODE):
            features |= MediaPlayerEntityFeature.SELECT_SOUND_MODE
        if self.device.bluetooth_playback_available:
            features |= (MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.PAUSE
                         | MediaPlayerEntityFeature.NEXT_TRACK | MediaPlayerEntityFeature.PREVIOUS_TRACK)
        return features

    @property
    def source_list(self) -> list[str] | None:
        if not self._can_write(Feature.SOURCE):
            return None
        return list(source_options_for_model(self.device.identity.model))

    @property
    def sound_mode_list(self) -> list[str] | None:
        if not self._can_write(Feature.SOUND_MODE):
            return None
        supported_modes = sound_modes_for_model(self.device.identity.model)
        names = [
            name
            for mode, name in SOUND_MODE_NAMES.items()
            if mode in supported_modes and mode not in (SoundMode.CUSTOM, SoundMode.STYLE)
        ]
        if SoundMode.CUSTOM in supported_modes or self._can_write(Feature.EQUALIZER):
            names.append(SOUND_MODE_NAMES[SoundMode.CUSTOM])
        if SoundMode.STYLE in supported_modes or self._can_write(Feature.STYLE):
            names.append(SOUND_MODE_NAMES[SoundMode.STYLE])
        return names

    @property
    def state(self) -> MediaPlayerState | None:
        if self.device.state.power is False:
            return MediaPlayerState.OFF
        if self.device.bluetooth_playback_available and self.device.state.bluetooth_playing is not None:
            return MediaPlayerState.PLAYING if self.device.state.bluetooth_playing else MediaPlayerState.PAUSED
        if self.device.state.power is True:
            return MediaPlayerState.ON
        return None

    @property
    def icon(self) -> str:
        if self.device.state.power is False:
            return "mdi:speaker-off"
        return SOURCE_ICONS.get(self.device.state.source, "mdi:speaker")

    @property
    def entity_picture(self) -> str | None:
        if self.device.state.power is False:
            return None
        return _dynamic_media_picture(
            self.device.state.source,
            self.device.state.sound_mode,
            self.device.state.raw_sound_mode,
        )

    @property
    def volume_level(self) -> float | None:
        raw = self.device.state.raw_volume
        if profile_for_model(self.device.identity.model) is X40_PROFILE and self._configured_volume_max is None:
            # The maximum is not known. Preserve the observed raw volume
            # sensor rather than implying it is a measured percentage.
            return None
        return None if raw is None else max(0.0, min(1.0, raw / self._volume_max))

    @property
    def is_volume_muted(self) -> bool | None:
        return self.device.state.muted

    @property
    def source(self) -> str | None:
        if self.device.state.source is None:
            return None
        return source_name_for_model(
            self.device.identity.model,
            self.device.state.source,
        )

    @property
    def sound_mode(self) -> str | None:
        return SOUND_MODE_NAMES.get(self.device.state.sound_mode)

    @property
    def extra_state_attributes(self) -> dict[str, int | str | bool] | None:
        attrs: dict[str, int | str | bool] = {}
        for key, value in (
            ("raw_volume", self.device.state.raw_volume),
            ("raw_source", self.device.state.raw_source),
            ("raw_sound_mode", self.device.state.raw_sound_mode),
            ("protocol_version", self.device.identity.protocol_version),
            ("eq_profile_id", self.device.state.eq_profile_id),
        ):
            if value is not None:
                attrs[key] = value
        if self.device.state.sound_mode is SoundMode.STYLE:
            gains = self.device.state.eq_band_gains_tenths_db
            if self.device.state.eq_profile_id == 0x08 and gains is not None:
                attrs["style_preset"] = identify_style_preset(
                    gains, apollo=profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE
                ) or "custom"
        if self.device.transport:
            attrs["ble_transport"] = self.device.transport
        if self.device.identity.profile:
            attrs["protocol_profile"] = self.device.identity.profile
        return attrs or None

    async def _run(self, coro) -> None:
        try:
            await coro
        except UltimeaError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_media_play(self) -> None:
        await self._run(self.device.async_bluetooth_playback(1))

    async def async_media_pause(self) -> None:
        await self._run(self.device.async_bluetooth_playback(2))

    async def async_media_next_track(self) -> None:
        await self._run(self.device.async_bluetooth_playback(3))

    async def async_media_previous_track(self) -> None:
        await self._run(self.device.async_bluetooth_playback(4))

    async def async_turn_on(self) -> None:
        await self._run(self.device.async_set_power(True))

    async def async_turn_off(self) -> None:
        await self._run(self.device.async_set_power(False))

    async def async_set_volume_level(self, volume: float) -> None:
        await self._run(
            self.device.async_set_volume(
                round(max(0.0, min(1.0, volume)) * self._volume_max)
            )
        )

    async def async_volume_up(self) -> None:
        if profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE:
            await self._run(self.device.async_apollo_adjust_volume(1, self._volume_max))
            return
        if profile_for_model(self.device.identity.model) is X40_PROFILE:
            await self._run(self.device.async_x40_adjust_volume(1))
            return
        raw = self.device.state.raw_volume
        if raw is None:
            raw = await self.device.async_refresh_volume()
        if raw is None:
            raise HomeAssistantError("Unable to read the current ULTIMEA volume")
        if raw < self._volume_max:
            await self._run(self.device.async_set_volume(raw + 1))

    async def async_volume_down(self) -> None:
        if profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE:
            await self._run(self.device.async_apollo_adjust_volume(-1, self._volume_max))
            return
        if profile_for_model(self.device.identity.model) is X40_PROFILE:
            await self._run(self.device.async_x40_adjust_volume(-1))
            return
        raw = self.device.state.raw_volume
        if raw is None:
            raw = await self.device.async_refresh_volume()
        if raw is None:
            raise HomeAssistantError("Unable to read the current ULTIMEA volume")
        await self._run(self.device.async_set_volume(max(0, raw - 1)))

    async def async_mute_volume(self, mute: bool) -> None:
        await self._run(self.device.async_set_mute(mute))

    async def async_select_source(self, source: str) -> None:
        target = source_for_name_for_model(self.device.identity.model, source)
        if target is None:
            raise HomeAssistantError(
                f"Unsupported ULTIMEA source for this model: {source}"
            )
        await self._run(self.device.async_set_source(target))

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        try:
            target = NAME_TO_SOUND_MODE[sound_mode]
        except KeyError as err:
            raise HomeAssistantError(f"Unsupported ULTIMEA sound mode: {sound_mode}") from err
        await self._run(self.device.async_set_sound_mode(target))
