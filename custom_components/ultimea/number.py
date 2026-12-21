"""Custom EQ and capture-backed audio level entities for ULTIMEA models."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import UltimeaRuntimeData
from .const import Feature
from .device import UltimeaError
from .entity import UltimeaEntity
from .profiles import APOLLO_S40_PRO_PROFILE, LEVEL_CHANNELS, LEVEL_LIMITS, can_write_feature, profile_for_model
from .protocol import EQ_CUSTOM_PROFILE, EQ_FREQUENCIES_HZ


def _frequency_label(hz: int) -> str:
    return f"{hz // 1000} kHz" if hz >= 1000 else f"{hz} Hz"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime: UltimeaRuntimeData = entry.runtime_data
    if can_write_feature(
        runtime.device.identity.model,
        Feature.EQUALIZER,
        runtime.device.capabilities.features,
    ):
        async_add_entities(
            [
                UltimeaEqualizerBand(runtime.device, i, hz)
                for i, hz in enumerate(EQ_FREQUENCIES_HZ)
            ]
        )
    levels = [
        UltimeaAudioLevel(runtime.device, feature, index, channel)
        for feature, channels in LEVEL_CHANNELS.items()
        if can_write_feature(runtime.device.identity.model, feature, runtime.device.capabilities.features)
        for index, channel in enumerate(channels)
    ]
    if levels:
        async_add_entities(levels)


class UltimeaAudioLevel(UltimeaEntity, NumberEntity):
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:tune-vertical"

    def __init__(self, device, feature: Feature, index: int, channel: str) -> None:
        super().__init__(device)
        self._feature = feature
        self._index = index
        self._attr_translation_key = channel
        self._attr_unique_id = f"{device.identity.serial or device.address}_level_{channel}"
        self._attr_native_min_value = -LEVEL_LIMITS[feature]
        self._attr_native_max_value = LEVEL_LIMITS[feature]

    @property
    def available(self) -> bool:
        return super().available and self.device.state.power is not False and self.native_value is not None

    @property
    def native_value(self) -> int | None:
        levels = self.device.state.audio_levels.get(self._feature)
        return levels[self._index] if levels is not None else None

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.device.async_set_audio_level(self._feature, self._index, value)
        except UltimeaError as err:
            raise HomeAssistantError(str(err)) from err


class UltimeaEqualizerBand(UltimeaEntity, NumberEntity):
    _attr_native_min_value = -6.0
    _attr_native_max_value = 6.0
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = "dB"
    _attr_mode = NumberMode.SLIDER
    _attr_translation_key = "equalizer_band"

    def __init__(self, device, index: int, frequency: int) -> None:
        super().__init__(device)
        self._index = index
        self._frequency = frequency
        self._attr_unique_id = f"{device.identity.serial or device.address}_eq_{frequency}hz"
        self._attr_translation_placeholders = {"frequency": _frequency_label(frequency)}

    @property
    def available(self) -> bool:
        if profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE:
            return (super().available and self.device.control_feature_available(Feature.EQUALIZER)
                    and self.device.state.power is True
                    and self.device.state.raw_sound_mode == EQ_CUSTOM_PROFILE
                    and self.device.state.eq_profile_id == EQ_CUSTOM_PROFILE
                    and self.device.state.eq_band_gains_tenths_db is not None)
        return super().available and self.device.state.raw_sound_mode == EQ_CUSTOM_PROFILE

    @property
    def native_value(self) -> float | None:
        if (profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE
                and not self.available):
            return None
        gains = self.device.state.eq_band_gains_tenths_db
        if gains is None or self._index >= len(gains):
            return None
        return gains[self._index] / 10.0

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        attrs = {"frequency_hz": self._frequency}
        if self.device.state.eq_profile_id is not None:
            attrs["eq_profile_id"] = self.device.state.eq_profile_id
        return attrs

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.device.async_set_eq_band(self._index, round(float(value) * 10))
        except UltimeaError as err:
            raise HomeAssistantError(str(err)) from err
