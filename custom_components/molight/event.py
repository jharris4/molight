"""Companion Events entity for virtual lights and occupancy sensors.

Every virtual light entry gets one "<name> Events"
entity, as does every occupancy sensor entry. The light or sensor sends
what it did on a per-entry dispatcher signal, as the Auto-off switch does,
and this entity records it as its last event: the state is the time,
event_type says what happened and the attributes say why. An automation
triggers on it with Home Assistant's "Event received" trigger.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.event import (
    DOMAIN as EVENT_DOMAIN,
    ENTITY_ID_FORMAT,
    EventEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import async_generate_entity_id

from .const import (
    CONF_ENTITY_TYPE,
    CONF_NAME,
    DOMAIN,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    LIGHT_EVENT_TYPES,
    OCCUPANCY_EVENT_TYPES,
    SIGNAL_EVENT,
)
from .helpers import (
    EntityIdFollowingRestoreEntity,
    entry_device_info,
    entry_settings,
    suggested_entity_id,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

# EventEntity's private last-event time, as Python names it from outside.
_LAST_TRIGGERED = "_EventEntity__last_event_triggered"

_EVENT_TYPES = {
    ENTITY_TYPE_LIGHT: LIGHT_EVENT_TYPES,
    ENTITY_TYPE_SCHEDULED_LIGHT: LIGHT_EVENT_TYPES,
    ENTITY_TYPE_OCCUPANCY: OCCUPANCY_EVENT_TYPES,
    ENTITY_TYPE_COMBINED_OCCUPANCY: OCCUPANCY_EVENT_TYPES,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Events entity for a light or occupancy sensor entry."""
    event_types = _EVENT_TYPES.get(entry.data[CONF_ENTITY_TYPE])
    if event_types is None:
        return
    entity = MoLightEvents(entry, event_types)
    # Parallel the owner's explicit entity ID: light.kitchen -> event.kitchen_events.
    entity_id = suggested_entity_id(hass, entry, ENTITY_ID_FORMAT, suffix="_events")
    if entity_id is None and not er.async_get(hass).async_get_entity_id(
        EVENT_DOMAIN, DOMAIN, entity.unique_id
    ):
        # Derived, it would start with the area of a device that has one.
        entity_id = async_generate_entity_id(
            ENTITY_ID_FORMAT, f"{entry_settings(entry)[CONF_NAME]} Events", hass=hass
        )
    if entity_id:
        entity.entity_id = entity_id
    async_add_entities([entity])


class MoLightEvents(EventEntity, EntityIdFollowingRestoreEntity):
    """Records the last thing a virtual light or occupancy sensor did."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_name = "Events"
    _attr_should_poll = False
    _attr_translation_key = "events"

    def __init__(self, entry: ConfigEntry, event_types: list[str]) -> None:
        """Initialize the Events entity."""
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_events"
        self._attr_device_info = entry_device_info(entry)
        self._attr_event_types = list(event_types)

    async def async_added_to_hass(self) -> None:
        """Listen for what the owner sends."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_EVENT.format(self._entry_id), self._on_event
            )
        )

    @callback
    def _on_event(self, event_type: str, attributes: dict[str, Any]) -> None:
        """Record what the owner sent as the last event."""
        last = getattr(self, _LAST_TRIGGERED, None)
        self._trigger_event(event_type, attributes)
        # Home Assistant 2026.8+ does this itself: two events in one
        # millisecond must still be two state changes.
        if last is not None:
            triggered = max(
                getattr(self, _LAST_TRIGGERED), last + timedelta(milliseconds=1)
            )
            setattr(self, _LAST_TRIGGERED, triggered)
        self.async_write_ha_state()
