"""The setup attributes: every MoLight entity names what it is built from.

They come from the entry settings at every load, so a dashboard can go from
a light to its sensors and on to the real devices. tests/test_recorder.py
checks that none of them is recorded.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.molight.const import (
    CONF_DOOR_MODE,
    CONF_DOOR_SENSOR,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_KEEP_ON_ENTITIES,
    CONF_MAINTAIN_SENSORS,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OCCUPANCY_TURN_ON,
    CONF_SCHEDULE_MODE,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_ON_TRIGGERS,
    DEFAULT_DOOR_MODE,
    DEFAULT_ILLUMINANCE_MODE,
    DOMAIN,
    DOOR_MODE_OPEN_CLOSE,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_OCCUPANCY,
    ILLUMINANCE_MODE_GATE_ONLY,
    OCCUPANCY_TURN_ON_MOLIGHT,
    OCCUPANCY_TURN_ON_OWN_SYSTEM,
    OCCUPANCY_TURN_ON_OWN_SYSTEM_THEN_MOLIGHT,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
)
from tests.conftest import (
    make_light_entry,
    make_scheduled_light_entry,
    settle,
    setup_entries,
)
from tests.real_entities import RealBinary, RealLight, add_real, change_entity_id

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

OCC = "binary_sensor.occ"
MAINTAIN = "binary_sensor.maintain"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
SETTINGS_SCHEDULE = "binary_sensor.settings_schedule"
DOOR = "binary_sensor.door"
KEEP_ON = "input_boolean.keep_on"
LOCK = "lock.back_door"
REAL = "light.real_1"
VIRTUAL = "light.matrix_light"
SCHEDULED = "light.scheduled_light"

TRIGGER = {"platform": "state", "entity_id": [LOCK], "to": "unlocked"}

NOTHING_SET_UP = {
    "occupancy_sensor": None,
    "occupancy_turn_on": None,
    "maintain_occupancy_sensor": None,
    "illuminance_sensor": None,
    "illuminance_mode": None,
    "schedule_sensor": None,
    "schedule_mode": None,
    "door_sensor": None,
    "door_mode": None,
    "keep_on_entities": [],
    "turn_on_trigger_count": 0,
    "standby_brightness": None,
    "settings_preset": None,
}


def _setup(hass: HomeAssistant, entity_id: str = VIRTUAL) -> dict[str, Any]:
    """The light's setup attributes, each of which must be present."""
    attributes = hass.states.get(entity_id).attributes
    return {name: attributes[name] for name in NOTHING_SET_UP}


def _occupancy(name: str, source: str) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: name,
            CONF_OCCUPANCY_SOURCE: source,
            CONF_OCCUPANCY_TIMEOUT: 30,
            CONF_FALSE_DETECTION_GRACE: 0,
        },
    )


def _combined(name: str, trigger: list[str], maintain: list[str]) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: name,
            CONF_TRIGGER_SENSORS: trigger,
            CONF_MAINTAIN_SENSORS: maintain,
        },
    )


def _illuminance(source: str = "sensor.lux") -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
            CONF_NAME: "Room Bright",
            CONF_ILLUMINANCE_SOURCE: source,
            CONF_ILLUMINANCE_THRESHOLD: 10.0,
        },
    )


async def _edit_options(
    hass: HomeAssistant, entry: MockConfigEntry, **changes: Any
) -> None:
    """Save the entry's settings with changes, as the options flow does."""
    options = {k: v for k, v in entry.data.items() if k != CONF_ENTITY_TYPE}
    hass.config_entries.async_update_entry(entry, options={**options, **changes})
    await hass.async_block_till_done()
    await settle(hass)


# ---------------------------------------------------------------------------
# Sensors
# ---------------------------------------------------------------------------


async def test_occupancy_sensor_names_its_source(hass: HomeAssistant) -> None:
    entry = _occupancy("Room Occupancy", "binary_sensor.motion")
    await setup_entries(hass, entry)
    state = hass.states.get("binary_sensor.room_occupancy")
    assert state.attributes["source_entity"] == "binary_sensor.motion"

    await _edit_options(hass, entry, **{CONF_OCCUPANCY_SOURCE: "binary_sensor.radar"})
    state = hass.states.get("binary_sensor.room_occupancy")
    assert state.attributes["source_entity"] == "binary_sensor.radar"


async def test_combined_sensor_lists_its_own_sensors_as_configured(
    hass: HomeAssistant,
) -> None:
    """A combined sensor inside another is listed, not replaced by its sensors."""
    await setup_entries(
        hass,
        _occupancy("Desk", "binary_sensor.desk_motion"),
        _occupancy("Sofa", "binary_sensor.sofa_motion"),
        _combined("Inner", ["binary_sensor.desk"], []),
        _combined("Outer", ["binary_sensor.inner"], ["binary_sensor.sofa"]),
    )
    inner = hass.states.get("binary_sensor.inner").attributes
    assert inner["trigger_sensors"] == ["binary_sensor.desk"]
    assert inner["maintain_sensors"] == []
    outer = hass.states.get("binary_sensor.outer").attributes
    assert outer["trigger_sensors"] == ["binary_sensor.inner"]
    assert outer["maintain_sensors"] == ["binary_sensor.sofa"]


async def test_illuminance_sensor_names_its_source_once_it_has_a_reading(
    hass: HomeAssistant,
) -> None:
    """Home Assistant leaves an unavailable entity's attributes out."""
    await setup_entries(hass, _illuminance())
    state = hass.states.get("binary_sensor.room_bright")
    assert state.state == "unavailable"
    assert "source_entity" not in state.attributes

    hass.states.async_set("sensor.lux", "500")
    await settle(hass)
    state = hass.states.get("binary_sensor.room_bright")
    assert state.state == "on"
    assert state.attributes["source_entity"] == "sensor.lux"


async def test_sensor_sources_follow_a_changed_entity_id(hass: HomeAssistant) -> None:
    motion = RealBinary("motion")
    await add_real(hass, motion, RealLight("real_1"))
    await setup_entries(
        hass,
        _occupancy("Room Occupancy", "binary_sensor.motion"),
        make_light_entry(occupancy="binary_sensor.room_occupancy"),
    )

    await change_entity_id(hass, "binary_sensor.motion", "binary_sensor.hall_motion")
    occupancy = hass.states.get("binary_sensor.room_occupancy")
    assert occupancy.attributes["source_entity"] == "binary_sensor.hall_motion"

    await change_entity_id(
        hass, "binary_sensor.room_occupancy", "binary_sensor.hall_occupancy"
    )
    assert _setup(hass)["occupancy_sensor"] == "binary_sensor.hall_occupancy"


# ---------------------------------------------------------------------------
# Lights
# ---------------------------------------------------------------------------


async def test_light_with_nothing_set_up(hass: HomeAssistant) -> None:
    """Every attribute is present: null, an empty list or 0."""
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry())
    assert _setup(hass) == NOTHING_SET_UP


async def test_light_names_everything_it_is_set_up_with(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    for entity_id in (REAL, OCC, MAINTAIN, ILLUM, SCHED, DOOR, KEEP_ON):
        hass.states.async_set(entity_id, "off")
    await setup_entries(
        hass,
        make_light_entry(
            occupancy=OCC,
            occupancy_turn_on=OCCUPANCY_TURN_ON_OWN_SYSTEM,
            maintain=MAINTAIN,
            illuminance=ILLUM,
            illuminance_mode=ILLUMINANCE_MODE_GATE_ONLY,
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_KEEP,
            door=DOOR,
            door_mode=DOOR_MODE_OPEN_CLOSE,
            keep_on_entities=[KEEP_ON],
            turn_on_triggers=[TRIGGER, {**TRIGGER, "to": "jammed"}],
        ),
    )
    await settle(hass)
    assert _setup(hass) == {
        "occupancy_sensor": OCC,
        "occupancy_turn_on": OCCUPANCY_TURN_ON_OWN_SYSTEM,
        "maintain_occupancy_sensor": MAINTAIN,
        "illuminance_sensor": ILLUM,
        "illuminance_mode": ILLUMINANCE_MODE_GATE_ONLY,
        "schedule_sensor": SCHED,
        "schedule_mode": SCHEDULE_MODE_GATE_KEEP,
        "door_sensor": DOOR,
        "door_mode": DOOR_MODE_OPEN_CLOSE,
        "keep_on_entities": [KEEP_ON],
        "turn_on_trigger_count": 2,
        "standby_brightness": None,
        "settings_preset": None,
    }


async def test_mode_is_null_without_its_sensor(hass: HomeAssistant) -> None:
    """A mode saved before its sensor was cleared says nothing."""
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            occupancy_turn_on=OCCUPANCY_TURN_ON_OWN_SYSTEM,
            illuminance_mode=ILLUMINANCE_MODE_GATE_ONLY,
            schedule_mode=SCHEDULE_MODE_GATE_KEEP,
            door_mode=DOOR_MODE_OPEN_CLOSE,
        ),
    )
    assert _setup(hass) == NOTHING_SET_UP


async def test_sensor_with_no_mode_saved_shows_the_default_mode(
    hass: HomeAssistant,
) -> None:
    for entity_id in (REAL, OCC, ILLUM, SCHED, DOOR):
        hass.states.async_set(entity_id, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, illuminance=ILLUM, schedule=SCHED, door=DOOR),
    )
    assert _setup(hass) == NOTHING_SET_UP | {
        "occupancy_sensor": OCC,
        "occupancy_turn_on": OCCUPANCY_TURN_ON_MOLIGHT,
        "illuminance_sensor": ILLUM,
        "illuminance_mode": DEFAULT_ILLUMINANCE_MODE,
        "schedule_sensor": SCHED,
        "schedule_mode": SCHEDULE_MODE_FOLLOW,
        "door_sensor": DOOR,
        "door_mode": DEFAULT_DOOR_MODE,
    }


@pytest.mark.parametrize(
    "turn_on",
    [
        OCCUPANCY_TURN_ON_MOLIGHT,
        OCCUPANCY_TURN_ON_OWN_SYSTEM,
        OCCUPANCY_TURN_ON_OWN_SYSTEM_THEN_MOLIGHT,
    ],
)
async def test_occupancy_turn_on_shows_the_saved_choice(
    hass: HomeAssistant, turn_on: str
) -> None:
    for entity_id in (REAL, OCC):
        hass.states.async_set(entity_id, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, occupancy_turn_on=turn_on)
    )
    assert _setup(hass) == NOTHING_SET_UP | {
        "occupancy_sensor": OCC,
        "occupancy_turn_on": turn_on,
    }


@pytest.mark.parametrize(
    ("enabled", "counted"),
    [
        (None, 1),
        (True, 1),
        (False, 0),
        ("false", 0),
        ("{{ true }}", 1),
        ("{{ false }}", 1),
    ],
    ids=str,
)
async def test_trigger_count_leaves_out_a_literal_enabled_false(
    hass: HomeAssistant, enabled: bool | str | None, counted: int
) -> None:
    """A template is counted whatever it renders, once, as the trigger is attached."""
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set(REAL, "off")
    other = {} if enabled is None else {"enabled": enabled}
    await setup_entries(
        hass, make_light_entry(turn_on_triggers=[TRIGGER, {**TRIGGER, **other}])
    )
    await settle(hass)
    assert _setup(hass)["turn_on_trigger_count"] == 1 + counted


async def test_scheduled_light_shows_the_active_settings_set(
    hass: HomeAssistant,
) -> None:
    """The attributes change with the settings set at a schedule boundary."""
    assert await async_setup_component(hass, "homeassistant", {})
    for entity_id in (REAL, OCC, MAINTAIN, DOOR, KEEP_ON, SETTINGS_SCHEDULE):
        hass.states.async_set(entity_id, "off")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            outside={
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_OCCUPANCY_SENSOR: OCC,
                CONF_KEEP_ON_ENTITIES: [KEEP_ON],
                # A regular Virtual Light's key, which this light never reads.
                CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_KEEP,
            },
            inside={
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_OCCUPANCY_SENSOR: MAINTAIN,
                CONF_OCCUPANCY_TURN_ON: OCCUPANCY_TURN_ON_OWN_SYSTEM,
                CONF_DOOR_SENSOR: DOOR,
                CONF_DOOR_MODE: DOOR_MODE_OPEN_CLOSE,
                CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_GATE_ONLY,
                CONF_TURN_ON_TRIGGERS: [TRIGGER],
                CONF_STANDBY_BRIGHTNESS: 30,
            },
        ),
    )
    outside = NOTHING_SET_UP | {
        "occupancy_sensor": OCC,
        "occupancy_turn_on": OCCUPANCY_TURN_ON_MOLIGHT,
        "schedule_sensor": SETTINGS_SCHEDULE,
        "keep_on_entities": [KEEP_ON],
    }
    assert _setup(hass, SCHEDULED) == outside
    attributes = hass.states.get(SCHEDULED).attributes
    assert attributes["active_settings_schedule"] == attributes["schedule_sensor"]

    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await settle(hass)
    assert _setup(hass, SCHEDULED) == NOTHING_SET_UP | {
        "occupancy_sensor": MAINTAIN,
        "occupancy_turn_on": OCCUPANCY_TURN_ON_OWN_SYSTEM,
        "schedule_sensor": SETTINGS_SCHEDULE,
        "door_sensor": DOOR,
        "door_mode": DOOR_MODE_OPEN_CLOSE,
        "turn_on_trigger_count": 1,
        "standby_brightness": 30,
    }

    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await settle(hass)
    assert _setup(hass, SCHEDULED) == outside


async def test_options_edit_changes_the_lights_setup_attributes(
    hass: HomeAssistant,
) -> None:
    for entity_id in (REAL, OCC, MAINTAIN, DOOR):
        hass.states.async_set(entity_id, "off")
    entry = make_light_entry(occupancy=OCC)
    await setup_entries(hass, entry)
    assert _setup(hass) == NOTHING_SET_UP | {
        "occupancy_sensor": OCC,
        "occupancy_turn_on": OCCUPANCY_TURN_ON_MOLIGHT,
    }

    await _edit_options(
        hass, entry, **{CONF_OCCUPANCY_SENSOR: MAINTAIN, CONF_DOOR_SENSOR: DOOR}
    )
    assert _setup(hass) == NOTHING_SET_UP | {
        "occupancy_sensor": MAINTAIN,
        "occupancy_turn_on": OCCUPANCY_TURN_ON_MOLIGHT,
        "door_sensor": DOOR,
        "door_mode": DEFAULT_DOOR_MODE,
    }
