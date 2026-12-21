"""Diagnostic sensors for decoded ULTIMEA capabilities."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import UltimeaRuntimeData
from .const import ABILITY_FIELD_NAMES, ABILITY_INTEGER_FIELDS, Feature, SoundMode
from .entity import UltimeaEntity
from .eq_style import identify_style_preset
from .protocol import EQ_FREQUENCIES_HZ, EQ_STYLE_PROFILE
from .profiles import APOLLO_S40_PRO_PROFILE, APOLLO_VOLUME_CEILING, X40_PROFILE, X40_LIVE_WIRE, X40_VOLUME_TRIAL_MIN, X40_VOLUME_TRIAL_MAX, X40_VOLUME_INCREASE_CEILING, profile_for_model, source_name_for_model


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    runtime: UltimeaRuntimeData = entry.runtime_data
    entities: list[SensorEntity] = [UltimeaCapabilitiesSensor(runtime.device)]
    if runtime.device.supports(Feature.STYLE):
        entities.extend(UltimeaStyleBand(runtime.device, i, hz) for i, hz in enumerate(EQ_FREQUENCIES_HZ))
    # Give models with read-only evidence visible status sensors.
    if profile_for_model(runtime.device.identity.model).observed_state_sensors:
        entities.extend(
            UltimeaObservedStateSensor(runtime.device, feature)
            for feature in (Feature.VOLUME, Feature.SOURCE, Feature.SOUND_MODE)
            if runtime.device.supports(feature)
        )
    async_add_entities(entities)


class UltimeaCapabilitiesSensor(UltimeaEntity, SensorEntity):
    _attr_translation_key = "capabilities"
    _attr_icon = "mdi:list-status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, device) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.identity.serial or device.address}_capabilities"

    @property
    def native_value(self) -> int:
        return len(self.device.capabilities.raw_ability_flags)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        raw = self.device.capabilities.raw_ability_flags
        attrs: dict[str, object] = {
            "raw_ability_flags": list(raw),
            "safe_features": sorted(x.value for x in self.device.capabilities.features),
            "readable_features": sorted(x.value for x in self.device.capabilities.features),
            "writable_features": sorted(
                x.value for x in self.device.capabilities.features
                if self.device.control_feature_available(x)
            ),
            "model_profile": profile_for_model(self.device.identity.model).key,
        }
        if profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE:
            attrs["experimental_volume_write_ceiling"] = APOLLO_VOLUME_CEILING
        if profile_for_model(self.device.identity.model) is X40_PROFILE:
            attrs["experimental_volume_step_available"] = self.device.x40_volume_step_available
            attrs["experimental_volume_step_range"] = [X40_VOLUME_TRIAL_MIN, X40_VOLUME_TRIAL_MAX]
            attrs["experimental_volume_increase_ceiling"] = X40_VOLUME_INCREASE_CEILING
            attrs["verified_live_controls"] = sorted(
                "volume_step" if f is Feature.VOLUME else f.value
                for f in X40_LIVE_WIRE if self.device.x40_live_control_available(f)
            )
        for index, value in enumerate(raw):
            if index >= len(ABILITY_FIELD_NAMES):
                break
            name = ABILITY_FIELD_NAMES[index]
            attrs[name] = int(value) if name in ABILITY_INTEGER_FIELDS else bool(value)
        if self.device.identity.protocol_version is not None:
            attrs["protocol_version"] = self.device.identity.protocol_version
        if self.device.transport:
            attrs["ble_transport"] = self.device.transport
        return attrs


class UltimeaObservedStateSensor(UltimeaEntity, SensorEntity):
    """Visible read-only states; never sends any SET commands."""

    _OBSERVED = {
        Feature.VOLUME: ("observed_volume", "mdi:volume-high"),
        Feature.SOURCE: ("observed_source", "mdi:audio-input-stereo-minijack"),
        Feature.SOUND_MODE: ("observed_sound_mode", "mdi:equalizer"),
    }

    def __init__(self, device, feature: Feature) -> None:
        super().__init__(device)
        self._feature = feature
        self._attr_translation_key, self._attr_icon = self._OBSERVED[feature]
        self._attr_unique_id = (
            f"{device.identity.serial or device.address}_observed_{feature.value}"
        )
        if (
            feature is Feature.VOLUME
            and profile_for_model(device.identity.model).key == "aura_a40"
        ):
            # Only A40 V56 has a documented 100-level volume system here.
            # A60 Pro's raw value must not imply an unverified percentage.
            self._attr_native_unit_of_measurement = "%"

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        if self._feature is Feature.SOURCE and self.device.state.raw_source is not None:
            return {"raw_source": self.device.state.raw_source}
        if self._feature is Feature.SOUND_MODE and self.device.state.raw_sound_mode is not None:
            return {"raw_sound_mode": self.device.state.raw_sound_mode}
        return {}

    @property
    def native_value(self) -> int | str | None:
        if self._feature is Feature.VOLUME:
            return self.device.state.raw_volume
        if self._feature is Feature.SOURCE:
            source = self.device.state.source
            return (
                source_name_for_model(self.device.identity.model, source)
                if source is not None else None
            )
        mode = self.device.state.sound_mode
        if mode is SoundMode.CUSTOM:
            return "Custom EQ"
        return mode.value.replace("_", " ").title() if mode is not None else None


class UltimeaStyleBand(UltimeaEntity, SensorEntity):
    """One confirmed Style gain; unknown is never displayed as zero."""

    _attr_translation_key = "style_band"
    _attr_icon = "mdi:equalizer"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = "dB"
    _attr_suggested_display_precision = 1

    def __init__(self, device, index: int, frequency: int) -> None:
        super().__init__(device)
        self._index = index
        self._frequency = frequency
        self._attr_unique_id = f"{device.identity.serial or device.address}_style_{frequency}hz"
        label = f"{frequency // 1000} kHz" if frequency >= 1000 else f"{frequency} Hz"
        self._attr_translation_placeholders = {"frequency": label}

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.device.state.power is not False
            and self.device.state.sound_mode is SoundMode.STYLE
            and self.device.state.eq_profile_id == EQ_STYLE_PROFILE
            and self.device.state.eq_band_gains_tenths_db is not None
        )

    @property
    def native_value(self) -> float | None:
        if not self.available:
            return None
        gains = self.device.state.eq_band_gains_tenths_db
        return gains[self._index] / 10.0 if gains is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        attrs: dict[str, object] = {"frequency_hz": self._frequency, "eq_profile_id": EQ_STYLE_PROFILE}
        if self.available:
            gains = self.device.state.eq_band_gains_tenths_db
            if gains is not None:
                attrs["style_preset"] = identify_style_preset(
                    gains, apollo=profile_for_model(self.device.identity.model) is APOLLO_S40_PRO_PROFILE
                ) or "custom"
        return attrs
