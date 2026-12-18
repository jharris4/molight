"""What the recorder stores of MoLight's entities.

The setup attributes repeat the entry settings, and SCHEDULE_COPIES what the
schedule itself reports, so they are left out of the recorder. Everything else
an entity reports is stored.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import pytest
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_MAINTAIN_SENSORS,
    CONF_NAME,
    CONF_TRIGGER_SENSORS,
    DOMAIN,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
)
from tests.conftest import make_scheduled_light_entry, settle, setup_entries

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

LIGHT_SETUP = {
    "occupancy_sensor",
    "occupancy_turn_on",
    "maintain_occupancy_sensor",
    "illuminance_sensor",
    "illuminance_mode",
    "schedule_sensor",
    "schedule_mode",
    "door_sensor",
    "door_mode",
    "keep_on_entities",
    "turn_on_trigger_count",
    "standby_brightness",
    "settings_preset",
}
SCHEDULE_COPIES = {"schedule_state", "schedule_next_change"}
SETUP_ATTRIBUTES = {
    "binary_sensor.test_occupancy": {"source_entity"},
    "binary_sensor.room": {"trigger_sensors", "maintain_sensors"},
    "binary_sensor.test_illuminance": {"source_entity"},
    "light.test_light": LIGHT_SETUP | SCHEDULE_COPIES,
    "light.scheduled_light": LIGHT_SETUP | SCHEDULE_COPIES,
}


@pytest.fixture
async def mock_recorder_before_hass(async_test_recorder) -> None:
    """Prepare the recorder's database before Home Assistant is created."""


async def test_setup_attributes_are_not_recorded(
    recorder_mock,
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    illuminance_entry: MockConfigEntry,
    light_entry: MockConfigEntry,
) -> None:
    """Each entity reports its setup attributes, and its history has none."""
    start = dt_util.utcnow()
    hass.states.async_set("light.living_room", "off")
    hass.states.async_set("light.real_1", "off")
    hass.states.async_set("sensor.lux_1", "500")
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Room",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_MAINTAIN_SENSORS: [],
        },
    )
    await setup_entries(
        hass,
        occupancy_entry,
        combined,
        illuminance_entry,
        light_entry,
        make_scheduled_light_entry(),
    )
    await settle(hass)
    for entity_id, names in SETUP_ATTRIBUTES.items():
        assert names <= set(hass.states.get(entity_id).attributes)

    await async_wait_recording_done(hass)
    recorded = await hass.async_add_executor_job(
        get_significant_states, hass, start, None, list(SETUP_ATTRIBUTES)
    )
    assert set(recorded) == set(SETUP_ATTRIBUTES)
    for entity_id, names in SETUP_ATTRIBUTES.items():
        for state in recorded[entity_id]:
            assert not names & set(state.attributes)
            assert "friendly_name" in state.attributes
    occupancy = recorded["binary_sensor.test_occupancy"][-1]
    assert "latest_occupied_time" in occupancy.attributes
    assert "molight_state" in recorded["light.test_light"][-1].attributes


@pytest.mark.parametrize(
    ("service", "attribute"),
    [("turn_on", "turned_on_by"), ("turn_off", "turned_off_by")],
)
async def test_turned_on_by_and_turned_off_by_are_recorded(
    recorder_mock,
    hass: HomeAssistant,
    light_entry: MockConfigEntry,
    service: str,
    attribute: str,
) -> None:
    """History can show what turned a light on, and what turned it off."""
    start = dt_util.utcnow()
    hass.states.async_set("light.living_room", "off")
    await setup_entries(hass, light_entry)
    for call in dict.fromkeys(("turn_on", service)):
        await hass.services.async_call(
            "light", call, {"entity_id": "light.test_light"}, blocking=True
        )
    await settle(hass)

    await async_wait_recording_done(hass)
    recorded = await hass.async_add_executor_job(
        partial(get_significant_states, significant_changes_only=False),
        hass,
        start,
        None,
        ["light.test_light"],
    )
    assert recorded["light.test_light"][-1].attributes[attribute] == "virtual"
