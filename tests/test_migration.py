"""Config entry migration: version 2 renamed settings keys, 2.2 lists the selects,
2.3 names the mirror schedule's definition."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import CoreState, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
)

from custom_components.molight.const import (
    CONF_BRIGHTNESS_STEP,
    CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_DURATION,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_ON_BUTTONS_SINGLE,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_INVERT,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_OPERATOR,
    CONF_SCHEDULE_SENSOR,
    CONF_SCHEDULE_SOURCE,
    CONF_TARGET_LIGHTS,
    CONF_TIME_WINDOWS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    CONF_WARN_DURATION,
    CONFIG_ENTRY_MINOR_VERSION,
    CONFIG_ENTRY_VERSION,
    DOMAIN,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_REMOTE,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    ILLUMINANCE_MODE_CONTROL,
    ILLUMINANCE_MODE_GATE_ONLY,
    SCHEDULE_DEFINITION_MIRROR,
    SCHEDULE_DEFINITION_TIME,
    SCHEDULE_MODE_GATE_TURN_OFF,
    SCHEDULE_OPERATOR_ALL,
)
from custom_components.molight.helpers import sensor_input_ids
from tests.conftest import finish_startup, setup_entries

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant

BASE = {
    ENTITY_TYPE_LIGHT: {CONF_NAME: "Hall", CONF_LIGHTS: ["light.hall_real"]},
    ENTITY_TYPE_SCHEDULED_LIGHT: {CONF_NAME: "Hall", CONF_LIGHTS: ["light.hall_real"]},
    ENTITY_TYPE_OCCUPANCY: {
        CONF_NAME: "Hall Occupancy",
        "occupancy_sensor": "binary_sensor.motion_1",
        CONF_OCCUPANCY_TIMEOUT: 30,
        CONF_FALSE_DETECTION_GRACE: 0,
    },
    ENTITY_TYPE_ILLUMINANCE: {
        CONF_NAME: "Hall Lux",
        "illuminance_sensor": "sensor.lux_1",
        CONF_ILLUMINANCE_THRESHOLD: 10.0,
    },
    ENTITY_TYPE_REMOTE: {
        CONF_NAME: "Hall Remote",
        CONF_TARGET_LIGHTS: ["light.hall_real"],
        CONF_ON_BUTTONS_SINGLE: ["event.pico_on"],
    },
    ENTITY_TYPE_SCHEDULE: {CONF_NAME: "Guests"},
    ENTITY_TYPE_COMBINED_SCHEDULE: {CONF_NAME: "Evening"},
}

# entity type, version-1 key, version-2 key, a value
RENAMED = [
    (ENTITY_TYPE_LIGHT, "light_timeout", CONF_TURN_OFF_TIMEOUT, 45),
    (ENTITY_TYPE_LIGHT, "effect_timeout", CONF_EFFECT_DURATION, 10),
    (ENTITY_TYPE_LIGHT, "warn_timeout", CONF_WARN_DURATION, 15),
    (
        ENTITY_TYPE_LIGHT,
        "hold_entities",
        CONF_KEEP_ON_ENTITIES,
        ["input_boolean.guest"],
    ),
    (ENTITY_TYPE_LIGHT, "occupancy_entity", CONF_OCCUPANCY_SENSOR, "binary_sensor.occ"),
    (
        ENTITY_TYPE_LIGHT,
        "maintain_occupancy_entity",
        CONF_MAINTAIN_OCCUPANCY_SENSOR,
        "binary_sensor.maintain",
    ),
    (
        ENTITY_TYPE_LIGHT,
        "illuminance_entity",
        CONF_ILLUMINANCE_SENSOR,
        "binary_sensor.lux",
    ),
    (ENTITY_TYPE_LIGHT, "schedule_entity", CONF_SCHEDULE_SENSOR, "binary_sensor.night"),
    (ENTITY_TYPE_LIGHT, "door_entity", CONF_DOOR_SENSOR, "binary_sensor.door"),
    (
        ENTITY_TYPE_OCCUPANCY,
        "clear_on_unavailable_timeout",
        CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
        30,
    ),
    (ENTITY_TYPE_REMOTE, "dim_step", CONF_BRIGHTNESS_STEP, 20),
    (ENTITY_TYPE_LIGHT, "turn_on_select_option", CONF_TURN_ON_SELECTION_OPTION, "Dim"),
    (
        ENTITY_TYPE_LIGHT,
        "turn_on_select_source_entity",
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
        "input_select.mode",
    ),
    # A sensor entry's source, under the key a light's reference has in version 2.
    (
        ENTITY_TYPE_OCCUPANCY,
        "occupancy_sensor",
        CONF_OCCUPANCY_SOURCE,
        "binary_sensor.motion_2",
    ),
    (
        ENTITY_TYPE_ILLUMINANCE,
        "illuminance_sensor",
        CONF_ILLUMINANCE_SOURCE,
        "sensor.lux_2",
    ),
]


def _entry(
    entity_type: str,
    settings: dict[str, Any],
    *,
    version: int = 1,
    minor_version: int = 1,
) -> MockConfigEntry:
    """A saved entry: its settings in data and, as after an edit, in options too."""
    data = {CONF_ENTITY_TYPE: entity_type, **BASE[entity_type], **settings}
    options = {key: value for key, value in data.items() if key != CONF_ENTITY_TYPE}
    return MockConfigEntry(
        domain=DOMAIN,
        data=data,
        options=options,
        version=version,
        minor_version=minor_version,
    )


def _set_referenced(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    for value in settings.values():
        for entity_id in value if isinstance(value, list) else [value]:
            if isinstance(entity_id, str) and "." in entity_id:
                hass.states.async_set(entity_id, "off")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entity_type", "old", "new", "value"), RENAMED, ids=[r[1] for r in RENAMED]
)
async def test_version_1_key_is_renamed_in_data_and_options(
    hass: HomeAssistant, entity_type: str, old: str, new: str, value: Any
) -> None:
    entry = _entry(entity_type, {old: value})
    _set_referenced(hass, {old: value})
    await setup_entries(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == CONFIG_ENTRY_VERSION
    for saved in (entry.data, entry.options):
        assert saved[new] == value
        assert old not in saved


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings", [{}, {"light_timeout": None}], ids=["missing", "none"]
)
async def test_turn_off_timeout_is_copied_as_found(
    hass: HomeAssistant, settings: dict[str, Any]
) -> None:
    """Missing means the default and None means no timer; neither becomes a number."""
    entry = _entry(ENTITY_TYPE_LIGHT, settings)
    await setup_entries(hass, entry)

    for saved in (entry.data, entry.options):
        assert "light_timeout" not in saved
        if settings:
            assert saved[CONF_TURN_OFF_TIMEOUT] is None
        else:
            assert CONF_TURN_OFF_TIMEOUT not in saved


@pytest.mark.asyncio
async def test_illuminance_mode_gate_becomes_gate_only(hass: HomeAssistant) -> None:
    entry = _entry(
        ENTITY_TYPE_LIGHT,
        {"illuminance_entity": "binary_sensor.lux", CONF_ILLUMINANCE_MODE: "gate"},
    )
    hass.states.async_set("binary_sensor.lux", "off")
    await setup_entries(hass, entry)

    for saved in (entry.data, entry.options):
        assert saved[CONF_ILLUMINANCE_MODE] == ILLUMINANCE_MODE_GATE_ONLY


@pytest.mark.asyncio
async def test_schedule_mode_gate_becomes_gate_turn_off(hass: HomeAssistant) -> None:
    """Each mode's gate gets its own new value."""
    entry = _entry(
        ENTITY_TYPE_LIGHT,
        {
            "schedule_entity": "binary_sensor.night",
            CONF_SCHEDULE_MODE: "gate",
            "illuminance_entity": "binary_sensor.lux",
            CONF_ILLUMINANCE_MODE: "gate",
        },
    )
    for entity_id in ("binary_sensor.night", "binary_sensor.lux"):
        hass.states.async_set(entity_id, "off")
    await setup_entries(hass, entry)

    for saved in (entry.data, entry.options):
        assert saved[CONF_SCHEDULE_MODE] == SCHEDULE_MODE_GATE_TURN_OFF
        assert saved[CONF_ILLUMINANCE_MODE] == ILLUMINANCE_MODE_GATE_ONLY


@pytest.mark.asyncio
async def test_entry_without_options_keeps_them_empty(hass: HomeAssistant) -> None:
    """An entry never edited keeps its empty options, so data stays what is read."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            **BASE[ENTITY_TYPE_LIGHT],
            "light_timeout": 45,
        },
        version=1,
    )
    await setup_entries(hass, entry)

    assert entry.data[CONF_TURN_OFF_TIMEOUT] == 45
    assert entry.options == {}


@pytest.mark.asyncio
async def test_current_entry_is_untouched(hass: HomeAssistant) -> None:
    """A current entry is not walked, whatever its keys happen to be."""
    entry = _entry(
        ENTITY_TYPE_LIGHT,
        {"light_timeout": 45, "turn_on_selection_entity": "select.mode"},
        version=CONFIG_ENTRY_VERSION,
        minor_version=CONFIG_ENTRY_MINOR_VERSION,
    )
    before = dict(entry.data), dict(entry.options)
    await setup_entries(hass, entry)

    assert entry.version == CONFIG_ENTRY_VERSION
    assert entry.minor_version == CONFIG_ENTRY_MINOR_VERSION
    assert (dict(entry.data), dict(entry.options)) == before


@pytest.mark.asyncio
async def test_entry_of_a_later_minor_version_loads_untouched(
    hass: HomeAssistant,
) -> None:
    """A later release that only raised the minor version can be gone back from."""
    entry = _entry(
        ENTITY_TYPE_LIGHT,
        {CONF_TURN_OFF_TIMEOUT: 45},
        version=CONFIG_ENTRY_VERSION,
        minor_version=CONFIG_ENTRY_MINOR_VERSION + 1,
    )
    before = dict(entry.data), dict(entry.options)
    await setup_entries(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == CONFIG_ENTRY_MINOR_VERSION + 1
    assert (dict(entry.data), dict(entry.options)) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("version", "old"),
    [(1, "turn_on_select_entity"), (2, "turn_on_selection_entity")],
    ids=["version 1", "version 2.1"],
)
async def test_turn_on_selection_entity_becomes_a_list(
    hass: HomeAssistant, version: int, old: str
) -> None:
    """The one select entity is listed under the plural key, from either version."""
    entry = _entry(ENTITY_TYPE_LIGHT, {old: "select.mode"}, version=version)
    hass.states.async_set("select.mode", "Dim", {"options": ["Dim"]})
    await setup_entries(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert (entry.version, entry.minor_version) == (
        CONFIG_ENTRY_VERSION,
        CONFIG_ENTRY_MINOR_VERSION,
    )
    for saved in (entry.data, entry.options):
        assert saved[CONF_TURN_ON_SELECTION_ENTITIES] == ["select.mode"]
        assert "turn_on_select_entity" not in saved
        assert "turn_on_selection_entity" not in saved


@pytest.mark.asyncio
async def test_version_2_1_entry_without_a_selection_keeps_its_settings(
    hass: HomeAssistant,
) -> None:
    """Only the minor version moves; version 2 keys are not renamed again."""
    entry = _entry(ENTITY_TYPE_LIGHT, {"light_timeout": 45}, version=2)
    before = dict(entry.data), dict(entry.options)
    await setup_entries(hass, entry)

    assert entry.minor_version == CONFIG_ENTRY_MINOR_VERSION
    assert (dict(entry.data), dict(entry.options)) == before


@pytest.mark.asyncio
async def test_scheduled_light_selects_are_listed_in_both_settings_sets(
    hass: HomeAssistant,
) -> None:
    outside = {
        "turn_on_selection_entity": "select.day",
        CONF_TURN_ON_SELECTION_OPTION: "Dim",
    }
    inside = {
        "turn_on_selection_entity": "select.night",
        CONF_TURN_ON_SELECTION_OPTION: "Dim",
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.mode",
    }
    entry = _entry(
        ENTITY_TYPE_SCHEDULED_LIGHT,
        {
            CONF_SCHEDULE_SENSOR: "binary_sensor.night",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: outside,
            CONF_INSIDE_SCHEDULE_SETTINGS: inside,
        },
        version=2,
    )
    hass.states.async_set("binary_sensor.night", "off")
    await setup_entries(hass, entry)

    assert entry.minor_version == CONFIG_ENTRY_MINOR_VERSION
    for saved in (entry.data, entry.options):
        assert saved[CONF_OUTSIDE_SCHEDULE_SETTINGS] == {
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.day"],
            CONF_TURN_ON_SELECTION_OPTION: "Dim",
        }
        assert saved[CONF_INSIDE_SCHEDULE_SETTINGS] == {
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.night"],
            CONF_TURN_ON_SELECTION_OPTION: "Dim",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.mode",
        }


@pytest.mark.asyncio
@pytest.mark.allow_error_log  # HA reports the refused migration
async def test_newer_entry_does_not_load(hass: HomeAssistant) -> None:
    """An entry saved by a later release is left for that release."""
    entry = _entry(ENTITY_TYPE_LIGHT, {}, version=CONFIG_ENTRY_VERSION + 1)
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR


@pytest.mark.asyncio
async def test_scheduled_light_is_renamed_in_both_settings_sets(
    hass: HomeAssistant,
) -> None:
    """The top level and each settings set are renamed; values are copied as found."""
    outside = {
        "light_timeout": None,
        "hold_entities": ["input_boolean.guest"],
        "door_entity": "binary_sensor.door",
        "illuminance_entity": "binary_sensor.lux",
        CONF_ILLUMINANCE_MODE: "gate",
    }
    inside = {
        "effect_timeout": 10,
        "warn_timeout": 15,
        "occupancy_entity": "binary_sensor.occ",
        "maintain_occupancy_entity": "binary_sensor.maintain",
        "illuminance_entity": "binary_sensor.lux",
        CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_CONTROL,
    }
    entry = _entry(
        ENTITY_TYPE_SCHEDULED_LIGHT,
        {
            "schedule_entity": "binary_sensor.night",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: outside,
            CONF_INSIDE_SCHEDULE_SETTINGS: inside,
        },
    )
    for settings in (outside, inside):
        _set_referenced(hass, settings)
    hass.states.async_set("binary_sensor.night", "off")
    await setup_entries(hass, entry)

    assert entry.version == CONFIG_ENTRY_VERSION
    expected_outside = {
        CONF_TURN_OFF_TIMEOUT: None,
        CONF_KEEP_ON_ENTITIES: ["input_boolean.guest"],
        CONF_DOOR_SENSOR: "binary_sensor.door",
        CONF_ILLUMINANCE_SENSOR: "binary_sensor.lux",
        CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_GATE_ONLY,
    }
    expected_inside = {
        CONF_EFFECT_DURATION: 10,
        CONF_WARN_DURATION: 15,
        CONF_OCCUPANCY_SENSOR: "binary_sensor.occ",
        CONF_MAINTAIN_OCCUPANCY_SENSOR: "binary_sensor.maintain",
        CONF_ILLUMINANCE_SENSOR: "binary_sensor.lux",
        CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_CONTROL,
    }
    for saved in (entry.data, entry.options):
        assert saved[CONF_SCHEDULE_SENSOR] == "binary_sensor.night"
        assert "schedule_entity" not in saved
        assert saved[CONF_OUTSIDE_SCHEDULE_SETTINGS] == expected_outside
        assert saved[CONF_INSIDE_SCHEDULE_SETTINGS] == expected_inside


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("version", "minor_version"),
    [(1, 1), (2, 1), (2, 2)],
    ids=["version 1", "version 2.1", "version 2.2"],
)
async def test_mirror_schedule_definition_becomes_mirror(
    hass: HomeAssistant, version: int, minor_version: int
) -> None:
    """The binary_sensor definition is saved as mirror, and the schedule follows its
    source."""
    hass.states.async_set("binary_sensor.guests_home", "on")
    entry = _entry(
        ENTITY_TYPE_SCHEDULE,
        {
            CONF_SCHEDULE_DEFINITION: "binary_sensor",
            CONF_SCHEDULE_SOURCE: "binary_sensor.guests_home",
        },
        version=version,
        minor_version=minor_version,
    )
    await setup_entries(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert (entry.version, entry.minor_version) == (
        CONFIG_ENTRY_VERSION,
        CONFIG_ENTRY_MINOR_VERSION,
    )
    for saved in (entry.data, entry.options):
        assert saved[CONF_SCHEDULE_DEFINITION] == SCHEDULE_DEFINITION_MIRROR
    assert hass.states.get("binary_sensor.guests").state == "on"


@pytest.mark.asyncio
async def test_version_2_2_time_schedule_keeps_its_settings(
    hass: HomeAssistant,
) -> None:
    """Only the minor version moves for a schedule that is not a mirror."""
    entry = _entry(
        ENTITY_TYPE_SCHEDULE,
        {
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME,
            CONF_TIME_WINDOWS: [{"start": {"time": "06:00"}, "end": {"time": "08:00"}}],
        },
        version=2,
        minor_version=2,
    )
    before = dict(entry.data), dict(entry.options)
    await setup_entries(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == CONFIG_ENTRY_MINOR_VERSION
    assert (dict(entry.data), dict(entry.options)) == before


def _saved_by_2_2_0(
    hass: HomeAssistant, entry: MockConfigEntry, object_id: str
) -> None:
    """Add an entry whose entity the earlier release left in the registry."""
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "binary_sensor",
        DOMAIN,
        entry.entry_id,
        config_entry=entry,
        suggested_object_id=object_id,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("invert", [False, True], ids=["mirror", "inverted mirror"])
async def test_combined_schedule_saved_before_its_mirror_schedule(
    hass: HomeAssistant, invert: bool
) -> None:
    """At the update's first start, a combined schedule that is set up before its
    mirror schedule is migrated never takes it for a time-window schedule."""
    expected = "off" if invert else "on"
    hass.states.async_set("binary_sensor.guests_home", "on")
    # With the integration set up, each entry below is set up by itself, in order.
    assert await async_setup_component(hass, DOMAIN, {})
    combined = _entry(
        ENTITY_TYPE_COMBINED_SCHEDULE,
        {
            CONF_SCHEDULE_INPUTS: ["binary_sensor.guests"],
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ALL,
        },
        version=2,
        minor_version=2,
    )
    mirror = _entry(
        ENTITY_TYPE_SCHEDULE,
        {
            CONF_SCHEDULE_DEFINITION: "binary_sensor",
            CONF_SCHEDULE_SOURCE: "binary_sensor.guests_home",
            CONF_SCHEDULE_INVERT: invert,
        },
        version=2,
        minor_version=2,
    )
    _saved_by_2_2_0(hass, combined, "evening")
    _saved_by_2_2_0(hass, mirror, "guests")
    mock_restore_cache(
        hass,
        [
            State("binary_sensor.evening", expected),
            State("binary_sensor.guests", expected),
        ],
    )
    written: list[str] = []

    @callback
    def _note(event: Event) -> None:
        if event.data["entity_id"] == "binary_sensor.evening":
            written.append(event.data["new_state"].state)

    hass.bus.async_listen(EVENT_STATE_CHANGED, _note)
    hass.set_state(CoreState.starting)
    for entry in (combined, mirror):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await finish_startup(hass)

    assert mirror.minor_version == CONFIG_ENTRY_MINOR_VERSION
    assert hass.states.get("binary_sensor.guests").state == expected
    assert set(written) - {"unavailable"} == {expected}
    assert hass.states.get("binary_sensor.evening").state == expected


@pytest.mark.asyncio
async def test_mirror_schedule_source_is_found_before_its_migration(
    hass: HomeAssistant,
) -> None:
    """A mirror schedule's source counts as its input while its entry still has the
    binary_sensor definition."""
    mirror = _entry(
        ENTITY_TYPE_SCHEDULE,
        {
            CONF_SCHEDULE_DEFINITION: "binary_sensor",
            CONF_SCHEDULE_SOURCE: "binary_sensor.guests_home",
        },
        version=2,
        minor_version=2,
    )
    _saved_by_2_2_0(hass, mirror, "guests")

    assert sensor_input_ids(hass, "binary_sensor.guests") == [
        "binary_sensor.guests_home"
    ]
