"""Companion Auto-off switch for virtual lights.

Every virtual light config entry gets one "<name> Auto-off" switch. ON (the
default) means normal behavior; OFF suspends all of the light's automatic
turn-offs (exactly like a configured keep-on entity being on) until it is
turned back on. Turn-ons and manual control are never affected.

The switch mirrors its state into hass.data[DOMAIN][entry_id] and sends it
to the light through the dispatcher, so the coupling doesn't depend on entity
IDs. Once Home Assistant runs, the entry sets this platform up before the
light's, so a light that seeds as soon as it is added reads the restored state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import ENTITY_ID_FORMAT, SwitchEntity
from homeassistant.const import STATE_OFF, EntityCategory
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    CONF_ENTITY_TYPE,
    DATA_AUTO_OFF_ENABLED,
    DOMAIN,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    SIGNAL_AUTO_OFF_TOGGLED,
)
from .helpers import (
    EntityIdFollowingRestoreEntity,
    entry_device_info,
    suggested_entity_id,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Auto-off switch for a virtual light entry."""
    if entry.data[CONF_ENTITY_TYPE] in (
        ENTITY_TYPE_LIGHT,
        ENTITY_TYPE_SCHEDULED_LIGHT,
    ):
        entity = AutoOffSwitch(hass, entry)
        # Parallel the light's explicit entity ID:
        # light.kitchen -> switch.kitchen_auto_off.
        if entity_id := suggested_entity_id(
            hass, entry, ENTITY_ID_FORMAT, suffix="_auto_off"
        ):
            entity.entity_id = entity_id
        async_add_entities([entity])


class AutoOffSwitch(SwitchEntity, EntityIdFollowingRestoreEntity):
    """Enables/disables a virtual light's automatic turn-offs."""

    # Keeps an action aimed at the light's area or device from switching this.
    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True
    _attr_name = "Auto-off"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the auto-off switch."""
        self.hass = hass
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_auto_off"
        self._attr_device_info = entry_device_info(entry)
        self._attr_is_on = True

    async def async_added_to_hass(self) -> None:
        """Restore the previous state and send it to the light."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._attr_is_on = last is None or last.state != STATE_OFF
        self._send_to_light()

    async def async_will_remove_from_hass(self) -> None:
        """Release the hold when the switch is disabled; a reload keeps it."""
        await super().async_will_remove_from_hass()
        if self.registry_entry is not None and self.registry_entry.disabled:
            self._attr_is_on = True
            self._send_to_light()

    async def async_removed_from_registry(self) -> None:
        """Release the hold when the switch is deleted: nothing else can."""
        self._attr_is_on = True
        self._send_to_light()
        # The switch that a reload adds back restores this, not the hold.
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Re-enable the light's automatic turn-offs."""
        self._attr_is_on = True
        self._send_to_light()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Suspend the light's automatic turn-offs."""
        self._attr_is_on = False
        self._send_to_light()
        self.async_write_ha_state()

    def _send_to_light(self) -> None:
        """Mirror the state into hass.data and send it to the virtual light."""
        entry_data = self.hass.data.get(DOMAIN, {}).get(self._entry_id)
        if entry_data is not None:
            entry_data[DATA_AUTO_OFF_ENABLED] = self._attr_is_on
        async_dispatcher_send(self.hass, SIGNAL_AUTO_OFF_TOGGLED.format(self._entry_id))
