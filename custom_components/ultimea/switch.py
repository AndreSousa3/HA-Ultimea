"""Switch entities for hardware-verified ULTIMEA controls."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import UltimeaRuntimeData
from .const import Feature
from .device import UltimeaError
from .entity import UltimeaEntity
from .profiles import M20_PRO_PROFILE, can_write_feature, profile_for_model


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime: UltimeaRuntimeData = entry.runtime_data
    if can_write_feature(
        runtime.device.identity.model,
        Feature.XUPMIX,
        runtime.device.capabilities.features,
    ):
        async_add_entities([UltimeaXUpmixSwitch(runtime.device)])
    # Keep the observed mute binary sensor read-only. Offer an explicit
    # switch for the M20 Pro where the media-player mute action was missed.
    if (profile_for_model(runtime.device.identity.model) is M20_PRO_PROFILE
            and can_write_feature(runtime.device.identity.model, Feature.MUTE,
                                  runtime.device.capabilities.features)):
        async_add_entities([UltimeaMuteSwitch(runtime.device)])


class UltimeaXUpmixSwitch(UltimeaEntity, SwitchEntity):
    _attr_translation_key = "xupmix"
    _attr_icon = "mdi:surround-sound"

    def __init__(self, device) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.identity.serial or device.address}_xupmix"

    @property
    def is_on(self) -> bool | None:
        return self.device.state.xupmix_enabled

    async def _set(self, enabled: bool) -> None:
        try:
            await self.device.async_set_xupmix(enabled)
        except UltimeaError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


class UltimeaMuteSwitch(UltimeaEntity, SwitchEntity):
    _attr_translation_key = "mute"
    _attr_icon = "mdi:volume-off"

    def __init__(self, device) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.identity.serial or device.address}_mute"

    @property
    def available(self) -> bool:
        return (super().available and self.device.state.power is not False
                and self.device.control_feature_available(Feature.MUTE))

    @property
    def is_on(self) -> bool | None:
        return self.device.state.muted

    async def _set(self, muted: bool) -> None:
        if not self.available:
            raise HomeAssistantError("Mute control is unavailable")
        try:
            await self.device.async_set_mute(muted)
        except UltimeaError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)
