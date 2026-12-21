"""Configuration select entities for ULTIMEA."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import UltimeaRuntimeData
from .const import (
    Brightness,
    Feature,
    MINUTES_TO_STANDBY,
    PromptSound,
    ScreenTimeout,
    STANDBY_TO_MINUTES,
    Standby,
    SoundMode,
)
from .device import UltimeaDevice, UltimeaError
from .entity import UltimeaEntity
from .eq_style import identify_style_preset
from .protocol import EQ_STYLE_PROFILE
from .profiles import can_write_feature, profile_for_model


@dataclass(frozen=True, kw_only=True)
class UltimeaSelectDescription(SelectEntityDescription):
    feature: Feature
    getter: Callable[[UltimeaDevice], str | None]
    setter: Callable[[UltimeaDevice, str], Awaitable[None]]


async def _set_brightness(device: UltimeaDevice, value: str) -> None:
    await device.async_set_brightness(Brightness(value))


async def _set_screen_timeout(device: UltimeaDevice, value: str) -> None:
    await device.async_set_screen_timeout(ScreenTimeout(value))


async def _set_prompt_sound(device: UltimeaDevice, value: str) -> None:
    await device.async_set_prompt_sound(PromptSound(value))


async def _set_standby(device: UltimeaDevice, value: str) -> None:
    await device.async_set_standby_minutes(STANDBY_TO_MINUTES[Standby(value)])


async def _set_style(device: UltimeaDevice, value: str) -> None:
    await device.async_set_style_preset(value)


def _get_style(device: UltimeaDevice) -> str | None:
    gains = device.state.eq_band_gains_tenths_db
    if (device.state.sound_mode is not SoundMode.STYLE
            or device.state.eq_profile_id != EQ_STYLE_PROFILE or gains is None):
        return None
    return identify_style_preset(gains, presets=profile_for_model(device.identity.model).style_presets)


STYLE_SELECT = UltimeaSelectDescription(
    key="style_preset", translation_key="style_preset", feature=Feature.STYLE, entity_category=None,
    options=["flat", "bass", "top", "rock", "right", "classical", "bottom", "pop", "left"],
    getter=_get_style, setter=_set_style,
)


SELECTS = (
    UltimeaSelectDescription(
        key="display_brightness", translation_key="display_brightness",
        entity_category=EntityCategory.CONFIG, feature=Feature.BRIGHTNESS,
        options=[item.value for item in Brightness if item is not Brightness.OFF],
        getter=lambda d: d.state.brightness.value if d.state.brightness else None,
        setter=_set_brightness,
    ),
    UltimeaSelectDescription(
        key="screen_timeout", translation_key="screen_timeout",
        entity_category=EntityCategory.CONFIG, feature=Feature.SCREEN_TIMEOUT,
        options=[item.value for item in ScreenTimeout],
        getter=lambda d: d.state.screen_timeout.value if d.state.screen_timeout else None,
        setter=_set_screen_timeout,
    ),
    UltimeaSelectDescription(
        key="prompt_sound", translation_key="prompt_sound",
        entity_category=EntityCategory.CONFIG, feature=Feature.PROMPT_SOUND,
        options=[item.value for item in PromptSound],
        getter=lambda d: d.state.prompt_sound.value if d.state.prompt_sound else None,
        setter=_set_prompt_sound,
    ),
    UltimeaSelectDescription(
        key="auto_standby", translation_key="auto_standby",
        entity_category=EntityCategory.CONFIG, feature=Feature.AUTO_STANDBY,
        options=[item.value for item in Standby],
        getter=lambda d: (
            standby.value
            if (standby := MINUTES_TO_STANDBY.get(d.state.standby_minutes)) is not None
            else None
        ),
        setter=_set_standby,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime: UltimeaRuntimeData = entry.runtime_data
    descriptions = SELECTS
    if profile_for_model(runtime.device.identity.model).style_select:
        descriptions += (STYLE_SELECT,)
    async_add_entities(
        [
            UltimeaSelect(runtime.device, description)
            for description in descriptions
            if can_write_feature(
                runtime.device.identity.model,
                description.feature,
                runtime.device.capabilities.features,
            )
        ]
    )


class UltimeaSelect(UltimeaEntity, SelectEntity):
    entity_description: UltimeaSelectDescription

    def __init__(self, device: UltimeaDevice, description: UltimeaSelectDescription) -> None:
        super().__init__(device)
        self.entity_description = description
        self._attr_unique_id = f"{device.identity.serial or device.address}_{description.key}"
        if description.feature is Feature.STYLE:
            self._attr_options = [name for name in description.options
                                  if name in profile_for_model(device.identity.model).style_presets]
        if (description.feature is Feature.BRIGHTNESS
                and profile_for_model(device.identity.model).display_off):
            self._attr_options = [item.value for item in Brightness]
        if (description.feature is Feature.AUTO_STANDBY
                and profile_for_model(device.identity.model).standby_values):
            self._attr_options = [option.value for option in Standby
                                  if STANDBY_TO_MINUTES[option] in profile_for_model(device.identity.model).standby_values]
        elif description.feature is Feature.AUTO_STANDBY and device.capabilities.standby_options:
            supported = {
                MINUTES_TO_STANDBY[m].value
                for m in device.capabilities.standby_options
                if m in MINUTES_TO_STANDBY
            }
            if supported:
                self._attr_options = [x for x in description.options if x in supported]

    @property
    def available(self) -> bool:
        return super().available and self.device.control_feature_available(self.entity_description.feature)

    @property
    def current_option(self) -> str | None:
        current = self.entity_description.getter(self.device)
        if (self.entity_description.feature in (Feature.BRIGHTNESS, Feature.AUTO_STANDBY)
                and (profile_for_model(self.device.identity.model).display_off
                     or profile_for_model(self.device.identity.model).standby_values)):
            return current if current in self.options else None
        return current

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise HomeAssistantError(f"Unsupported option: {option}")
        try:
            await self.entity_description.setter(self.device, option)
        except UltimeaError as err:
            raise HomeAssistantError(str(err)) from err
