"""Read-only mute state for soundbars with observed status entities."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import UltimeaRuntimeData
from .const import Feature
from .entity import UltimeaEntity
from .profiles import profile_for_model


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime: UltimeaRuntimeData = entry.runtime_data
    device = runtime.device
    if profile_for_model(device.identity.model).observed_state_sensors and device.supports(Feature.MUTE):
        async_add_entities([UltimeaObservedMute(device)])


class UltimeaObservedMute(UltimeaEntity, BinarySensorEntity):
    """Report the decoded mute bit without exposing a write."""

    _attr_translation_key = "observed_mute"
    _attr_icon = "mdi:volume-mute"

    def __init__(self, device) -> None:
        super().__init__(device)
        self._attr_unique_id = f"{device.identity.serial or device.address}_observed_mute"

    @property
    def is_on(self) -> bool | None:
        return self.device.state.muted
