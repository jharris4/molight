"""The diagnostics download of a MoLight entry."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from homeassistant.components.diagnostics import REDACTED
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_LIGHTS,
    CONF_NAME,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_OFF_TRIGGERS,
    CONF_TURN_ON_TRIGGERS,
    DATA_AUTO_OFF_ENABLED,
    DOMAIN,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
)
from custom_components.molight.diagnostics import _trigger_entity_ids
from tests.conftest import (
    make_light_entry,
    make_scheduled_light_entry,
    settle,
    setup_entries,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

REAL = "light.real_1"
PIR = "binary_sensor.hall_pir"
MOTION = "binary_sensor.hall_motion"
GUEST = "input_boolean.guest_mode"


def _occupancy() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Hall Motion",
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Hall Motion",
            CONF_OCCUPANCY_SOURCE: PIR,
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )


@pytest.mark.asyncio
# The download goes over HTTP, whose access log reads the real time zone.
@pytest.mark.real_clock
async def test_light_diagnostics_hold_its_settings_entities_and_references(
    hass: HomeAssistant, hass_client
) -> None:
    """The entry, its own entities, and what it references, owner included."""
    hass.states.async_set(REAL, "off")
    hass.states.async_set(PIR, "off")
    occupancy = _occupancy()
    light = make_light_entry(
        name="Hall", lights=[REAL], occupancy=MOTION, keep_on_entities=[GUEST]
    )
    await setup_entries(hass, occupancy, light)
    await settle(hass)

    diag = await get_diagnostics_for_config_entry(hass, hass_client, light)

    assert diag["entry"]["entity_type"] == ENTITY_TYPE_LIGHT
    assert diag["entry"]["state"] == "loaded"
    assert diag["entry"]["data"][CONF_LIGHTS] == [REAL]
    entities = {e["entity_id"]: e for e in diag["entities"]}
    assert set(entities) == {"light.hall", "switch.hall_auto_off", "event.hall_events"}
    assert entities["light.hall"]["state"] == "off"
    assert entities["light.hall"]["attributes"]["molight_state"] == "idle"
    assert set(diag["references"]) == {REAL, MOTION, GUEST}
    assert diag["references"][REAL]["state"] == "off"
    assert diag["references"][REAL]["molight_entry"] is None
    assert diag["references"][MOTION]["molight_entry"] == {
        "entry_id": occupancy.entry_id,
        "title": "Hall Motion",
        "entity_type": ENTITY_TYPE_OCCUPANCY,
    }
    # A referenced entity that does not exist is listed with no state.
    assert diag["references"][GUEST] == {"state": None, "molight_entry": None}
    assert diag["referenced_by"] == []
    assert diag["runtime"][DATA_AUTO_OFF_ENABLED] is True


@pytest.mark.asyncio
# The download goes over HTTP, whose access log reads the real time zone.
@pytest.mark.real_clock
async def test_sensor_diagnostics_name_the_entries_that_use_it(
    hass: HomeAssistant, hass_client
) -> None:
    """A sensor's download says which lights reference it."""
    hass.states.async_set(REAL, "off")
    hass.states.async_set(PIR, "on")
    occupancy = _occupancy()
    light = make_light_entry(name="Hall", lights=[REAL], occupancy=MOTION)
    await setup_entries(hass, occupancy, light)
    await settle(hass)

    diag = await get_diagnostics_for_config_entry(hass, hass_client, occupancy)

    entities = {e["entity_id"]: e for e in diag["entities"]}
    assert set(entities) == {MOTION, "event.hall_motion_events"}
    assert entities[MOTION]["state"] == "on"
    assert set(diag["references"]) == {PIR}
    assert diag["references"][PIR]["molight_entry"] is None
    assert diag["referenced_by"] == [
        {
            "entry_id": light.entry_id,
            "title": light.title,
            "entity_type": ENTITY_TYPE_LIGHT,
        }
    ]


@pytest.mark.asyncio
# The download goes over HTTP, whose access log reads the real time zone.
@pytest.mark.real_clock
async def test_light_diagnostics_hold_its_triggers_and_their_entities(
    hass: HomeAssistant, hass_client
) -> None:
    """The stored triggers of both settings sets, and the state of what they name."""
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set(REAL, "off")
    hass.states.async_set("lock.back_door", "locked")
    hass.states.async_set("binary_sensor.settings_schedule", "off")
    turn_on = [{"platform": "state", "entity_id": ["lock.back_door"], "to": "unlocked"}]
    turn_off = [{"platform": "state", "entity_id": ["input_boolean.in_bed"]}]
    light = make_scheduled_light_entry(
        lights=[REAL],
        outside={CONF_TURN_OFF_TIMEOUT: 60, CONF_TURN_ON_TRIGGERS: turn_on},
        inside={CONF_TURN_OFF_TIMEOUT: 60, CONF_TURN_OFF_TRIGGERS: turn_off},
    )
    await setup_entries(hass, light)
    await settle(hass)

    diag = await get_diagnostics_for_config_entry(hass, hass_client, light)

    data = diag["entry"]["data"]
    assert data["outside_schedule_settings"][CONF_TURN_ON_TRIGGERS] == turn_on
    assert data["inside_schedule_settings"][CONF_TURN_OFF_TRIGGERS] == turn_off
    assert set(diag["references"]) == {
        REAL,
        "binary_sensor.settings_schedule",
        "lock.back_door",
        "input_boolean.in_bed",
    }
    assert diag["references"]["lock.back_door"]["state"] == "locked"
    assert diag["references"]["input_boolean.in_bed"] == {
        "state": None,
        "molight_entry": None,
    }


@pytest.mark.asyncio
# The download goes over HTTP, whose access log reads the real time zone.
@pytest.mark.real_clock
async def test_light_diagnostics_redact_a_webhook_id_and_a_location(
    hass: HomeAssistant, hass_client
) -> None:
    """A trigger's webhook ID, and what places or identifies who it names."""
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "webhook", {})
    hass.states.async_set(REAL, "off")
    hass.states.async_set("binary_sensor.settings_schedule", "off")
    hass.states.async_set(
        "person.anna",
        "home",
        {
            "latitude": 1.0,
            "longitude": 2.0,
            "gps_accuracy": 5,
            "user_id": "abc",
            "friendly_name": "Anna",
        },
    )
    hass.states.async_set(
        "device_tracker.phone",
        "home",
        {"ip": "192.0.2.1", "mac": "00:00:5E:00:53:01", "source_type": "router"},
    )
    light = make_scheduled_light_entry(
        lights=[REAL],
        outside={
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_TURN_ON_TRIGGERS: [
                {
                    "platform": "state",
                    "entity_id": ["person.anna", "device_tracker.phone"],
                    "to": "home",
                },
                {
                    "platform": "webhook",
                    "webhook_id": "secret",
                    "allowed_methods": ["POST"],
                    "local_only": True,
                },
            ],
        },
    )
    await setup_entries(hass, light)
    await settle(hass)

    diag = await get_diagnostics_for_config_entry(hass, hass_client, light)

    webhook = diag["entry"]["data"]["outside_schedule_settings"][CONF_TURN_ON_TRIGGERS][
        1
    ]
    assert webhook == {
        "platform": "webhook",
        "webhook_id": REDACTED,
        "allowed_methods": ["POST"],
        "local_only": True,
    }
    person = diag["references"]["person.anna"]
    assert person["state"] == "home"
    assert person["attributes"] == {
        "latitude": REDACTED,
        "longitude": REDACTED,
        "gps_accuracy": REDACTED,
        "user_id": REDACTED,
        "friendly_name": "Anna",
    }
    tracker = diag["references"]["device_tracker.phone"]
    assert tracker["state"] == "home"
    assert tracker["attributes"] == {
        "ip": REDACTED,
        "mac": REDACTED,
        "source_type": "router",
    }


def test_trigger_entities_are_read_wherever_a_trigger_keeps_them() -> None:
    """A list, one entity, a target or event data; never a device's registry ID."""
    cfg = {
        CONF_TURN_ON_TRIGGERS: [
            {"platform": "state", "entity_id": ["lock.a", "lock.b"]},
            {"platform": "numeric_state", "entity_id": "sensor.lux", "below": 5},
            {"platform": "light.turned_on", "target": {"entity_id": ["light.c"]}},
        ],
        CONF_TURN_OFF_TRIGGERS: [
            {"platform": "event", "event_data": {"entity_id": "event.d"}},
            {
                "platform": "device",
                "device_id": "abc",
                "entity_id": "0123456789abcdef0123456789abcdef",
            },
            {"platform": "sun", "event": "sunset"},
        ],
    }
    assert sorted(_trigger_entity_ids(cfg)) == [
        "event.d",
        "light.c",
        "lock.a",
        "lock.b",
        "sensor.lux",
    ]
