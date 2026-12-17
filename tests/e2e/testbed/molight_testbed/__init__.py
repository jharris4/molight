"""Persistent simulated entities for live MoLight end-to-end tests."""

from __future__ import annotations

import asyncio
import logging
from copy import deepcopy
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    label_registry as lr,
)
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_loaded_integration

from .const import (
    ATTR_AVAILABLE,
    ATTR_BEHAVIOR,
    ATTR_DEVICE,
    ATTR_EVENT_TYPE,
    ATTR_NEW_ENTITY_ID,
    ATTR_PARKED,
    ATTR_SECONDS,
    DATA_CONTROLLER,
    DEFAULT_STATES,
    DOMAIN,
    PLATFORMS,
    SERVICE_CHANGE_ENTITY_ID,
    SERVICE_DISABLE_ENTITY,
    SERVICE_FIRE_EVENT,
    SERVICE_PARK_SELECT,
    SERVICE_SET_AVAILABLE,
    SERVICE_SET_BEHAVIOR,
    SERVICE_SET_DEVICE,
    SERVICE_SET_STARTUP_DELAY,
    SERVICE_SET_STATE,
    SERVICE_SLOW_VIRTUAL_LIGHTS,
    STORAGE_KEY,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

SET_STATE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required("state"): vol.Any(str, int, float, bool),
        vol.Optional("attributes", default={}): dict,
    }
)
SET_AVAILABLE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_AVAILABLE): cv.boolean,
    }
)
SET_BEHAVIOR_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_BEHAVIOR): dict,
    }
)
SET_STARTUP_DELAY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_SECONDS): vol.Coerce(float),
    }
)
CHANGE_ENTITY_ID_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_NEW_ENTITY_ID): cv.entity_id,
    }
)
DISABLE_ENTITY_SCHEMA = vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.entity_id})
PARK_SELECT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_PARKED): cv.boolean,
    }
)
SET_DEVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_DEVICE): cv.string,
    }
)
SLOW_VIRTUAL_LIGHTS_SCHEMA = vol.Schema(
    {vol.Required(ATTR_SECONDS): vol.All(vol.Coerce(float), vol.Range(min=0))}
)
FIRE_EVENT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_EVENT_TYPE): str,
        vol.Optional("attributes", default={}): dict,
    }
)


class TestbedController:
    """Own simulated state, persistence, and live entity registrations."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the controller."""
        self.hass = hass
        self.store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.states: dict[str, dict[str, Any]] = deepcopy(DEFAULT_STATES)
        self.entities: dict[str, Any] = {}
        self._light_added: Any = None  # VirtualLight's own async_added_to_hass

    async def async_load(self) -> None:
        """Restore simulated device state from Home Assistant storage."""
        stored = await self.store.async_load()
        if not stored:
            return
        for key, value in stored.get("states", {}).items():
            if key in self.states and isinstance(value, dict):
                self.states[key].update(value)

    def register(self, entity: Any) -> None:
        """Make an added entity addressable by the test control services."""
        self.entities[entity.entity_id] = entity

    def unregister(self, entity_id: str) -> None:
        """Remove an unloaded entity registration."""
        self.entities.pop(entity_id, None)

    async def async_save(self) -> None:
        """Persist every simulated state before returning to the test."""
        await self.store.async_save({"states": self.states})

    async def async_set_state(
        self, entity_id: str, state: str | float | bool, attributes: dict
    ) -> None:
        """Set one entity's state through its platform-specific coercion."""
        entity = self.entities.get(entity_id)
        if entity is None:
            raise ValueError(f"Unknown testbed entity: {entity_id}")
        entity.set_test_state(state, attributes)
        await self.async_save()
        entity.async_write_ha_state()

    async def async_set_available(self, entity_id: str, available: bool) -> None:
        """Make one entity available or unavailable and persist the choice."""
        entity = self.entities.get(entity_id)
        if entity is None:
            raise ValueError(f"Unknown testbed entity: {entity_id}")
        entity.set_test_available(available)
        await self.async_save()
        entity.async_write_ha_state()

    async def async_set_behavior(
        self, entity_id: str, behavior: dict[str, Any]
    ) -> None:
        """Change how one simulated light reports back and persist it."""
        entity = self.entities.get(entity_id)
        if entity is None or not hasattr(entity, "set_test_behavior"):
            raise ValueError(f"Unknown testbed light: {entity_id}")
        entity.set_test_behavior(behavior)
        await self.async_save()
        entity.async_write_ha_state()

    async def async_set_startup_delay(self, entity_id: str, seconds: float) -> None:
        """Hold one entity back for this long at the next startup, then add it."""
        entity = self.entities.get(entity_id)
        if entity is None:
            raise ValueError(f"Unknown testbed entity: {entity_id}")
        entity.record["startup_delay"] = seconds
        await self.async_save()

    def take_startup_delay(self, testbed_key: str) -> float:
        """Consume a pending startup delay for a record (one-shot)."""
        delay = float(self.states[testbed_key].pop("startup_delay", 0) or 0)
        if delay:
            self.hass.async_create_task(self.async_save())
        return delay

    def park_select(self, entity_id: str, parked: bool) -> None:
        """Hold a simulated select's calls, or let the held ones finish."""
        entity = self.entities.get(entity_id)
        if entity is None or not hasattr(entity, "set_test_parked"):
            raise ValueError(f"Unknown testbed select: {entity_id}")
        entity.set_test_parked(parked)
        entity.async_write_ha_state()

    def slow_virtual_lights(self, seconds: float) -> None:
        """Make MoLight's virtual lights take this long to load; 0 ends it."""
        light_class = (
            async_get_loaded_integration(self.hass, "molight")
            .get_platform("light")
            .VirtualLight
        )
        added = self._light_added = self._light_added or light_class.async_added_to_hass

        async def _slow(light: Any) -> None:
            await asyncio.sleep(seconds)
            await added(light)

        light_class.async_added_to_hass = _slow if seconds else added

    def fire_event(
        self, entity_id: str, event_type: str, attributes: dict[str, Any]
    ) -> None:
        """Fire a fresh event from a simulated event entity."""
        entity = self.entities.get(entity_id)
        if entity is None or not hasattr(entity, "fire_test_event"):
            raise ValueError(f"Unknown testbed event entity: {entity_id}")
        entity.fire_test_event(event_type, attributes)


async def async_setup(hass: HomeAssistant, _config: dict[str, Any]) -> bool:
    """Import the singleton config entry declared by configuration.yaml."""
    if not hass.config_entries.async_entries(DOMAIN):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": config_entries.SOURCE_IMPORT},
                data={},
            ),
            "import_molight_testbed",
        )
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Set up the testbed and its entity platforms."""
    controller = TestbedController(hass)
    await controller.async_load()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {DATA_CONTROLLER: controller}

    async def _set_state(call: ServiceCall) -> None:
        await controller.async_set_state(
            call.data[ATTR_ENTITY_ID],
            call.data["state"],
            call.data["attributes"],
        )

    async def _set_available(call: ServiceCall) -> None:
        await controller.async_set_available(
            call.data[ATTR_ENTITY_ID], call.data[ATTR_AVAILABLE]
        )

    async def _set_behavior(call: ServiceCall) -> None:
        await controller.async_set_behavior(
            call.data[ATTR_ENTITY_ID], call.data[ATTR_BEHAVIOR]
        )

    async def _set_startup_delay(call: ServiceCall) -> None:
        await controller.async_set_startup_delay(
            call.data[ATTR_ENTITY_ID], call.data[ATTR_SECONDS]
        )

    @callback
    def _change_entity_id(call: ServiceCall) -> None:
        # Any registered entity, as the entity settings dialog would.
        er.async_get(hass).async_update_entity(
            call.data[ATTR_ENTITY_ID], new_entity_id=call.data[ATTR_NEW_ENTITY_ID]
        )

    @callback
    def _disable_entity(call: ServiceCall) -> None:
        # Any registered entity, as the entity settings dialog would.
        er.async_get(hass).async_update_entity(
            call.data[ATTR_ENTITY_ID], disabled_by=er.RegistryEntryDisabler.USER
        )

    @callback
    def _fire_event(call: ServiceCall) -> None:
        controller.fire_event(
            call.data[ATTR_ENTITY_ID],
            call.data[ATTR_EVENT_TYPE],
            call.data["attributes"],
        )

    @callback
    def _park_select(call: ServiceCall) -> None:
        controller.park_select(call.data[ATTR_ENTITY_ID], call.data[ATTR_PARKED])

    @callback
    def _slow_virtual_lights(call: ServiceCall) -> None:
        controller.slow_virtual_lights(call.data[ATTR_SECONDS])

    @callback
    def _set_device(call: ServiceCall) -> None:
        # One device for the entities, like a WLED light and its preset select;
        # without a device name they are taken off theirs again.
        devices = dr.async_get(hass)
        registry = er.async_get(hass)
        device_id = None
        if name := call.data.get(ATTR_DEVICE):
            device_id = devices.async_get_or_create(
                config_entry_id=entry.entry_id, identifiers={(DOMAIN, name)}, name=name
            ).id
        for entity_id in call.data[ATTR_ENTITY_ID]:
            registry.async_update_entity(entity_id, device_id=device_id)
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
            if not er.async_entries_for_device(
                registry, device.id, include_disabled_entities=True
            ):
                devices.async_remove_device(device.id)

    hass.services.async_register(
        DOMAIN, SERVICE_SET_STATE, _set_state, schema=SET_STATE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_AVAILABLE,
        _set_available,
        schema=SET_AVAILABLE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_BEHAVIOR, _set_behavior, schema=SET_BEHAVIOR_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_STARTUP_DELAY,
        _set_startup_delay,
        schema=SET_STARTUP_DELAY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CHANGE_ENTITY_ID,
        _change_entity_id,
        schema=CHANGE_ENTITY_ID_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_DISABLE_ENTITY, _disable_entity, schema=DISABLE_ENTITY_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_FIRE_EVENT, _fire_event, schema=FIRE_EVENT_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_PARK_SELECT, _park_select, schema=PARK_SELECT_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_DEVICE, _set_device, schema=SET_DEVICE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SLOW_VIRTUAL_LIGHTS,
        _slow_virtual_lights,
        schema=SLOW_VIRTUAL_LIGHTS_SCHEMA,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _assign_area_and_label(hass)
    return True


# Discovery filters by area and label; give two lights one each to filter on.
AREA_NAME = "E2E Kitchen"
AREA_LIGHT = "light.e2e_multi_dimmer"
LABEL_NAME = "E2E Porch"
LABEL_LIGHT = "light.e2e_multi_rgb"


@callback
def _assign_area_and_label(hass: HomeAssistant) -> None:
    """Put one testbed light in an area and one under a label (idempotent)."""
    areas = ar.async_get(hass)
    area = areas.async_get_area_by_name(AREA_NAME) or areas.async_create(AREA_NAME)
    labels = lr.async_get(hass)
    label = labels.async_get_label_by_name(LABEL_NAME) or labels.async_create(
        LABEL_NAME
    )
    registry = er.async_get(hass)
    if registry.async_get(AREA_LIGHT):
        registry.async_update_entity(AREA_LIGHT, area_id=area.id)
    if registry.async_get(LABEL_LIGHT):
        registry.async_update_entity(LABEL_LIGHT, labels={label.label_id})


async def async_unload_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Unload all testbed platforms and services."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.services.async_remove(DOMAIN, SERVICE_SET_STATE)
    hass.services.async_remove(DOMAIN, SERVICE_SET_AVAILABLE)
    hass.services.async_remove(DOMAIN, SERVICE_SET_BEHAVIOR)
    hass.services.async_remove(DOMAIN, SERVICE_SET_STARTUP_DELAY)
    hass.services.async_remove(DOMAIN, SERVICE_FIRE_EVENT)
    hass.services.async_remove(DOMAIN, SERVICE_PARK_SELECT)
    hass.services.async_remove(DOMAIN, SERVICE_SET_DEVICE)
    hass.services.async_remove(DOMAIN, SERVICE_SLOW_VIRTUAL_LIGHTS)
    hass.data[DOMAIN].pop(entry.entry_id)
    return True


def controller_for_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> TestbedController:
    """Return the controller owned by a platform's config entry."""
    return hass.data[DOMAIN][entry.entry_id][DATA_CONTROLLER]
