"""Companion picker for a virtual light that offers settings presets.

"<name> Settings Preset" switches the light between its own settings and those
of the presets it offers. Picking one stores the choice with the light's entry,
which reloads the light on those settings; its own settings stay as they are.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.select import ENTITY_ID_FORMAT, SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import split_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import async_generate_entity_id

from .const import (
    CONF_ENTITY_TYPE,
    CONF_NAME,
    CONF_SETTINGS_PRESET,
    DOMAIN,
    OPTION_OWN_SETTINGS,
    SIGNAL_PRESET_EDITED,
)
from .helpers import (
    VIRTUAL_LIGHT_TYPES,
    entry_device_info,
    entry_settings,
    offered_presets,
    settings_as_options,
    settings_preset_option,
    suggested_entity_id,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

_SUFFIX = "_settings_preset"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Settings Preset picker for a light that offers presets."""
    if entry.data[CONF_ENTITY_TYPE] not in VIRTUAL_LIGHT_TYPES:
        return
    entity = SettingsPresetSelect(hass, entry)
    # Parallel the light's entity ID, as it is now: light.kitchen ->
    # select.kitchen_settings_preset. Derived, it would start with the area.
    light = er.async_get(hass).async_get_entity_id(LIGHT_DOMAIN, DOMAIN, entry.entry_id)
    entity_id = (
        async_generate_entity_id(
            ENTITY_ID_FORMAT, f"{split_entity_id(light)[1]}{_SUFFIX}", hass=hass
        )
        if light
        else suggested_entity_id(hass, entry, ENTITY_ID_FORMAT, suffix=_SUFFIX)
    )
    if entity_id:
        entity.entity_id = entity_id
    async_add_entities([entity])


class SettingsPresetSelect(SelectEntity):
    """Picks the settings that a virtual light uses."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True
    _attr_name = "Settings Preset"
    _attr_should_poll = False
    _attr_translation_key = "settings_preset"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the picker."""
        self.hass = hass
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_settings_preset"
        self._attr_device_info = entry_device_info(entry)

    async def async_added_to_hass(self) -> None:
        """Follow the names of the presets."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_PRESET_EDITED, self.async_write_ha_state
            )
        )

    @property
    def options(self) -> list[str]:
        """Return the light's own settings and the names of its presets."""
        return [
            OPTION_OWN_SETTINGS,
            *(_name(preset) for preset in offered_presets(self.hass, self._entry)),
        ]

    @property
    def current_option(self) -> str:
        """Return the name of the chosen preset."""
        return settings_preset_option(self.hass, self._entry)

    async def async_select_option(self, option: str) -> None:
        """Store the choice, and return once the light has reloaded on it."""
        if option == self.current_option:
            return  # writing it would reload the light and restart its timer
        # Lets a light finish writing the change whose event made this pick.
        await asyncio.sleep(0)
        settings = settings_as_options(entry_settings(self._entry))
        settings.pop(CONF_SETTINGS_PRESET, None)
        for preset in offered_presets(self.hass, self._entry):
            if _name(preset) == option:
                settings[CONF_SETTINGS_PRESET] = preset.entry_id
        self.hass.config_entries.async_update_entry(self._entry, options=settings)
        # The update listener is already reloading the entry, or waiting to: the
        # lock goes to whoever asked first, so this gets it after that reload.
        async with self._entry.setup_lock:
            pass


def _name(preset: ConfigEntry) -> str:
    return entry_settings(preset)[CONF_NAME]
