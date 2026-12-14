"""Tests for the MoLight config flow."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.light import LightEntityFeature
from homeassistant.data_entry_flow import FlowResultType, section
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    label_registry as lr,
)
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import molight
from custom_components.molight.config_flow import (
    COLOR_MODE_NONE,
    COLOR_MODE_RGB,
    COLOR_MODE_TEMP,
    CONF_AUTO_ON_COLOR_MODE,
    CONF_EFFECT_COLOR_MODE,
    CONF_STANDBY_COLOR_MODE,
    CONF_WARN_COLOR_MODE,
    SECTION_ADVANCED,
    SECTION_BEHAVIOR,
    SECTION_ON_VALUES,
    SECTION_SENSORS,
    SECTION_STANDBY,
    SECTION_WARNING,
    MoLightConfigFlow,
    _validate_brightness_support,
    _validate_colors,
    _validate_remote,
    _validate_turn_on_selection,
)
from custom_components.molight.const import (
    AFFIX_TARGET_ENTITY_ID,
    AFFIX_TARGET_NAME,
    ASSIGN_ROLE_MAINTAIN,
    ASSIGN_ROLE_OCCUPANCY,
    CONF_AFFIX_PREFIX,
    CONF_AFFIX_SUFFIX,
    CONF_AFFIX_TARGET,
    CONF_ASSIGN_LIGHTS,
    CONF_ASSIGN_ROLE,
    CONF_ASSIGN_SENSOR,
    CONF_AUTO_OFF_TRANSITION,
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_AUTO_ON_COLOR_TEMP,
    CONF_AUTO_ON_RGB_COLOR,
    CONF_AUTO_ON_TRANSITION,
    CONF_BRIGHTNESS_STEP,
    CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    CONF_CONFIRM_CONVERSION,
    CONF_CONVERT_LIGHTS,
    CONF_DOOR_MODE,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_BRIGHTNESS,
    CONF_EFFECT_COLOR_TEMP,
    CONF_EFFECT_DURATION,
    CONF_EFFECT_RGB_COLOR,
    CONF_EFFECT_TRANSITION,
    CONF_ENTITY_ID,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_FALSE_OFF_DELAY,
    CONF_FILTER_AREAS,
    CONF_FILTER_LABELS,
    CONF_ILLUMINANCE_HYSTERESIS,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_MAINTAIN_SENSORS,
    CONF_MATCH_SCHEDULE_AFTER_RESTART,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OCCUPANCY_TURN_ON,
    CONF_OFF_BUTTONS_SINGLE,
    CONF_ON_BUTTONS_DOUBLE,
    CONF_ON_BUTTONS_SINGLE,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_PRESELECT_ALL,
    CONF_PRESET_1_BRIGHTNESS,
    CONF_PRESET_1_BUTTONS_SINGLE,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_END_ACTION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_INVERT,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_OPERATOR,
    CONF_SCHEDULE_SENSOR,
    CONF_SCHEDULE_SOURCE,
    CONF_SELECTED_ENTITIES,
    CONF_STANDBY_BRIGHTNESS,
    CONF_STANDBY_COLOR_TEMP,
    CONF_STANDBY_RGB_COLOR,
    CONF_TARGET_LIGHTS,
    CONF_TIME_WINDOWS,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_OFF_TRIGGERS,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    CONF_TURN_ON_TRIGGERS,
    CONF_WARN_BRIGHTNESS,
    CONF_WARN_COLOR_TEMP,
    CONF_WARN_DURATION,
    CONF_WARN_RGB_COLOR,
    CONF_WARN_TRANSITION,
    DATA_DISCOVERY_RESERVED,
    DEFAULT_SCHEDULE_MODE,
    DOMAIN,
    DOOR_MODE_OPEN_CLOSE,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_REMOTE,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    ILLUMINANCE_MODE_GATE_ONLY,
    MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE,
    OCCUPANCY_TURN_ON_MOLIGHT,
    OCCUPANCY_TURN_ON_OWN_SYSTEM,
    REMOTE_ACTION_FIELDS,
    REMOTE_ACTION_OFF,
    REMOTE_ACTION_ON,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_DEFINITION_TIME,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_TURN_OFF,
    SCHEDULE_OPERATOR_ALL,
    SCHEDULE_OPERATOR_ANY,
    STANDBY_KEYS,
)
from custom_components.molight.helpers import entry_settings
from tests.conftest import TORONTO, set_home, settle, setup_entries
from tests.real_entities import RealButton, add_real

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

# The frontend always submits every section key, even collapsed sections that
# were never opened. The section markers have no defaults, so programmatic
# submissions must do the same; an empty dict makes voluptuous fill in the
# per-field defaults. Spread one of these first so explicit sections override.
EMPTY_LIGHT_SECTIONS = {SECTION_SENSORS: {}, SECTION_BEHAVIOR: {}, SECTION_WARNING: {}}
EMPTY_LIGHT_CREATE_SECTIONS = {**EMPTY_LIGHT_SECTIONS, SECTION_ADVANCED: {}}
# A Virtual Scheduled Light's inside-schedule form adds the standby section.
EMPTY_INSIDE_LIGHT_SECTIONS = {**EMPTY_LIGHT_SECTIONS, SECTION_STANDBY: {}}


async def _start_create(hass: HomeAssistant) -> dict:
    """Init the flow and pick 'Create a single entity' from the menu.

    Returns the flow result at the entity-type picker (the 'create' step).
    """
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "create"}
    )


async def _choose_time_schedule(hass: HomeAssistant, result: dict) -> dict:
    """Advance a Virtual Schedule Sensor flow to its time-window form."""
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME},
    )


async def _choose_time_schedule_options(hass: HomeAssistant, result: dict) -> dict:
    """Advance schedule options to its time-window form."""
    return await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME},
    )


async def _setup_night_schedule(hass: HomeAssistant) -> None:
    """Set up the schedule sensor used by virtual light flow tests."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Night Schedule",
            CONF_TIME_WINDOWS: [{"start": {"time": "21:00"}, "end": {"time": "07:00"}}],
        },
    )
    await setup_entries(hass, entry)


async def _start_discovery(hass: HomeAssistant, step: str) -> dict:
    """Init the flow and pick a discovery step from the menu.

    Returns the flow result at that discovery's filter step.
    """
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def _reach_discovery_select(hass: HomeAssistant, step: str) -> dict:
    """Advance a discovery flow past an unfiltered filter step.

    Returns the flow result at the entity checklist (the '<step>_select'
    step), with every candidate offered and pre-selected.
    """
    result = await _start_discovery(hass, step)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == step
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == f"{step}_select"
    return result


def _offered_candidates(result: dict) -> set[str]:
    """Entity IDs the discovery form pre-selects (by default all candidates)."""
    return set(_suggested_values(result["data_schema"])[CONF_SELECTED_ENTITIES])


def _suggested_values(schema) -> dict:
    """The suggested values a form schema carries, section values nested."""
    out: dict = {}
    for marker, value in schema.schema.items():
        if isinstance(value, section):
            inner = _suggested_values(value.schema)
            if inner:
                out[marker.schema] = inner
        elif (
            getattr(marker, "description", None)
            and "suggested_value" in marker.description
        ):
            out[marker.schema] = marker.description["suggested_value"]
    return out


def _selector_config(result: dict, key: str) -> dict:
    """Return a form field's selector config."""
    return next(
        value.config
        for marker, value in result["data_schema"].schema.items()
        if str(marker) == key
    )


def _section_selector_config(result: dict, section_key: str, key: str) -> dict:
    """Return a selector config nested inside a form section."""
    section_schema = next(
        value.schema
        for marker, value in result["data_schema"].schema.items()
        if str(marker) == section_key
    )
    return next(
        value.config
        for marker, value in section_schema.schema.items()
        if str(marker) == key
    )


@pytest.mark.asyncio
async def test_config_flow_occupancy(hass: HomeAssistant) -> None:
    """Full config flow creates an occupancy sensor entry."""
    result = await _start_create(hass)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "create"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY},
    )
    assert result["step_id"] == "occupancy"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hall Occupancy"
    assert result["data"][CONF_ENTITY_TYPE] == ENTITY_TYPE_OCCUPANCY
    # Unsubmitted fields fall back to their schema defaults.
    assert result["data"][CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT] == 60


@pytest.mark.asyncio
async def test_occupancy_source_picker_excludes_molight_occupancy_sensors(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Neither type of MoLight occupancy sensor can be wrapped again."""
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    await setup_entries(hass, occupancy_entry, combined)

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY}
    )

    assert set(_selector_config(result, CONF_OCCUPANCY_SOURCE)["exclude_entities"]) == {
        "binary_sensor.combined",
        "binary_sensor.test_occupancy",
    }


@pytest.mark.asyncio
async def test_occupancy_create_rejects_molight_source_from_stale_form(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Submission re-checks a MoLight source created after the form was opened."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY}
    )
    assert _selector_config(result, CONF_OCCUPANCY_SOURCE)["exclude_entities"] == []

    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Nested Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.test_occupancy",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {},
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_OCCUPANCY_SOURCE: "occupancy_source_molight"}
    assert _suggested_values(result["data_schema"])[CONF_OCCUPANCY_SOURCE] == (
        "binary_sensor.test_occupancy"
    )


@pytest.mark.asyncio
async def test_config_flow_schedule_with_sun(hass: HomeAssistant) -> None:
    """Schedule flow builds a window with sun event edges."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    assert result["step_id"] == "schedule"
    result = await _choose_time_schedule(hass, result)
    assert result["step_id"] == "schedule_time"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            "start": {
                "time": "21:00:00",
                "sun": "sunset",
                "offset": -15,
                "combine": "latest",
            },
            "end": {
                "time": "07:00:00",
                "sun": "sunrise",
                "offset": 10,
                "combine": "earliest",
            },
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TIME_WINDOWS] == [
        {
            "start": {
                "time": "21:00:00",
                "sun": "sunset",
                "offset": -15,
                "combine": "latest",
            },
            "end": {
                "time": "07:00:00",
                "sun": "sunrise",
                "offset": 10,
                "combine": "earliest",
            },
        }
    ]


@pytest.mark.asyncio
async def test_config_flow_schedule_rejects_incomplete_window(
    hass: HomeAssistant,
) -> None:
    """A half-filled window is rejected instead of silently dropped."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await _choose_time_schedule(hass, result)

    # Start edge only, no end.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            "start": {"time": "21:00:00"},
            "end": {},
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_incomplete"}

    # Sun-only edges (no fixed times) are a complete window.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            "start": {"sun": "sunset"},
            "end": {"sun": "sunrise"},
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TIME_WINDOWS] == [
        {
            "start": {"sun": "sunset", "combine": "latest"},
            "end": {"sun": "sunrise", "combine": "latest"},
        }
    ]


# A sun event with a fixed time in its own half of the day is a same-day
# window; these pairs have the end before the start all year.
_NEVER_OPEN_WINDOWS = [
    ({"sun": "sunrise"}, {"time": "01:00:00"}),
    ({"sun": "sunset"}, {"time": "13:00:00"}),
    ({"time": "11:00:00"}, {"sun": "sunrise"}),
    ({"time": "23:00:00"}, {"sun": "sunset"}),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("start", "end"), _NEVER_OPEN_WINDOWS)
async def test_config_flow_schedule_rejects_a_window_that_never_opens(
    hass: HomeAssistant, start: dict, end: dict
) -> None:
    """A window that is empty every day of the year is an error, and the
    opposite window, inverted, is accepted in its place."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await _choose_time_schedule(hass, result)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Day", "start": start, "end": end, SECTION_ADVANCED: {}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_never_opens"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Day",
            "start": end,
            "end": start,
            CONF_SCHEDULE_INVERT: True,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_SCHEDULE_INVERT] is True


_OFFSET_WITHOUT_SUN = [
    ({"time": "21:00:00", "sun": "none", "offset": -30}, {"time": "23:00:00"}),
    ({"time": "21:00:00"}, {"time": "23:00:00", "offset": 15}),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("start", "end"), _OFFSET_WITHOUT_SUN)
@pytest.mark.parametrize("form", ["create", "configure"])
async def test_schedule_rejects_a_sun_offset_without_a_sun_event(
    hass: HomeAssistant, schedule_entry: MockConfigEntry, form: str, start, end
) -> None:
    """An offset with no sun event to shift is rejected rather than dropped;
    with the offset cleared the same window saves."""
    if form == "create":
        result = await _start_create(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
        )
        result = await _choose_time_schedule(hass, result)
        configure = hass.config_entries.flow.async_configure
        extra = {SECTION_ADVANCED: {}}
    else:
        await setup_entries(hass, schedule_entry)
        result = await hass.config_entries.options.async_init(schedule_entry.entry_id)
        result = await _choose_time_schedule_options(hass, result)
        configure = hass.config_entries.options.async_configure
        extra = {}
    window = {CONF_NAME: "Evening", "start": start, "end": end, **extra}

    result = await configure(result["flow_id"], window)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "offset_requires_sun"}

    window["start"] = {**start, "offset": 0}
    window["end"] = {**end, "offset": 0}
    result = await configure(result["flow_id"], window)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TIME_WINDOWS] == [
        {"start": {"time": "21:00:00"}, "end": {"time": "23:00:00"}}
    ]


@pytest.mark.asyncio
async def test_config_flow_schedule_accepts_a_window_empty_part_of_the_year(
    hass: HomeAssistant,
) -> None:
    """Sunset -> 21:00 in Toronto is empty in June only: no error."""
    await set_home(hass, *TORONTO)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await _choose_time_schedule(hass, result)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Evening",
            "start": {"sun": "sunset"},
            "end": {"time": "21:00:00"},
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_config_flow_schedule_rejects_a_window_a_wrong_time_zone_empties(
    hass: HomeAssistant,
) -> None:
    """On a UTC clock at a Californian location sunset is at about 03:00, so
    sunset -> 23:00 never opens; with the right time zone it does."""
    await hass.config.async_set_time_zone("UTC")
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await _choose_time_schedule(hass, result)
    window = {
        CONF_NAME: "Evening",
        "start": {"sun": "sunset"},
        "end": {"time": "23:00:00"},
        SECTION_ADVANCED: {},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], window)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_never_opens"}

    await hass.config.async_set_time_zone("America/Los_Angeles")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], window)
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.parametrize(("start", "end"), _NEVER_OPEN_WINDOWS)
async def test_schedule_options_reject_a_window_that_never_opens(
    hass: HomeAssistant, schedule_entry: MockConfigEntry, start: dict, end: dict
) -> None:
    """The Configure form applies the same check and keeps the saved window."""
    await setup_entries(hass, schedule_entry)
    saved = entry_settings(schedule_entry)[CONF_TIME_WINDOWS]

    result = await hass.config_entries.options.async_init(schedule_entry.entry_id)
    result = await _choose_time_schedule_options(hass, result)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NAME: "Test Schedule", "start": start, "end": end},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_never_opens"}
    assert entry_settings(schedule_entry)[CONF_TIME_WINDOWS] == saved


@pytest.mark.asyncio
async def test_config_flow_binary_sensor_schedule_excludes_schedule_sources(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """A binary sensor schedule is reusable but cannot chain another schedule."""
    hass.states.async_set("binary_sensor.house_mode", "off")

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    assert result["step_id"] == "schedule_source"
    assert (
        "binary_sensor.test_schedule"
        not in _selector_config(result, CONF_SCHEDULE_SOURCE)["exclude_entities"]
    )

    # A schedule created after the form opened is absent from its frozen
    # selector exclusion, so submission must be rejected by the submit check.
    await setup_entries(hass, schedule_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Nested Schedule",
            CONF_SCHEDULE_SOURCE: "binary_sensor.test_schedule",
            CONF_SCHEDULE_INVERT: False,
            SECTION_ADVANCED: {},
        },
    )
    assert result["errors"] == {
        CONF_SCHEDULE_SOURCE: "schedule_source_molight_schedule"
    }
    assert (
        "binary_sensor.test_schedule"
        in _selector_config(result, CONF_SCHEDULE_SOURCE)["exclude_entities"]
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "House Mode Schedule",
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            CONF_SCHEDULE_INVERT: True,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
        CONF_NAME: "House Mode Schedule",
        CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
        CONF_SCHEDULE_INVERT: True,
    }


@pytest.mark.asyncio
async def test_binary_sensor_schedule_entity_id_exists_change_preserves_second_step(
    hass: HomeAssistant,
) -> None:
    """Going back from the Entity ID already exists step restores the source
    form."""
    hass.states.async_set("binary_sensor.house_mode", "off")
    hass.states.async_set("binary_sensor.source_schedule", "off")
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    source_input = {
        CONF_NAME: "Source Schedule",
        CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
        CONF_SCHEDULE_INVERT: True,
        SECTION_ADVANCED: {},
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], source_input
    )
    assert result["step_id"] == "confirm_entity_id"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_change"}
    )
    assert result["step_id"] == "schedule_source"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "Source Schedule"
    assert suggested[CONF_SCHEDULE_SOURCE] == "binary_sensor.house_mode"
    assert suggested[CONF_SCHEDULE_INVERT] is True

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **source_input,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "distinct_schedule"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "distinct_schedule"


@pytest.mark.asyncio
async def test_schedule_options_can_change_definition(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Changing from time to source drops the obsolete window definition."""
    await setup_entries(hass, schedule_entry)
    hass.states.async_set("binary_sensor.house_mode", "on")

    result = await hass.config_entries.options.async_init(schedule_entry.entry_id)
    assert result["data_schema"]({})[CONF_SCHEDULE_DEFINITION] == (
        SCHEDULE_DEFINITION_TIME
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "House Mode",
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            CONF_SCHEDULE_INVERT: False,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    cfg = entry_settings(schedule_entry)
    assert cfg[CONF_SCHEDULE_DEFINITION] == SCHEDULE_DEFINITION_BINARY_SENSOR
    assert cfg[CONF_SCHEDULE_SOURCE] == "binary_sensor.house_mode"
    assert CONF_TIME_WINDOWS not in cfg


@pytest.mark.asyncio
async def test_binary_sensor_schedule_options_prefill_source_and_inversion(
    hass: HomeAssistant,
) -> None:
    """Editing a binary sensor schedule restores its source-specific values."""
    hass.states.async_set("binary_sensor.house_mode", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "House Mode",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            CONF_SCHEDULE_INVERT: True,
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    assert result["step_id"] == "schedule_source"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "House Mode"
    assert suggested[CONF_SCHEDULE_SOURCE] == "binary_sensor.house_mode"
    assert suggested[CONF_SCHEDULE_INVERT] is True


@pytest.mark.asyncio
async def test_binary_sensor_schedule_options_reject_schedule_source(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Options reject a forced source that is another MoLight schedule."""
    hass.states.async_set("binary_sensor.house_mode", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Source Schedule",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            CONF_SCHEDULE_INVERT: False,
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    assert (
        "binary_sensor.test_schedule"
        not in _selector_config(result, CONF_SCHEDULE_SOURCE)["exclude_entities"]
    )

    # The form's exclusion list is frozen, so a newly created schedule reaches
    # the submit check from this already-open options flow.
    await setup_entries(hass, schedule_entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Source Schedule",
            CONF_SCHEDULE_SOURCE: "binary_sensor.test_schedule",
            CONF_SCHEDULE_INVERT: False,
        },
    )
    assert result["step_id"] == "schedule_source"
    assert result["errors"] == {
        CONF_SCHEDULE_SOURCE: "schedule_source_molight_schedule"
    }
    assert (
        "binary_sensor.test_schedule"
        in _selector_config(result, CONF_SCHEDULE_SOURCE)["exclude_entities"]
    )
    assert entry_settings(entry)[CONF_SCHEDULE_SOURCE] == "binary_sensor.house_mode"


@pytest.mark.asyncio
async def test_schedule_options_can_change_source_definition_to_time(
    hass: HomeAssistant,
) -> None:
    """Changing from source to time drops the source and keeps inversion."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "House Mode",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            CONF_SCHEDULE_INVERT: True,
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["data_schema"]({})[CONF_SCHEDULE_DEFINITION] == (
        SCHEDULE_DEFINITION_BINARY_SENSOR
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME},
    )
    assert result["step_id"] == "schedule_time"

    # Omitting inversion exercises the form default inherited from the source
    # definition rather than explicitly submitting the same value again.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Daytime",
            "start": {"time": "08:00:00"},
            "end": {"time": "18:00:00"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    cfg = entry_settings(entry)
    assert cfg == {
        CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
        CONF_NAME: "Daytime",
        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME,
        CONF_SCHEDULE_INVERT: True,
        CONF_TIME_WINDOWS: [
            {
                "start": {"time": "08:00:00"},
                "end": {"time": "18:00:00"},
            }
        ],
    }


@pytest.mark.asyncio
async def test_config_flow_virtual_light(hass: HomeAssistant) -> None:
    """Full config flow creates a regular Virtual Light entry."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT},
    )
    assert result["step_id"] == "light"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Living Room",
            CONF_LIGHTS: ["light.living_room_1", "light.living_room_2"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: ["input_boolean.guest_mode"]},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Living Room"
    assert result["data"][CONF_KEEP_ON_ENTITIES] == ["input_boolean.guest_mode"]
    # Unsubmitted effect and warn stages default to disabled.
    assert result["data"][CONF_EFFECT_DURATION] == 0
    assert result["data"][CONF_WARN_DURATION] == 0
    assert CONF_WARN_BRIGHTNESS not in result["data"]


@pytest.mark.asyncio
async def test_schedule_pickers_exclude_other_molight_binary_sensors(
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    illuminance_entry: MockConfigEntry,
    schedule_entry: MockConfigEntry,
) -> None:
    """Regular Virtual Light and Virtual Scheduled Light forms only offer MoLight
    schedules."""
    await setup_entries(hass, occupancy_entry, illuminance_entry, schedule_entry)
    excluded = {"binary_sensor.test_occupancy", "binary_sensor.test_illuminance"}

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    regular_selector = _section_selector_config(
        result, SECTION_SENSORS, CONF_SCHEDULE_SENSOR
    )
    assert regular_selector["integration"] == DOMAIN
    assert regular_selector["domain"] == ["binary_sensor"]
    assert set(regular_selector["exclude_entities"]) == excluded

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    scheduled_selector = _selector_config(result, CONF_SCHEDULE_SENSOR)
    assert scheduled_selector["integration"] == DOMAIN
    assert scheduled_selector["domain"] == ["binary_sensor"]
    assert set(scheduled_selector["exclude_entities"]) == excluded


@pytest.mark.asyncio
async def test_light_flows_reject_non_schedule_virtual_sensor(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A stale or crafted submission cannot bypass schedule picker filtering."""
    regular = await _start_create(hass)
    regular = await hass.config_entries.flow.async_configure(
        regular["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    scheduled = await _start_create(hass)
    scheduled = await hass.config_entries.flow.async_configure(
        scheduled["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    await setup_entries(hass, occupancy_entry)

    result = await hass.config_entries.flow.async_configure(
        regular["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["step_id"] == "light"
    assert result["errors"] == {"base": "schedule_sensor_not_schedule"}

    result = await hass.config_entries.flow.async_configure(
        scheduled["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
            SECTION_ADVANCED: {},
        },
    )
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_SCHEDULE_SENSOR: "schedule_sensor_not_schedule"}


@pytest.mark.asyncio
async def test_light_options_keep_existing_non_schedule_sensor(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A legacy sensor remains visible and may be kept."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Legacy Light",
            CONF_LIGHTS: ["light.hallway"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
        },
    )
    await setup_entries(hass, occupancy_entry, light)

    result = await hass.config_entries.options.async_init(light.entry_id)
    schedule_selector = _section_selector_config(
        result, SECTION_SENSORS, CONF_SCHEDULE_SENSOR
    )
    assert "binary_sensor.test_occupancy" not in schedule_selector["exclude_entities"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Legacy Light",
            CONF_LIGHTS: ["light.hallway"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {
                CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
                CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY

    scheduled = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Legacy Scheduled Light",
            CONF_LIGHTS: ["light.hallway_2"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
    )
    await setup_entries(hass, scheduled)
    result = await hass.config_entries.options.async_init(scheduled.entry_id)
    schedule_selector = _selector_config(result, CONF_SCHEDULE_SENSOR)
    assert "binary_sensor.test_occupancy" not in schedule_selector["exclude_entities"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Legacy Scheduled Light",
            CONF_LIGHTS: ["light.hallway_2"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
        },
    )
    assert result["step_id"] == "scheduled_light_outside"


@pytest.mark.asyncio
async def test_light_options_reject_different_non_schedule_sensor(
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    illuminance_entry: MockConfigEntry,
) -> None:
    """Only the exact stored legacy entity may be kept."""
    regular = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Legacy Light",
            CONF_LIGHTS: ["light.hallway"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
        },
    )
    scheduled = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Legacy Scheduled Light",
            CONF_LIGHTS: ["light.hallway_2"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
    )
    await setup_entries(hass, occupancy_entry, regular, scheduled)
    regular_result = await hass.config_entries.options.async_init(regular.entry_id)
    scheduled_result = await hass.config_entries.options.async_init(scheduled.entry_id)

    # The replacement appears after both forms were rendered, so flow-level
    # validation, not only the selector's original exclusion list, must reject it.
    await setup_entries(hass, illuminance_entry)
    result = await hass.config_entries.options.async_configure(
        regular_result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Legacy Light",
            CONF_LIGHTS: ["light.hallway"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {
                CONF_SCHEDULE_SENSOR: "binary_sensor.test_illuminance",
                CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
            },
        },
    )
    assert result["step_id"] == "light"
    assert result["errors"] == {"base": "schedule_sensor_not_schedule"}

    result = await hass.config_entries.options.async_configure(
        scheduled_result["flow_id"],
        {
            CONF_NAME: "Legacy Scheduled Light",
            CONF_LIGHTS: ["light.hallway_2"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_illuminance",
        },
    )
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_SCHEDULE_SENSOR: "schedule_sensor_not_schedule"}


@pytest.mark.asyncio
async def test_config_flow_virtual_scheduled_light(hass: HomeAssistant) -> None:
    """The three main forms store two independent settings sets."""
    await _setup_night_schedule(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    assert result["step_id"] == "scheduled_light"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {CONF_ENTITY_ID: "scheduled_hallway"},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.day_occupancy"},
            SECTION_BEHAVIOR: {CONF_AUTO_ON_BRIGHTNESS: 80},
        },
    )
    assert result["step_id"] == "scheduled_light_inside"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_OFF_TIMEOUT] == 300
    assert suggested[SECTION_SENSORS][CONF_OCCUPANCY_SENSOR] == (
        "binary_sensor.day_occupancy"
    )
    assert suggested[SECTION_BEHAVIOR][CONF_AUTO_ON_BRIGHTNESS] == 80

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.night_occupancy"},
            SECTION_BEHAVIOR: {CONF_AUTO_ON_BRIGHTNESS: 20},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert data[CONF_ENTITY_ID] == "scheduled_hallway"
    assert data[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_KEEP
    assert "outside_schedule_settings" in data
    assert "inside_schedule_settings" in data
    assert "outside_settings" not in data
    assert "inside_settings" not in data
    assert data[CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 300
    assert data[CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_AUTO_ON_BRIGHTNESS] == 80
    assert data[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 60
    assert data[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_AUTO_ON_BRIGHTNESS] == 20
    assert CONF_SCHEDULE_SENSOR not in data[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert CONF_SCHEDULE_SENSOR not in data[CONF_INSIDE_SCHEDULE_SETTINGS]


@pytest.mark.asyncio
async def test_scheduled_light_turn_on_selection_for_each_settings_set(
    hass: HomeAssistant,
) -> None:
    """Each settings set gets its own generic turn-on selection step."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.mode", "Day", {"options": ["Day", "Night"]})
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"]},
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Day"}
    )
    assert result["step_id"] == "scheduled_light_inside"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"]},
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Night"}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert (
        result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_TURN_ON_SELECTION_OPTION]
        == "Day"
    )
    assert (
        result["data"][CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_ON_SELECTION_OPTION]
        == "Night"
    )


@pytest.mark.asyncio
async def test_scheduled_light_options_edit_both_settings(
    hass: HomeAssistant,
) -> None:
    """The options flow uses the same three main forms and preserves each settings
    set."""
    await _setup_night_schedule(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 300},
            CONF_INSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_AUTO_ON_BRIGHTNESS: 20,
            },
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "scheduled_light"
    assert (
        result["data_schema"]({})[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_KEEP
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway Updated",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_TURN_OFF,
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 240},
    )
    assert result["step_id"] == "scheduled_light_inside"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_OFF_TIMEOUT] == 60
    assert suggested[SECTION_BEHAVIOR][CONF_AUTO_ON_BRIGHTNESS] == 20

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 45,
            SECTION_BEHAVIOR: {CONF_AUTO_ON_BRIGHTNESS: 15},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(entry)
    assert cfg[CONF_NAME] == "Hallway Updated"
    assert cfg[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_TURN_OFF
    assert cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 240
    assert cfg[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 45
    assert cfg[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_AUTO_ON_BRIGHTNESS] == 15


@pytest.mark.asyncio
async def test_scheduled_light_options_requires_replacing_deleted_schedule(
    hass: HomeAssistant,
) -> None:
    """A removed schedule sensor is required and rejected if saved again."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.deleted_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 300},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schedule_marker = next(
        marker
        for marker in result["data_schema"].schema
        if str(marker) == CONF_SCHEDULE_SENSOR
    )
    assert isinstance(schedule_marker, vol.Required)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.deleted_schedule",
        },
    )
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_SCHEDULE_SENSOR: "schedule_sensor_not_schedule"}


@pytest.mark.asyncio
async def test_scheduled_light_validates_each_settings_set_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Both settings forms enforce the occupancy timeout."""
    await _setup_night_schedule(hass)
    await setup_entries(hass, occupancy_entry)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )

    too_short = {
        **EMPTY_LIGHT_SECTIONS,
        CONF_TURN_OFF_TIMEOUT: 20,
        SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], too_short
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert result["errors"] == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}

    valid = {**too_short, CONF_TURN_OFF_TIMEOUT: 60}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], valid)
    assert result["step_id"] == "scheduled_light_inside"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**too_short, SECTION_STANDBY: {}}
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert result["errors"] == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**valid, SECTION_STANDBY: {}}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_occupancy_edit_checks_both_settings_sets(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Raising an occupancy timeout respects the shorter of the two turn-off
    timeouts."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy",
            },
            CONF_INSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 30,
                CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy",
            },
        },
    )
    await setup_entries(hass, occupancy_entry, light)

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 45,
            SECTION_ADVANCED: {},
        },
    )
    assert result["errors"] == {CONF_OCCUPANCY_TIMEOUT: "occupancy_timeout_too_long"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 25,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_scheduled_light_entity_id_already_exists_can_go_back(
    hass: HomeAssistant,
) -> None:
    """The Entity ID already exists step, shown after all three forms,
    preserves them."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.hallway", "off")
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    shared = {
        CONF_NAME: "Hallway",
        CONF_LIGHTS: ["light.real_hallway"],
        CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        SECTION_ADVANCED: {},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], shared)
    outside = {
        **EMPTY_LIGHT_SECTIONS,
        CONF_TURN_OFF_TIMEOUT: 300,
        SECTION_BEHAVIOR: {CONF_AUTO_ON_BRIGHTNESS: 80},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], outside)
    inside = {
        **EMPTY_INSIDE_LIGHT_SECTIONS,
        CONF_TURN_OFF_TIMEOUT: 60,
        SECTION_BEHAVIOR: {CONF_AUTO_ON_BRIGHTNESS: 20},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], inside)
    assert result["step_id"] == "confirm_entity_id"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_change"}
    )
    assert result["step_id"] == "scheduled_light"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "Hallway"
    assert suggested[CONF_LIGHTS] == ["light.real_hallway"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **shared,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "scheduled_hallway"},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_OFF_TIMEOUT] == 300
    assert suggested[SECTION_BEHAVIOR][CONF_AUTO_ON_BRIGHTNESS] == 80

    result = await hass.config_entries.flow.async_configure(result["flow_id"], outside)
    assert result["step_id"] == "scheduled_light_inside"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_OFF_TIMEOUT] == 60
    assert suggested[SECTION_BEHAVIOR][CONF_AUTO_ON_BRIGHTNESS] == 20

    result = await hass.config_entries.flow.async_configure(result["flow_id"], inside)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "scheduled_hallway"


@pytest.mark.asyncio
async def test_scheduled_light_inside_selection_prefills_from_outside(
    hass: HomeAssistant,
) -> None:
    """An inside form keeping the outside select entity carries its selection over."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.mode", "Day", {"options": ["Day", "Night"]})
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    settings = {
        **EMPTY_LIGHT_SECTIONS,
        CONF_TURN_OFF_TIMEOUT: 300,
        SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"]},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], settings)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_OPTION: "Day",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.theme",
        },
    )
    assert result["step_id"] == "scheduled_light_inside"
    # The inside form is prefilled with the outside settings, select entity included.
    suggested = _suggested_values(result["data_schema"])
    assert suggested[SECTION_BEHAVIOR][CONF_TURN_ON_SELECTION_ENTITIES] == [
        "select.mode"
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**settings, SECTION_STANDBY: {}}
    )
    assert result["step_id"] == "scheduled_light_selection"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_ON_SELECTION_OPTION] == "Day"
    assert suggested[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == "input_select.theme"

    # Submitting the carried values unchanged stores them in the inside settings.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_OPTION: "Day",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.theme",
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    inside = result["data"][CONF_INSIDE_SCHEDULE_SETTINGS]
    assert inside[CONF_TURN_ON_SELECTION_OPTION] == "Day"
    assert inside[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == "input_select.theme"


@pytest.mark.asyncio
async def test_scheduled_light_options_edit_and_clear_turn_on_selection(
    hass: HomeAssistant,
) -> None:
    """Each settings set's selection step prefills its own values; clearing drops
    them."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.mode", "Day", {"options": ["Day", "Night", "Dusk"]})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 300,
                CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"],
                CONF_TURN_ON_SELECTION_OPTION: "Day",
                CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.theme",
            },
            CONF_INSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"],
                CONF_TURN_ON_SELECTION_OPTION: "Night",
            },
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[SECTION_BEHAVIOR][CONF_TURN_ON_SELECTION_ENTITIES] == [
        "select.mode"
    ]

    # Outside: keep the select entity, so the selection step shows the entry settings.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"]},
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    assert _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)["entity_id"] == (
        "select.mode"
    )
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_ON_SELECTION_OPTION] == "Day"
    assert suggested[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == "input_select.theme"

    # A bad option is rejected on this step, and the form stays on this settings set.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Nope"}
    )
    assert result["step_id"] == "scheduled_light_selection"
    assert result["errors"] == {"base": "turn_on_selection_invalid_option"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_OPTION: "Dusk",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.theme",
        },
    )
    assert result["step_id"] == "scheduled_light_inside"
    suggested = _suggested_values(result["data_schema"])
    assert suggested[SECTION_BEHAVIOR][CONF_TURN_ON_SELECTION_ENTITIES] == [
        "select.mode"
    ]

    # Inside: clear the select entity; no selection step, and its values are dropped.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(entry)
    outside = cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert outside[CONF_TURN_ON_SELECTION_ENTITIES] == ["select.mode"]
    assert outside[CONF_TURN_ON_SELECTION_OPTION] == "Dusk"
    # The resubmitted option source entity survives the trip through the selection step.
    assert outside[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == "input_select.theme"
    inside = cfg[CONF_INSIDE_SCHEDULE_SETTINGS]
    assert CONF_TURN_ON_SELECTION_ENTITIES not in inside
    assert CONF_TURN_ON_SELECTION_OPTION not in inside
    assert CONF_TURN_ON_SELECTION_SOURCE_ENTITY not in inside

    # A second pass that keeps the select entity but omits the option source
    # entity clears it: the selection step owns the field, so absence is a
    # clear, not a keep.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"]},
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Dusk"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    outside = entry_settings(entry)[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert outside[CONF_TURN_ON_SELECTION_OPTION] == "Dusk"
    assert CONF_TURN_ON_SELECTION_SOURCE_ENTITY not in outside


@pytest.mark.asyncio
async def test_scheduled_light_options_inside_selection_step(
    hass: HomeAssistant,
) -> None:
    """The inside settings reach their own selection step and store the result."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.mode", "Day", {"options": ["Day", "Night"]})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 300},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    )
    assert result["step_id"] == "scheduled_light_inside"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.mode"]},
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    assert result["description_placeholders"] == {"entity_id": "select.mode"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Night"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(entry)
    assert CONF_TURN_ON_SELECTION_ENTITIES not in cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert cfg[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_ON_SELECTION_OPTION] == "Night"


@pytest.mark.asyncio
async def test_scheduled_light_requires_lights(hass: HomeAssistant) -> None:
    """The shared form rejects an empty lights list when creating and editing."""
    await _setup_night_schedule(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: [],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_LIGHTS: "lights_required"}

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 300},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
    )
    await setup_entries(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: [],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_LIGHTS: "lights_required"}


@pytest.mark.asyncio
async def test_scheduled_light_explicit_entity_id_conflict(
    hass: HomeAssistant,
) -> None:
    """A taken explicit entity ID is rejected on the first form; a late one
    returns to it."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.taken", "off")
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {CONF_ENTITY_ID: "taken"},
        },
    )
    assert result["step_id"] == "scheduled_light"
    # Base error: the entity_id field sits inside a collapsed section.
    assert result["errors"] == {"base": "entity_id_conflict"}

    # A free entity ID passes the first form ...
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {CONF_ENTITY_ID: "racy"},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    )
    assert result["step_id"] == "scheduled_light_inside"
    # ... but is taken by someone else before the last form is submitted.
    hass.states.async_set("light.racy", "off")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {"base": "entity_id_conflict"}
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "Hallway"
    assert suggested[SECTION_ADVANCED][CONF_ENTITY_ID] == "racy"

    # Picking another entity ID keeps both completed settings forms.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {CONF_ENTITY_ID: "free"},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert _suggested_values(result["data_schema"])[CONF_TURN_OFF_TIMEOUT] == 300
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    )
    assert _suggested_values(result["data_schema"])[CONF_TURN_OFF_TIMEOUT] == 60
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "free"


@pytest.mark.asyncio
async def test_light_flow_stores_turn_on_selection(hass: HomeAssistant) -> None:
    """A select-backed preset round-trips through the create flow."""
    hass.states.async_set(
        "select.wled_preset",
        "Warm White",
        {"options": ["Warm White", "Christmas"]},
    )
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )
    assert result["step_id"] == "light_selection"
    option_marker = next(
        marker
        for marker in result["data_schema"].schema
        if str(marker) == CONF_TURN_ON_SELECTION_OPTION
    )
    assert isinstance(option_marker, vol.Required)
    option_selector = _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)
    assert option_selector["entity_id"] == "select.wled_preset"
    assert option_selector["hide_states"] == ["unavailable", "unknown"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "  Christmas  "}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TURN_ON_SELECTION_ENTITIES] == ["select.wled_preset"]
    assert result["data"][CONF_TURN_ON_SELECTION_OPTION] == "Christmas"


_PRESET = "select.wled_preset"


async def _reach_selection(hass: HomeAssistant, flow: str) -> tuple[dict, Any]:
    """Advance a flow to its turn-on selection step for the preset select.

    Returns that step's result and the flow manager to submit it with.
    """
    behavior = {SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: [_PRESET]}}
    manager = hass.config_entries.flow
    if flow == "create":
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
        )
        form = {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            **behavior,
        }
    elif flow == "options":
        light = _light_entry("WLED", "wled")
        await setup_entries(hass, light)
        manager = hass.config_entries.options
        result = await manager.async_init(light.entry_id)
        form = {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            **behavior,
        }
    elif flow == "scheduled":
        await _setup_night_schedule(hass)
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
        )
        result = await manager.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hallway",
                CONF_LIGHTS: ["light.hallway_real"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                SECTION_ADVANCED: {},
            },
        )
        form = {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300, **behavior}
    else:
        hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
        result = await _reach_discovery_select(hass, "discover_light")
        result = await manager.async_configure(
            result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
        )
        form = {**EMPTY_LIGHT_SECTIONS, **behavior}
    result = await manager.async_configure(result["flow_id"], form)
    assert result["step_id"] in ("light_selection", "scheduled_light_selection")
    return result, manager


async def _stored_option(
    hass: HomeAssistant, flow: str, result: dict, manager: Any
) -> str:
    """Finish the flow and return the fixed/fallback option it stored."""
    if flow == "scheduled":
        assert result["step_id"] == "scheduled_light_inside"
        result = await manager.async_configure(
            result["flow_id"],
            {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60},
        )
        return result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS][
            CONF_TURN_ON_SELECTION_OPTION
        ]
    if flow == "discovery":
        assert result["type"] == FlowResultType.ABORT
        await hass.async_block_till_done()
        (created,) = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if entry_settings(e).get(CONF_LIGHTS) == ["light.desk"]
        ]
        return created.data[CONF_TURN_ON_SELECTION_OPTION]
    assert result["type"] == FlowResultType.CREATE_ENTRY
    return result["data"][CONF_TURN_ON_SELECTION_OPTION]


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options", "scheduled", "discovery"])
@pytest.mark.parametrize(
    ("options", "submitted", "stored"),
    [
        ([" Cozy "], " Cozy ", " Cozy "),
        ([" Cozy ", "Cozy"], " Cozy ", " Cozy "),
        ([" Cozy ", "Cozy"], "Cozy", "Cozy"),
        ([" Cozy ", "Cozy"], "  Cozy  ", "Cozy"),
        (["Night "], "Night", "Night "),
        (["Night "], " Night", "Night "),
        (None, "  Night ", "  Night "),
    ],
    ids=[
        "padded",
        "padded_beside_plain",
        "plain_beside_padded",
        "typed_padding_beside_padded",
        "typed_without_padding",
        "typed_other_padding",
        "select_entity_unavailable",
    ],
)
async def test_selection_keeps_an_options_own_padding(
    hass: HomeAssistant,
    flow: str,
    options: list[str] | None,
    submitted: str,
    stored: str,
) -> None:
    """An option the select entity offers is stored exactly, padding and all.

    Padding typed around an option is dropped when it leaves one option;
    with the select entity unavailable the value is stored as typed.
    """
    if options is None:
        hass.states.async_set(_PRESET, "unavailable")
    else:
        hass.states.async_set(_PRESET, options[0], {"options": options})
    result, manager = await _reach_selection(hass, flow)

    result = await manager.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: submitted}
    )

    assert await _stored_option(hass, flow, result, manager) == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options", "scheduled", "discovery"])
async def test_selection_rejects_typed_padding_that_names_two_options(
    hass: HomeAssistant, flow: str
) -> None:
    """Typed "Cozy" can't pick between " Cozy " and " Cozy"."""
    hass.states.async_set(_PRESET, " Cozy ", {"options": [" Cozy ", " Cozy"]})
    result, manager = await _reach_selection(hass, flow)

    result = await manager.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "turn_on_selection_invalid_option"}


@pytest.mark.asyncio
async def test_selection_source_matching_a_padded_option_is_accepted(
    hass: HomeAssistant,
) -> None:
    """An option source entity offering "Cozy" can drive a select offering "Cozy "."""
    hass.states.async_set(_PRESET, "Cozy ", {"options": ["Cozy ", "Night"]})
    hass.states.async_set("input_select.theme", "Cozy", {"options": ["Cozy"]})
    result, manager = await _reach_selection(hass, "create")

    result = await manager.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_OPTION: "Night",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.theme",
        },
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_late_entity_id_conflict_returns_to_light_form(
    hass: HomeAssistant,
) -> None:
    """An entity ID taken while the selection step is open sends the user back
    to fix it."""
    hass.states.async_set(
        "select.wled_preset", "Christmas", {"options": ["Christmas", "Warm White"]}
    )
    hass.states.async_set("select.other", "A", {"options": ["A", "B"]})
    light_form = {
        **EMPTY_LIGHT_CREATE_SECTIONS,
        CONF_NAME: "WLED",
        CONF_LIGHTS: ["light.wled_real"],
        CONF_TURN_OFF_TIMEOUT: 300,
        SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        SECTION_ADVANCED: {CONF_ENTITY_ID: "racy"},
    }
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], light_form
    )
    assert result["step_id"] == "light_selection"
    hass.states.async_set("light.racy", "off")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Christmas"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "light"
    assert result["errors"] == {"base": "entity_id_conflict"}
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "WLED"
    assert suggested[SECTION_ADVANCED][CONF_ENTITY_ID] == "racy"

    # The same select entity keeps its fixed/fallback option; a new one starts blank.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**light_form, SECTION_ADVANCED: {CONF_ENTITY_ID: "free"}}
    )
    assert _suggested_values(result["data_schema"]) == {
        CONF_TURN_ON_SELECTION_OPTION: "Christmas"
    }
    hass.states.async_set("light.free", "off")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Christmas"}
    )
    assert result["step_id"] == "light"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **light_form,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.other"]},
            SECTION_ADVANCED: {CONF_ENTITY_ID: "wled"},
        },
    )
    assert _suggested_values(result["data_schema"]) == {}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "B"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "wled"
    assert result["data"][CONF_TURN_ON_SELECTION_OPTION] == "B"


@pytest.mark.asyncio
async def test_light_flow_rejects_invalid_turn_on_fallback(
    hass: HomeAssistant,
) -> None:
    """The required fixed/fallback option must be offered by the select entity."""
    hass.states.async_set(
        "select.wled_preset",
        "Christmas",
        {"options": ["Christmas", "Warm White"]},
    )
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )
    assert result["step_id"] == "light_selection"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Missing"}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "turn_on_selection_invalid_option"}


@pytest.mark.asyncio
async def test_light_flow_stores_turn_on_selection_source(
    hass: HomeAssistant,
) -> None:
    """A compatible option source entity and fixed/fallback option are stored."""
    hass.states.async_set(
        "select.wled_preset", "Warm White", {"options": ["Warm White", "Christmas"]}
    )
    hass.states.async_set(
        "input_select.outdoor_theme",
        "Christmas",
        {"options": ["Christmas", "Game Night"]},
    )
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )
    source_selector = _selector_config(result, CONF_TURN_ON_SELECTION_SOURCE_ENTITY)
    assert source_selector["domain"] == ["input_select", "select"]
    assert source_selector["exclude_entities"] == ["select.wled_preset"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.outdoor_theme",
            CONF_TURN_ON_SELECTION_OPTION: "Warm White",
        },
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == (
        "input_select.outdoor_theme"
    )
    assert result["data"][CONF_TURN_ON_SELECTION_OPTION] == "Warm White"


@pytest.mark.asyncio
async def test_light_flow_rejects_select_entity_as_option_source(
    hass: HomeAssistant,
) -> None:
    """Validation rejects stale/bypassed data naming the select entity as its own
    option source entity."""
    hass.states.async_set(
        "select.wled_preset", "Warm White", {"options": ["Warm White", "Christmas"]}
    )
    errors = _validate_turn_on_selection(
        hass,
        {
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"],
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "select.wled_preset",
            CONF_TURN_ON_SELECTION_OPTION: "Warm White",
        },
    )

    assert errors == {
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
            "turn_on_selection_source_same_as_entity"
        )
    }


@pytest.mark.asyncio
async def test_light_flow_rejects_source_without_matching_options(
    hass: HomeAssistant,
) -> None:
    """An option source entity that can never match the select entity is rejected."""
    hass.states.async_set(
        "select.wled_preset", "Warm White", {"options": ["Warm White", "Christmas"]}
    )
    hass.states.async_set(
        "input_select.outdoor_theme",
        "Game Night",
        {"options": ["Game Night", "Playoffs"]},
    )
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.outdoor_theme",
            CONF_TURN_ON_SELECTION_OPTION: "Warm White",
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
            "turn_on_selection_source_no_matching_options"
        )
    }


@pytest.mark.asyncio
async def test_light_options_can_clear_turn_on_selection(hass: HomeAssistant) -> None:
    """Clearing the select entity disables both fixed and sourced selection."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"],
            CONF_TURN_ON_SELECTION_OPTION: "Christmas",
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert CONF_TURN_ON_SELECTION_ENTITIES not in cfg
    assert CONF_TURN_ON_SELECTION_OPTION not in cfg
    assert CONF_TURN_ON_SELECTION_SOURCE_ENTITY not in cfg


@pytest.mark.asyncio
async def test_light_options_prefill_and_update_turn_on_selection(
    hass: HomeAssistant,
) -> None:
    """Editing offers the select entity's options and keeps the option source entity
    and fixed/fallback option."""
    hass.states.async_set(
        "select.wled_preset",
        "Christmas",
        {"options": ["Christmas", "Warm White"]},
    )
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"],
            CONF_TURN_ON_SELECTION_OPTION: "Christmas",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.seasonal_theme",
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )

    assert result["step_id"] == "light_selection"
    assert _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)["entity_id"] == (
        "select.wled_preset"
    )
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TURN_ON_SELECTION_OPTION] == "Christmas"
    assert suggested[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == (
        "input_select.seasonal_theme"
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.desired_theme",
            CONF_TURN_ON_SELECTION_OPTION: "Warm White",
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert cfg[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == "input_select.desired_theme"
    assert cfg[CONF_TURN_ON_SELECTION_OPTION] == "Warm White"


@pytest.mark.asyncio
async def test_light_options_selection_not_prefilled_after_select_entity_change(
    hass: HomeAssistant,
) -> None:
    """A new select entity starts blank rather than inheriting the old one's values."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"],
            CONF_TURN_ON_SELECTION_OPTION: "Christmas",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.seasonal_theme",
        },
    )
    await setup_entries(hass, light)

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            # Unavailable, so any fixed/fallback option would be accepted as is.
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.other"]},
        },
    )
    assert result["step_id"] == "light_selection"
    assert _suggested_values(result["data_schema"]) == {}


_STRIP = ["select.wled_preset", "select.wled_playlist"]


def _strip_selects(hass: HomeAssistant, playlist: str = "offered") -> None:
    """A strip's preset select, and its playlist select in the given condition."""
    hass.states.async_set(
        "select.wled_preset", "Warm White", {"options": ["Warm White", "Christmas"]}
    )
    if playlist == "offered":
        hass.states.async_set(
            "select.wled_playlist", "unknown", {"options": ["Party", "Christmas"]}
        )
    elif playlist == "none":
        # A strip with no playlists: unavailable, offering nothing.
        hass.states.async_set("select.wled_playlist", "unavailable", {"options": []})


async def _create_strip_selection(
    hass: HomeAssistant, entities: list[str] | None = None
) -> dict:
    """Advance the create flow to the turn-on selection step for the strip."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: entities or _STRIP},
        },
    )
    assert result["step_id"] == "light_selection"
    return result


@pytest.mark.asyncio
async def test_light_flow_lists_the_options_of_every_select_entity(
    hass: HomeAssistant,
) -> None:
    """Two select entities give one picker: each option once, in list order."""
    _strip_selects(hass)
    result = await _create_strip_selection(hass)

    option_selector = _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)
    assert option_selector["options"] == ["Warm White", "Christmas", "Party"]
    assert option_selector["custom_value"] is False
    source_selector = _selector_config(result, CONF_TURN_ON_SELECTION_SOURCE_ENTITY)
    assert source_selector["exclude_entities"] == _STRIP
    assert result["description_placeholders"] == {
        "entity_id": "select.wled_preset, select.wled_playlist"
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Party"}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TURN_ON_SELECTION_ENTITIES] == _STRIP
    assert result["data"][CONF_TURN_ON_SELECTION_OPTION] == "Party"


@pytest.mark.asyncio
async def test_light_flow_select_offering_nothing_keeps_the_picker(
    hass: HomeAssistant,
) -> None:
    """An unavailable playlist select still lists its (no) options, so the
    picker offers the presets and takes no typed value."""
    _strip_selects(hass, playlist="none")
    result = await _create_strip_selection(hass)

    option_selector = _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)
    assert option_selector["options"] == ["Warm White", "Christmas"]
    assert option_selector["custom_value"] is False
    assert _validate_turn_on_selection(
        hass,
        {
            CONF_TURN_ON_SELECTION_ENTITIES: _STRIP,
            CONF_TURN_ON_SELECTION_OPTION: "Party",
        },
    ) == {"base": "turn_on_selection_invalid_option"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("typed", "stored"),
    [("Not Listed", "Not Listed"), ("  Christmas  ", "Christmas")],
    ids=["unverifiable", "offered"],
)
async def test_light_flow_select_with_unreadable_options_takes_a_typed_option(
    hass: HomeAssistant, typed: str, stored: str
) -> None:
    """A select entity that is missing can't be checked: a typed option is
    stored as typed, unless another listed entity offers it."""
    _strip_selects(hass, playlist="missing")
    result = await _create_strip_selection(hass)

    option_selector = _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)
    assert option_selector["options"] == ["Warm White", "Christmas"]
    assert option_selector["custom_value"] is True

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: typed}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TURN_ON_SELECTION_OPTION] == stored


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source_options", "errors"),
    [
        (["Party", "Playoffs"], None),
        (
            ["Game Night", "Playoffs"],
            {
                CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
                    "turn_on_selection_source_no_matching_options"
                )
            },
        ),
    ],
    ids=["second entity matches", "none matches"],
)
async def test_light_flow_source_must_share_an_option_with_a_select_entity(
    hass: HomeAssistant, source_options: list[str], errors: dict | None
) -> None:
    """One option in common with any listed entity is enough."""
    _strip_selects(hass)
    hass.states.async_set(
        "input_select.outdoor_theme", source_options[0], {"options": source_options}
    )
    result = await _create_strip_selection(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.outdoor_theme",
            CONF_TURN_ON_SELECTION_OPTION: "Warm White",
        },
    )

    if errors:
        assert result["type"] == FlowResultType.FORM
        assert result["errors"] == errors
    else:
        assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_rejects_any_listed_select_entity_as_option_source(
    hass: HomeAssistant,
) -> None:
    _strip_selects(hass)
    errors = _validate_turn_on_selection(
        hass,
        {
            CONF_TURN_ON_SELECTION_ENTITIES: _STRIP,
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "select.wled_playlist",
            CONF_TURN_ON_SELECTION_OPTION: "Warm White",
        },
    )

    assert errors == {
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
            "turn_on_selection_source_same_as_entity"
        )
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entities", "kept"),
    [
        (["select.wled_preset", "select.wled_playlist"], True),
        (["select.wled_playlist", "select.wled_preset"], True),
        (["select.wled_playlist"], False),
    ],
    ids=["one added", "one added first", "replaced"],
)
async def test_light_options_selection_is_kept_while_its_select_entities_stay_listed(
    hass: HomeAssistant, entities: list[str], kept: bool
) -> None:
    """Adding the playlist select keeps the option and the option source entity;
    dropping the select entity they were picked for starts blank."""
    _strip_selects(hass)
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"],
            CONF_TURN_ON_SELECTION_OPTION: "Christmas",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.seasonal_theme",
        },
    )
    await setup_entries(hass, light)

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: entities},
        },
    )

    assert result["step_id"] == "light_selection"
    assert _suggested_values(result["data_schema"]) == (
        {
            CONF_TURN_ON_SELECTION_OPTION: "Christmas",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.seasonal_theme",
        }
        if kept
        else {}
    )


@pytest.mark.asyncio
async def test_scheduled_light_lists_select_entities_for_each_settings_set(
    hass: HomeAssistant,
) -> None:
    """Each settings set takes its own list, and its step the combined picker."""
    await _setup_night_schedule(hass)
    _strip_selects(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: _STRIP},
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    assert _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)["options"] == [
        "Warm White",
        "Christmas",
        "Party",
    ]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Party"}
    )
    assert result["step_id"] == "scheduled_light_inside"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {
                CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_playlist"]
            },
        },
    )
    assert result["step_id"] == "scheduled_light_selection"
    assert _selector_config(result, CONF_TURN_ON_SELECTION_OPTION)["entity_id"] == (
        "select.wled_playlist"
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Christmas"}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    outside = result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert outside[CONF_TURN_ON_SELECTION_ENTITIES] == _STRIP
    assert outside[CONF_TURN_ON_SELECTION_OPTION] == "Party"
    inside = result["data"][CONF_INSIDE_SCHEDULE_SETTINGS]
    assert inside[CONF_TURN_ON_SELECTION_ENTITIES] == ["select.wled_playlist"]
    assert inside[CONF_TURN_ON_SELECTION_OPTION] == "Christmas"


@pytest.mark.asyncio
async def test_light_flow_stores_effect_warn_options(hass: HomeAssistant) -> None:
    """Off warning sequence fields round-trip through the create flow."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_BRIGHTNESS: 0,
                CONF_WARN_DURATION: 20,
                CONF_WARN_BRIGHTNESS: 50,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_EFFECT_DURATION] == 10
    assert data[CONF_EFFECT_BRIGHTNESS] == 0
    assert data[CONF_WARN_DURATION] == 20
    assert data[CONF_WARN_BRIGHTNESS] == 50


@pytest.mark.asyncio
async def test_light_options_can_clear_warn_brightness(hass: HomeAssistant) -> None:
    """warn_brightness is optional: omitting it in options removes the override
    (falling back to keeping the current brightness) while the timeouts persist."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_WARN_DURATION: 20,
            CONF_WARN_BRIGHTNESS: 50,
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_WARNING: {
                CONF_WARN_DURATION: 20,
                # warn_brightness intentionally omitted; the user cleared it.
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert cfg[CONF_WARN_DURATION] == 20
    assert CONF_WARN_BRIGHTNESS not in cfg


@pytest.mark.asyncio
async def test_light_flow_stores_transitions(hass: HomeAssistant) -> None:
    """All four transition fields round-trip through the create flow."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {
                CONF_AUTO_ON_TRANSITION: 2,
                CONF_AUTO_OFF_TRANSITION: 3.5,
            },
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_TRANSITION: 1,
                CONF_WARN_DURATION: 20,
                CONF_WARN_TRANSITION: 20,  # equal to the timeout is allowed
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_AUTO_ON_TRANSITION] == 2
    assert data[CONF_AUTO_OFF_TRANSITION] == 3.5
    assert data[CONF_EFFECT_TRANSITION] == 1
    assert data[CONF_WARN_TRANSITION] == 20


@pytest.mark.asyncio
async def test_light_flow_rejects_stage_transition_above_duration(
    hass: HomeAssistant,
) -> None:
    """A stage transition longer than its stage duration is rejected, including
    a transition on a disabled (duration 0) stage."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_TRANSITION: 11,
                # warn disabled, so any warn transition is invalid too
                CONF_WARN_DURATION: 0,
                CONF_WARN_TRANSITION: 5,
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    # The fields sit inside a collapsed section, so the first violation is
    # reported as a base error.
    assert result["errors"] == {"base": "effect_transition_too_long"}

    # Fixing both fields lets the entry be created.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_TRANSITION: 10,
                CONF_WARN_DURATION: 0,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_stores_colors(hass: HomeAssistant) -> None:
    """The auto-on and stage color fields round-trip through the create flow."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_AUTO_ON_COLOR_TEMP: 3000},
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_BRIGHTNESS: 50,
                CONF_EFFECT_COLOR_TEMP: 2200,
                CONF_WARN_DURATION: 20,
                CONF_WARN_RGB_COLOR: [255, 0, 0],
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_AUTO_ON_COLOR_TEMP] == 3000
    assert data[CONF_EFFECT_COLOR_TEMP] == 2200
    assert data[CONF_WARN_RGB_COLOR] == [255, 0, 0]


def _colored_light_entry() -> MockConfigEntry:
    """A regular Virtual Light entry with a color stored in every color pair."""
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            CONF_AUTO_ON_COLOR_TEMP: 3000,
            CONF_EFFECT_DURATION: 10,
            CONF_EFFECT_BRIGHTNESS: 50,
            CONF_EFFECT_RGB_COLOR: [0, 0, 255],
            CONF_WARN_DURATION: 20,
            CONF_WARN_RGB_COLOR: [255, 0, 0],
        },
    )


@pytest.mark.asyncio
async def test_light_options_clears_set_colors(hass: HomeAssistant) -> None:
    """The Color mode field's "None" removes colors that were already set; the bare
    color selectors can't be cleared once they have a value."""
    entry = _colored_light_entry()
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_AUTO_ON_COLOR_MODE: COLOR_MODE_NONE},
            SECTION_WARNING: {
                CONF_EFFECT_COLOR_MODE: COLOR_MODE_NONE,
                CONF_WARN_COLOR_MODE: COLOR_MODE_NONE,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    for key in (
        CONF_AUTO_ON_COLOR_TEMP,
        CONF_AUTO_ON_RGB_COLOR,
        CONF_EFFECT_COLOR_TEMP,
        CONF_EFFECT_RGB_COLOR,
        CONF_WARN_COLOR_TEMP,
        CONF_WARN_RGB_COLOR,
        CONF_AUTO_ON_COLOR_MODE,
        CONF_EFFECT_COLOR_MODE,
        CONF_WARN_COLOR_MODE,
    ):
        assert key not in result["data"]


@pytest.mark.asyncio
async def test_light_options_prefills_the_set_color_modes(
    hass: HomeAssistant,
) -> None:
    """Each Color mode field suggests whichever of its pair is stored."""
    entry = _colored_light_entry()
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    suggested = _suggested_values(result["data_schema"])
    behavior = suggested[SECTION_BEHAVIOR]
    assert behavior[CONF_AUTO_ON_COLOR_MODE] == COLOR_MODE_TEMP
    assert behavior[CONF_AUTO_ON_COLOR_TEMP] == 3000
    warning = suggested[SECTION_WARNING]
    assert warning[CONF_EFFECT_COLOR_MODE] == COLOR_MODE_RGB
    assert warning[CONF_WARN_COLOR_MODE] == COLOR_MODE_RGB


@pytest.mark.asyncio
async def test_light_options_leaves_color_modes_without_a_stored_color_blank(
    hass: HomeAssistant,
) -> None:
    """A pair with no stored color suggests no mode: a prefilled "none" would
    silently discard a color that is set beside the untouched field."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    suggested = _suggested_values(result["data_schema"])
    assert CONF_AUTO_ON_COLOR_MODE not in suggested.get(SECTION_BEHAVIOR, {})
    assert CONF_EFFECT_COLOR_MODE not in suggested.get(SECTION_WARNING, {})
    assert CONF_WARN_COLOR_MODE not in suggested.get(SECTION_WARNING, {})


@pytest.mark.asyncio
async def test_light_options_color_mode_picks_one_of_a_pair(
    hass: HomeAssistant,
) -> None:
    """A submitted mode keeps only the color it names; the other half of the
    pair (a stale prefill, or a fresh but unselected swatch) is dropped."""
    entry = _colored_light_entry()
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {
                CONF_AUTO_ON_COLOR_MODE: COLOR_MODE_RGB,
                CONF_AUTO_ON_COLOR_TEMP: 3000,
                CONF_AUTO_ON_RGB_COLOR: [0, 255, 0],
            },
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_BRIGHTNESS: 50,
                CONF_EFFECT_COLOR_MODE: COLOR_MODE_TEMP,
                CONF_EFFECT_COLOR_TEMP: 2200,
                CONF_EFFECT_RGB_COLOR: [0, 0, 255],
                CONF_WARN_DURATION: 20,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_AUTO_ON_RGB_COLOR] == [0, 255, 0]
    assert CONF_AUTO_ON_COLOR_TEMP not in data
    assert data[CONF_EFFECT_COLOR_TEMP] == 2200
    assert CONF_EFFECT_RGB_COLOR not in data


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("behavior_section", "warning_section", "expected_error"),
    [
        (
            {
                CONF_AUTO_ON_COLOR_TEMP: 3000,
                CONF_AUTO_ON_RGB_COLOR: [255, 0, 0],
            },
            {},
            "auto_on_color_conflict",
        ),
        (
            {},
            {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_BRIGHTNESS: 50,
                CONF_EFFECT_COLOR_TEMP: 2200,
                CONF_EFFECT_RGB_COLOR: [255, 0, 0],
            },
            "effect_color_conflict",
        ),
        (
            {},
            {
                CONF_WARN_DURATION: 20,
                CONF_WARN_COLOR_TEMP: 2200,
                CONF_WARN_RGB_COLOR: [255, 0, 0],
            },
            "warn_color_conflict",
        ),
    ],
    ids=["auto_on", "effect", "warn"],
)
async def test_light_flow_rejects_color_conflicts(
    hass: HomeAssistant,
    behavior_section: dict,
    warning_section: dict,
    expected_error: str,
) -> None:
    """A turn-on can only carry one color: with no Color mode field submitted to
    arbitrate, a color temperature and RGB color together are rejected."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: behavior_section,
            SECTION_WARNING: warning_section,
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": expected_error}


@pytest.mark.asyncio
async def test_light_flow_rejects_effect_color_without_brightness(
    hass: HomeAssistant,
) -> None:
    """An effect color with effect_brightness 0 (blink fully off) is rejected:
    there would be no lit stage to show the color on."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {
                CONF_EFFECT_DURATION: 10,
                CONF_EFFECT_BRIGHTNESS: 0,
                CONF_EFFECT_RGB_COLOR: [255, 0, 0],
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "effect_color_requires_brightness"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("warning_section", "expected_error"),
    [
        (
            {
                CONF_EFFECT_BRIGHTNESS: 30,
                CONF_EFFECT_RGB_COLOR: [255, 0, 0],
            },
            "effect_color_requires_duration",
        ),
        ({CONF_WARN_BRIGHTNESS: 50}, "warn_values_require_duration"),
        ({CONF_WARN_RGB_COLOR: [255, 0, 0]}, "warn_values_require_duration"),
    ],
    ids=["effect_color", "warn_brightness", "warn_color"],
)
async def test_light_flow_rejects_stage_values_on_disabled_stage(
    hass: HomeAssistant, warning_section: dict, expected_error: str
) -> None:
    """A stage brightness/color with the stage's duration at 0 is rejected
    rather than silently ignored, mirroring the stage-transition rule."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: warning_section,
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": expected_error}


@pytest.mark.asyncio
async def test_light_flow_stores_door_and_false_off_delay(
    hass: HomeAssistant,
) -> None:
    """The door fields and the false-detection off delay round-trip through
    the create flow (they were previously only ever set on hand-built
    entries)."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Pantry",
            CONF_LIGHTS: ["light.pantry_real"],
            CONF_TURN_OFF_TIMEOUT: 120,
            SECTION_SENSORS: {
                CONF_DOOR_SENSOR: "binary_sensor.pantry_door",
                CONF_DOOR_MODE: DOOR_MODE_OPEN_CLOSE,
            },
            SECTION_BEHAVIOR: {CONF_FALSE_OFF_DELAY: 30},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    data = result["data"]
    assert data[CONF_DOOR_SENSOR] == "binary_sensor.pantry_door"
    assert data[CONF_DOOR_MODE] == DOOR_MODE_OPEN_CLOSE
    assert data[CONF_FALSE_OFF_DELAY] == 30

    # The created entity honors the door reference end-to-end.
    await settle(hass)
    hass.states.async_set("light.pantry_real", "off")
    hass.states.async_set("binary_sensor.pantry_door", "on")
    await settle(hass)
    assert hass.states.get("light.pantry").state == "on"


@pytest.mark.asyncio
async def test_light_flow_stores_occupancy_turn_on(hass: HomeAssistant) -> None:
    """The occupancy turn-on defaults to MoLight and round-trips its choice."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    sensors = result["data_schema"].schema[SECTION_SENSORS].schema.schema
    default = next(k for k in sensors if k == CONF_OCCUPANCY_TURN_ON).default()
    assert default == OCCUPANCY_TURN_ON_MOLIGHT

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Laundry",
            CONF_LIGHTS: ["light.laundry_real"],
            SECTION_SENSORS: {
                CONF_OCCUPANCY_SENSOR: "binary_sensor.laundry_occupancy",
                CONF_OCCUPANCY_TURN_ON: OCCUPANCY_TURN_ON_OWN_SYSTEM,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OCCUPANCY_TURN_ON] == OCCUPANCY_TURN_ON_OWN_SYSTEM


@pytest.mark.asyncio
async def test_light_options_can_clear_door_sensor(hass: HomeAssistant) -> None:
    """Removing the door reference in options clears it (replace, not merge)."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Pantry",
            CONF_LIGHTS: ["light.pantry_real"],
            CONF_TURN_OFF_TIMEOUT: 120,
            CONF_DOOR_SENSOR: "binary_sensor.pantry_door",
            CONF_DOOR_MODE: DOOR_MODE_OPEN_CLOSE,
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Pantry",
            CONF_LIGHTS: ["light.pantry_real"],
            CONF_TURN_OFF_TIMEOUT: 120,
            # Door sensor intentionally omitted; the user cleared it.
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert CONF_DOOR_SENSOR not in entry_settings(light)


@pytest.mark.asyncio
async def test_light_options_validate_and_clear_transitions(
    hass: HomeAssistant,
) -> None:
    """The options flow enforces transition <= stage duration, and omitting a
    previously set transition clears it."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_WARN_DURATION: 20,
            CONF_WARN_TRANSITION: 5,
            CONF_AUTO_ON_TRANSITION: 2,
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_WARNING: {
                CONF_WARN_DURATION: 20,
                CONF_WARN_TRANSITION: 21,  # > warn_duration
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "warn_transition_too_long"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_WARNING: {CONF_WARN_DURATION: 20},
            SECTION_BEHAVIOR: {CONF_AUTO_OFF_TRANSITION: 4},
            # warn and auto-on transitions intentionally omitted; cleared.
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert cfg[CONF_AUTO_OFF_TRANSITION] == 4
    assert CONF_WARN_TRANSITION not in cfg
    assert CONF_AUTO_ON_TRANSITION not in cfg


@pytest.mark.asyncio
async def test_light_flow_error_keeps_submitted_values(hass: HomeAssistant) -> None:
    """A rejected create submission comes back prefilled, not reset to defaults."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 90,
            SECTION_WARNING: {
                CONF_WARN_DURATION: 20,
                CONF_WARN_TRANSITION: 21,  # > warn_duration
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "warn_transition_too_long"}

    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "Hall Light"
    assert suggested[CONF_LIGHTS] == ["light.hall"]
    assert suggested[CONF_TURN_OFF_TIMEOUT] == 90
    assert suggested[SECTION_WARNING][CONF_WARN_DURATION] == 20
    assert suggested[SECTION_WARNING][CONF_WARN_TRANSITION] == 21


@pytest.mark.asyncio
async def test_light_options_error_keeps_submitted_values(
    hass: HomeAssistant,
) -> None:
    """A rejected options submission comes back as typed, not the entry settings."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light Renamed",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 90,
            SECTION_WARNING: {
                CONF_WARN_DURATION: 20,
                CONF_WARN_TRANSITION: 21,  # > warn_duration
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "warn_transition_too_long"}

    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_NAME] == "Hall Light Renamed"
    assert suggested[CONF_TURN_OFF_TIMEOUT] == 90
    assert suggested[SECTION_WARNING][CONF_WARN_TRANSITION] == 21


@pytest.mark.asyncio
async def test_light_flow_rejects_timeout_below_occupancy_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A turn-off timeout below the referenced sensor's occupancy timeout is
    rejected."""
    # Occupancy sensor with a 30s occupancy timeout (fixture) must be set up so its
    # entity exists in the registry.
    occupancy_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(occupancy_entry.entry_id)
    await hass.async_block_till_done()

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 20,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}

    # A timeout >= 30s is accepted.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


async def _reach_light_form(hass: HomeAssistant) -> dict:
    """Open the create flow's Virtual Light form."""
    result = await _start_create(hass)
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )


@pytest.mark.asyncio
async def test_light_form_suggests_the_default_timeout_for_a_new_light(
    hass: HomeAssistant,
) -> None:
    """A new light starts at 300 s, as a suggestion the user can clear."""
    result = await _reach_light_form(hass)
    assert _suggested_values(result["data_schema"])[CONF_TURN_OFF_TIMEOUT] == 300


@pytest.mark.asyncio
async def test_light_flow_saves_a_blank_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A cleared timeout is stored as a blank one, also with an occupancy sensor
    whose occupancy timeout a timeout that is set would have to match."""
    await setup_entries(hass, occupancy_entry)
    result = await _reach_light_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert CONF_TURN_OFF_TIMEOUT in result["data"]
    assert result["data"][CONF_TURN_OFF_TIMEOUT] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("stage_key", [CONF_EFFECT_DURATION, CONF_WARN_DURATION])
async def test_light_flow_rejects_a_blank_timeout_with_an_effect_or_warn_stage(
    hass: HomeAssistant, stage_key: str
) -> None:
    """No timer means no automatic turn-off to warn of."""
    result = await _reach_light_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_WARNING: {stage_key: 10},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_blank_warning"}
    # The re-shown form keeps the timeout blank rather than suggesting 300.
    assert _suggested_values(result["data_schema"]).get(CONF_TURN_OFF_TIMEOUT) is None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_WARNING: {stage_key: 0},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_options_clears_the_timeout(hass: HomeAssistant) -> None:
    """Clearing the timeout on edit saves a blank one, and the form shows it blank."""
    entry = _light_entry("Hall Light", "hall_light")
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert _suggested_values(result["data_schema"])[CONF_TURN_OFF_TIMEOUT] == 60
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall_light_real"],
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cfg = entry_settings(entry)
    assert CONF_TURN_OFF_TIMEOUT in cfg
    assert cfg[CONF_TURN_OFF_TIMEOUT] is None

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert _suggested_values(result["data_schema"]).get(CONF_TURN_OFF_TIMEOUT) is None


@pytest.mark.asyncio
async def test_light_options_selection_step_keeps_a_blank_timeout(
    hass: HomeAssistant,
) -> None:
    """The turn-on selection step saves the blank timeout from the step before."""
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    entry = _light_entry("Hall", "hall")
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
        },
    )
    assert result["step_id"] == "light_selection"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cfg = entry_settings(entry)
    assert CONF_TURN_OFF_TIMEOUT in cfg
    assert cfg[CONF_TURN_OFF_TIMEOUT] is None
    assert cfg[CONF_TURN_ON_SELECTION_OPTION] == "Cozy"


@pytest.mark.asyncio
async def test_light_options_final_page_accepts_a_blank_timeout_raised_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A sensor's occupancy timeout raised behind an open form puts no ceiling on a
    light with no timer: the save goes through."""
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, occupancy_entry, hall)

    result = await hass.config_entries.options.async_init(hall.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
        },
    )
    assert result["step_id"] == "light_selection"
    await _raise_occupancy_timeout(hass, occupancy_entry, 120)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cfg = entry_settings(hall)
    assert cfg[CONF_OCCUPANCY_SENSOR] == "binary_sensor.test_occupancy"
    assert cfg[CONF_TURN_OFF_TIMEOUT] is None


@pytest.mark.asyncio
async def test_occupancy_options_ignore_a_blank_timeout_light(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A light with no timer puts no ceiling on its sensor's occupancy timeout."""
    light = _light_entry(
        "Hall Light",
        "hall_light",
        timeout=None,
        occupancy_sensor="binary_sensor.test_occupancy",
    )
    await setup_entries(hass, occupancy_entry, light)

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 3600,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_assign_occupancy_keeps_a_blank_timeout_light(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Sensor assignment never skips a light with no timer for a short timeout."""
    light = _light_entry("Closet", "closet", timeout=None)
    await setup_entries(hass, occupancy_entry, light)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.closet"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    await hass.async_block_till_done()
    assert (
        entry_settings(light)[CONF_OCCUPANCY_SENSOR] == "binary_sensor.test_occupancy"
    )


@pytest.mark.asyncio
async def test_scheduled_light_saves_a_blank_timeout_per_settings_set(
    hass: HomeAssistant,
) -> None:
    """Each settings set keeps its own blank, and a blank inside form starts blank
    when it copies a blank outside one."""
    await _setup_night_schedule(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert _suggested_values(result["data_schema"])[CONF_TURN_OFF_TIMEOUT] == 300

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], dict(EMPTY_LIGHT_SECTIONS)
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert _suggested_values(result["data_schema"]).get(CONF_TURN_OFF_TIMEOUT) is None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    outside = result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert CONF_TURN_OFF_TIMEOUT in outside
    assert outside[CONF_TURN_OFF_TIMEOUT] is None
    assert result["data"][CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 60


@pytest.mark.asyncio
async def test_occupancy_options_reject_timeout_above_turn_off_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Raising an occupancy timeout past the timeout of a light that references it
    is rejected."""
    occupancy_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(occupancy_entry.entry_id)
    await hass.async_block_till_done()

    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy",
        },
    )
    light.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    assert result["type"] == FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 120,  # > the light's 60s timeout
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_OCCUPANCY_TIMEOUT: "occupancy_timeout_too_long"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 60,  # equal to the light's 60s fits
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_occupancy_options_reject_molight_source_from_stale_form(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Options re-check a MoLight source created after the form was opened."""
    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    assert _selector_config(result, CONF_OCCUPANCY_SOURCE)["exclude_entities"] == [
        "binary_sensor.test_occupancy"
    ]

    other = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Other Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.other_motion",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    await setup_entries(hass, other)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.other_occupancy",
            CONF_OCCUPANCY_TIMEOUT: 30,
            SECTION_ADVANCED: {},
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_OCCUPANCY_SOURCE: "occupancy_source_molight"}


@pytest.mark.asyncio
async def test_occupancy_source_pickers_narrow_to_occupancy_device_classes(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Both the create and options source pickers narrow to occupancy-ish
    device classes, so a door/contact sensor is never offered as a source."""
    device_classes = ["occupancy", "motion", "presence"]

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY}
    )
    assert _selector_config(result, CONF_OCCUPANCY_SOURCE)["device_class"] == (
        device_classes
    )

    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    assert _selector_config(result, CONF_OCCUPANCY_SOURCE)["device_class"] == (
        device_classes
    )


@pytest.mark.asyncio
async def test_light_flow_validates_combined_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A combined sensor's effective occupancy timeout is its largest constituent's."""
    occupancy2 = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Test Occupancy 2",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_2",
            CONF_OCCUPANCY_TIMEOUT: 45,
        },
    )
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined Occupancy",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.test_occupancy_2"],
        },
    )
    for entry in (occupancy_entry, occupancy2, combined):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )

    # 40s beats the 30s trigger but not the 45s maintain constituent.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 40,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {
                CONF_OCCUPANCY_SENSOR: "binary_sensor.combined_occupancy"
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 45,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {
                CONF_OCCUPANCY_SENSOR: "binary_sensor.combined_occupancy"
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_survives_cyclic_combined_sensors(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Combined sensors referencing each other must not hang timeout resolution.

    The options flow's entity picker lets combined sensors include other
    combined sensors, so a cycle is reachable; resolving the effective
    timeout must skip the back-reference and still find the Virtual Occupancy
    Sensor constituent's timeout (30s from the fixture).
    """
    combined_a = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined A",
            CONF_TRIGGER_SENSORS: [
                "binary_sensor.test_occupancy",
                "binary_sensor.combined_b",
            ],
        },
    )
    combined_b = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined B",
            CONF_TRIGGER_SENSORS: ["binary_sensor.combined_a"],
        },
    )
    for entry in (occupancy_entry, combined_a, combined_b):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )

    # The 30s Virtual Occupancy Sensor constituent is still found through the cycle.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 20,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.combined_a"},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.combined_a"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_options_can_clear_occupancy_reference(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Omitting an optional reference in the options flow actually removes it."""
    occupancy_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(occupancy_entry.entry_id)
    await hass.async_block_till_done()

    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy",
        },
    )
    light.add_to_hass(hass)
    await hass.config_entries.async_setup(light.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            # occupancy_sensor intentionally omitted; the user cleared it.
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert CONF_OCCUPANCY_SENSOR not in entry_settings(light)


@pytest.mark.asyncio
async def test_schedule_options_round_trip(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Editing a time-only schedule stores the submitted edge dicts."""
    schedule_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(schedule_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(schedule_entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    result = await _choose_time_schedule_options(hass, result)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Schedule",
            "start": {"time": "20:00:00", "sun": "sunset", "combine": "latest"},
            "end": {"time": "06:00:00"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry_settings(schedule_entry)[CONF_TIME_WINDOWS] == [
        {
            "start": {"time": "20:00:00", "sun": "sunset", "combine": "latest"},
            "end": {"time": "06:00:00"},
        }
    ]


@pytest.mark.asyncio
async def test_schedule_options_prefill_dict_edges(hass: HomeAssistant) -> None:
    """The options form prefills a stored dict-edge window as-is."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Modern Schedule",
            CONF_TIME_WINDOWS: [
                {
                    "start": {"time": "20:00", "sun": "sunset", "combine": "latest"},
                    "end": {"time": "06:00"},
                }
            ],
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    result = await _choose_time_schedule_options(hass, result)

    suggested = _suggested_values(result["data_schema"])
    assert suggested["start"] == {
        "time": "20:00",
        "sun": "sunset",
        "combine": "latest",
    }
    assert suggested["end"] == {"time": "06:00"}


@pytest.mark.asyncio
async def test_config_flow_virtual_light_requires_lights(hass: HomeAssistant) -> None:
    """Virtual light config flow rejects an empty lights list."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Empty Light",
            CONF_LIGHTS: [],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert "lights" in result["errors"]


@pytest.mark.asyncio
async def test_discover_occupancy_filters_and_creates(hass: HomeAssistant) -> None:
    """Discovery lists occupancy sensors, skips wrapped/wrong-class, bulk-creates."""
    hass.states.async_set(
        "binary_sensor.kitchen_motion",
        "off",
        {"device_class": "occupancy", "friendly_name": "Kitchen Motion"},
    )
    hass.states.async_set(
        "binary_sensor.hall_motion",
        "off",
        {"device_class": "occupancy", "friendly_name": "Hall Motion"},
    )
    # 'motion' and 'presence' are also treated as occupancy candidates.
    hass.states.async_set(
        "binary_sensor.porch_pir",
        "off",
        {"device_class": "motion", "friendly_name": "Porch PIR"},
    )
    hass.states.async_set(
        "binary_sensor.study_presence",
        "off",
        {"device_class": "presence", "friendly_name": "Study Presence"},
    )
    # Wrong device_class: must not be offered.
    hass.states.async_set("binary_sensor.front_door", "off", {"device_class": "door"})
    # Kitchen is already wrapped by an existing MoLight entry: must be hidden.
    existing = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Kitchen Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.kitchen_motion",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    existing.add_to_hass(hass)

    result = await _reach_discovery_select(hass, "discover_occupancy")
    assert result["type"] == FlowResultType.FORM
    assert _offered_candidates(result) == {
        "binary_sensor.hall_motion",
        "binary_sensor.porch_pir",
        "binary_sensor.study_presence",
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SELECTED_ENTITIES: ["binary_sensor.hall_motion"]},
    )
    # Selecting advances to the editable-defaults step; submitting it unchanged
    # keeps the defaults.
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_occupancy_defaults"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SECTION_ADVANCED: {}}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "discovery_done"
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_OCCUPANCY_SOURCE) == "binary_sensor.hall_motion"
    ]
    assert len(created) == 1
    # Defaults applied.
    assert created[0].data[CONF_OCCUPANCY_TIMEOUT] == 120
    assert created[0].title == "Hall Motion"


@pytest.mark.asyncio
async def test_discover_affix_targets_name(
    hass: HomeAssistant,
) -> None:
    """Target=name wraps each discovered entity's name verbatim, no entity_id."""
    hass.states.async_set(
        "binary_sensor.hall_motion",
        "off",
        {"device_class": "occupancy", "friendly_name": "Hall Motion"},
    )

    result = await _reach_discovery_select(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SELECTED_ENTITIES: ["binary_sensor.hall_motion"],
            CONF_AFFIX_PREFIX: "Auto ",
            CONF_AFFIX_SUFFIX: " (occ)",
            CONF_AFFIX_TARGET: AFFIX_TARGET_NAME,
        },
    )
    assert result["type"] == FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SECTION_ADVANCED: {}}
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_OCCUPANCY_SOURCE) == "binary_sensor.hall_motion"
    ]
    assert len(created) == 1
    assert created[0].title == "Auto Hall Motion (occ)"
    assert created[0].data[CONF_NAME] == "Auto Hall Motion (occ)"
    # Name target never pins an explicit entity_id.
    assert CONF_ENTITY_ID not in created[0].data


@pytest.mark.asyncio
async def test_discover_affix_targets_entity_id(
    hass: HomeAssistant,
) -> None:
    """Target=entity_id leaves the name, pins the affixed entity ID, and it
    registers."""
    hass.states.async_set(
        "binary_sensor.hall_motion",
        "off",
        {"device_class": "occupancy", "friendly_name": "Hall Motion"},
    )

    result = await _reach_discovery_select(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SELECTED_ENTITIES: ["binary_sensor.hall_motion"],
            CONF_AFFIX_SUFFIX: " virtual",
            CONF_AFFIX_TARGET: AFFIX_TARGET_ENTITY_ID,
        },
    )
    assert result["type"] == FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SECTION_ADVANCED: {}}
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_OCCUPANCY_SOURCE) == "binary_sensor.hall_motion"
    ]
    assert len(created) == 1
    # Name is untouched; only the entity_id carries the affix.
    assert created[0].data[CONF_NAME] == "Hall Motion"
    assert created[0].data[CONF_ENTITY_ID] == "Hall Motion virtual"

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, created[0].entry_id
    )
    assert entity_id == "binary_sensor.hall_motion_virtual"


@pytest.mark.asyncio
async def test_discover_illuminance_creates_with_defaults(
    hass: HomeAssistant,
) -> None:
    """Illuminance discovery wraps lux sensors with default threshold."""
    hass.states.async_set(
        "sensor.office_lux",
        "42",
        {"device_class": "illuminance", "friendly_name": "Office Lux"},
    )
    # Wrong device_class.
    hass.states.async_set("sensor.office_temp", "21", {"device_class": "temperature"})

    result = await _reach_discovery_select(hass, "discover_illuminance")
    assert _offered_candidates(result) == {"sensor.office_lux"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SELECTED_ENTITIES: ["sensor.office_lux"]},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_illuminance_defaults"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_ILLUMINANCE_SOURCE) == "sensor.office_lux"
    ]
    assert len(created) == 1
    assert created[0].data[CONF_ENTITY_TYPE] == ENTITY_TYPE_ILLUMINANCE
    assert created[0].data[CONF_ILLUMINANCE_THRESHOLD] == 10.0


@pytest.mark.asyncio
async def test_discover_illuminance_rejects_hysteresis_at_threshold(
    hass: HomeAssistant,
) -> None:
    """Discovery defaults enforce the same hysteresis < threshold rule."""
    hass.states.async_set("sensor.office_lux", "42", {"device_class": "illuminance"})
    result = await _reach_discovery_select(hass, "discover_illuminance")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["sensor.office_lux"]}
    )
    submitted = {CONF_ILLUMINANCE_THRESHOLD: 10.0, CONF_ILLUMINANCE_HYSTERESIS: 10.0}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], submitted
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_illuminance_defaults"
    assert result["errors"] == {CONF_ILLUMINANCE_HYSTERESIS: "hysteresis_too_large"}
    assert _suggested_values(result["data_schema"]) == submitted
    assert not hass.config_entries.async_entries(DOMAIN)


@pytest.mark.asyncio
async def test_discover_light_creates_with_defaults(hass: HomeAssistant) -> None:
    """Light discovery wraps real lights (stored as a single-item list)."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    # Already wrapped by an existing virtual light: must be hidden.
    existing = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Ceiling",
            CONF_LIGHTS: ["light.ceiling"],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    existing.add_to_hass(hass)
    hass.states.async_set("light.ceiling", "off", {"friendly_name": "Ceiling"})

    result = await _reach_discovery_select(hass, "discover_light")
    assert _offered_candidates(result) == {"light.desk"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SELECTED_ENTITIES: ["light.desk"]},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_light_defaults"
    assert _suggested_values(result["data_schema"])[CONF_TURN_OFF_TIMEOUT] == 300
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_LIGHTS) == ["light.desk"]
    ]
    assert len(created) == 1
    assert created[0].data[CONF_TURN_OFF_TIMEOUT] == 300


@pytest.mark.asyncio
async def test_discover_light_defaults_save_a_blank_timeout(
    hass: HomeAssistant,
) -> None:
    """A timeout cleared on the discovery defaults form is stored blank."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], dict(EMPTY_LIGHT_SECTIONS)
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_LIGHTS) == ["light.desk"]
    ]
    assert len(created) == 1
    assert CONF_TURN_OFF_TIMEOUT in created[0].data
    assert created[0].data[CONF_TURN_OFF_TIMEOUT] is None


@pytest.mark.asyncio
async def test_discover_light_defaults_rejects_non_schedule_sensor_from_stale_form(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Discovery defaults revalidate a schedule created after form rendering."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
    )
    assert result["step_id"] == "discover_light_defaults"

    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            SECTION_SENSORS: {CONF_SCHEDULE_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["step_id"] == "discover_light_defaults"
    assert result["errors"] == {"base": "schedule_sensor_not_schedule"}
    schedule_selector = _section_selector_config(
        result, SECTION_SENSORS, CONF_SCHEDULE_SENSOR
    )
    assert "binary_sensor.test_occupancy" in schedule_selector["exclude_entities"]


@pytest.mark.asyncio
async def test_discover_light_creates_with_turn_on_selection(
    hass: HomeAssistant,
) -> None:
    """Discovered lights complete the turn-on selection step."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    hass.states.async_set(
        "select.desk_preset",
        "Reading",
        {"options": ["Reading", "Relax"]},
    )

    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
    )
    assert result["step_id"] == "discover_light_defaults"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            SECTION_BEHAVIOR: {
                CONF_TURN_ON_SELECTION_ENTITIES: ["select.desk_preset"],
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "light_selection"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Relax"}
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(entry).get(CONF_LIGHTS) == ["light.desk"]
    ]
    assert len(created) == 1
    assert created[0].data[CONF_TURN_ON_SELECTION_ENTITIES] == ["select.desk_preset"]
    assert created[0].data[CONF_TURN_ON_SELECTION_OPTION] == "Relax"


@pytest.mark.asyncio
async def test_discover_defaults_step_applies_overrides(hass: HomeAssistant) -> None:
    """Edited defaults on the discovery step apply to every created entity."""
    hass.states.async_set(
        "binary_sensor.hall_motion",
        "off",
        {"device_class": "occupancy", "friendly_name": "Hall Motion"},
    )
    hass.states.async_set(
        "binary_sensor.study_presence",
        "off",
        {"device_class": "presence", "friendly_name": "Study Presence"},
    )

    result = await _reach_discovery_select(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SELECTED_ENTITIES: [
                "binary_sensor.hall_motion",
                "binary_sensor.study_presence",
            ]
        },
    )
    assert result["step_id"] == "discover_occupancy_defaults"
    # A non-default timeout, entered once, applies to both created sensors.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_OCCUPANCY_TIMEOUT: 45, SECTION_ADVANCED: {}}
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_ENTITY_TYPE) == ENTITY_TYPE_OCCUPANCY
    ]
    assert len(created) == 2
    assert all(e.data[CONF_OCCUPANCY_TIMEOUT] == 45 for e in created)


@pytest.mark.asyncio
async def test_discover_light_defaults_validate_stage_transition(
    hass: HomeAssistant,
) -> None:
    """The light defaults step enforces the same stage-transition rule."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})

    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
    )
    assert result["step_id"] == "discover_light_defaults"
    # An effect transition longer than the (disabled) effect stage is rejected
    # before any entity is created.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            SECTION_WARNING: {CONF_EFFECT_DURATION: 0, CONF_EFFECT_TRANSITION: 5},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_light_defaults"
    assert result["errors"]


@pytest.mark.asyncio
async def test_discover_never_offers_molight_own_entities(
    hass: HomeAssistant,
) -> None:
    """A MoLight virtual entity (its own device_class match) is never suggested."""
    hass.states.async_set(
        "binary_sensor.garage_motion",
        "off",
        {"device_class": "occupancy", "friendly_name": "Garage Motion"},
    )
    # A fully set-up virtual occupancy sensor registers a binary_sensor with
    # device_class 'occupancy' owned by the molight platform.
    virtual = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Virtual Occ",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.some_source",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    virtual.add_to_hass(hass)
    await hass.config_entries.async_setup(virtual.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    virtual_ids = {
        e.entity_id
        for e in er.async_entries_for_config_entry(registry, virtual.entry_id)
    }
    assert virtual_ids  # the virtual sensor actually created an entity

    result = await _reach_discovery_select(hass, "discover_occupancy")
    offered = _offered_candidates(result)
    # The real sensor is offered; none of MoLight's own entities are.
    assert "binary_sensor.garage_motion" in offered
    assert not (virtual_ids & offered)


@pytest.mark.asyncio
async def test_discover_aborts_when_no_candidates(hass: HomeAssistant) -> None:
    """With nothing eligible to wrap, discovery aborts cleanly."""
    result = await _start_discovery(hass, "discover_illuminance")
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_candidates"


def _motion_registry_entry(hass: HomeAssistant, uid: str, object_id: str, **kwargs):
    """Register a motion binary_sensor discovery candidate."""
    return er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "test",
        uid,
        suggested_object_id=object_id,
        original_device_class="motion",
        **kwargs,
    )


def _helper_device(hass: HomeAssistant) -> dr.DeviceEntry:
    """A registered device for candidates that inherit area/labels from it."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "dev")}
    )


@pytest.mark.asyncio
async def test_discover_filter_by_area(hass: HomeAssistant) -> None:
    """The area filter matches the entity's area or its device's.

    Entities that only exist as a state have neither, so any active filter
    hides them.
    """
    area = ar.async_get(hass).async_create("Kitchen")
    registry = er.async_get(hass)
    in_area = _motion_registry_entry(hass, "uid_in", "kitchen_pir")
    registry.async_update_entity(in_area.entity_id, area_id=area.id)
    _motion_registry_entry(hass, "uid_out", "hall_pir")
    device = _helper_device(hass)
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    via_device = _motion_registry_entry(
        hass, "uid_dev", "kitchen_dev_pir", device_id=device.id
    )
    # State-only candidate: would be offered unfiltered, hidden by any filter.
    hass.states.async_set("binary_sensor.floating", "off", {"device_class": "motion"})

    result = await _start_discovery(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_FILTER_AREAS: [area.id]}
    )
    assert result["step_id"] == "discover_occupancy_select"
    assert _offered_candidates(result) == {in_area.entity_id, via_device.entity_id}


@pytest.mark.asyncio
async def test_discover_filter_by_label(hass: HomeAssistant) -> None:
    """The label filter matches labels on the entity or on its device."""
    label = lr.async_get(hass).async_create("Automate")
    registry = er.async_get(hass)
    tagged = _motion_registry_entry(hass, "uid_tagged", "tagged_pir")
    registry.async_update_entity(tagged.entity_id, labels={label.label_id})
    _motion_registry_entry(hass, "uid_plain", "plain_pir")
    device = _helper_device(hass)
    dr.async_get(hass).async_update_device(device.id, labels={label.label_id})
    via_device = _motion_registry_entry(hass, "uid_dev", "dev_pir", device_id=device.id)

    result = await _start_discovery(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_FILTER_LABELS: [label.label_id]}
    )
    assert result["step_id"] == "discover_occupancy_select"
    assert _offered_candidates(result) == {tagged.entity_id, via_device.entity_id}


@pytest.mark.asyncio
async def test_discover_filter_no_matches_reshows(hass: HomeAssistant) -> None:
    """Filters that match nothing re-show the form, keeping the user's input."""
    hass.states.async_set(
        "binary_sensor.hall_motion", "off", {"device_class": "motion"}
    )

    result = await _start_discovery(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_FILTER_AREAS: ["nowhere"]}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_occupancy"
    assert result["errors"] == {"base": "no_filter_matches"}
    assert _suggested_values(result["data_schema"])[CONF_FILTER_AREAS] == ["nowhere"]

    # Clearing the filters proceeds to the full checklist.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "discover_occupancy_select"
    assert _offered_candidates(result) == {"binary_sensor.hall_motion"}


@pytest.mark.asyncio
async def test_discover_preselect_none_and_empty_selection(
    hass: HomeAssistant,
) -> None:
    """With Pre-select all matches off, the checklist starts empty; submitting
    nothing errors."""
    hass.states.async_set(
        "binary_sensor.hall_motion", "off", {"device_class": "motion"}
    )
    hass.states.async_set("binary_sensor.porch_pir", "off", {"device_class": "motion"})

    result = await _start_discovery(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PRESELECT_ALL: False}
    )
    assert result["step_id"] == "discover_occupancy_select"
    # Both candidates are offered, but none is pre-selected.
    schema = result["data_schema"].schema
    sel = next(v for k, v in schema.items() if str(k) == CONF_SELECTED_ENTITIES)
    assert {o["value"] for o in sel.config["options"]} == {
        "binary_sensor.hall_motion",
        "binary_sensor.porch_pir",
    }
    assert _offered_candidates(result) == set()

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: []}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_occupancy_select"
    assert result["errors"] == {"base": "no_entities_selected"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["binary_sensor.hall_motion"]}
    )
    assert result["step_id"] == "discover_occupancy_defaults"


# ---------------------------------------------------------------------------
# Create a single entity: optional explicit entity_id
# ---------------------------------------------------------------------------


async def _reach_occupancy_form(hass: HomeAssistant) -> dict:
    """Advance the Create a single entity flow to the occupancy create form."""
    result = await _start_create(hass)
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY}
    )


@pytest.mark.asyncio
async def test_create_explicit_entity_id(hass: HomeAssistant) -> None:
    """An explicit entity_id is stored and used as the registered entity ID."""
    result = await _reach_occupancy_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "hall_presence"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "hall_presence"
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, result["result"].entry_id
    )
    assert entity_id == "binary_sensor.hall_presence"


@pytest.mark.asyncio
async def test_create_explicit_entity_id_is_normalized(hass: HomeAssistant) -> None:
    """A typed domain prefix is stripped and the rest slugified."""
    result = await _reach_occupancy_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "binary_sensor.Hall Presence"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "hall_presence"
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert (
        registry.async_get_entity_id("binary_sensor", DOMAIN, result["result"].entry_id)
        == "binary_sensor.hall_presence"
    )


@pytest.mark.asyncio
async def test_create_whitespace_entity_id_treated_as_blank(
    hass: HomeAssistant,
) -> None:
    """A whitespace-only entity_id behaves like leaving the field empty."""
    result = await _reach_occupancy_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "   "},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert CONF_ENTITY_ID not in result["data"]
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert (
        registry.async_get_entity_id("binary_sensor", DOMAIN, result["result"].entry_id)
        == "binary_sensor.hall_occupancy"  # derived from the name
    )


@pytest.mark.asyncio
async def test_create_explicit_entity_id_conflict_errors(
    hass: HomeAssistant,
) -> None:
    """An explicit entity_id that is already taken is rejected."""
    hass.states.async_set("binary_sensor.taken", "off")

    result = await _reach_occupancy_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "taken"},
        },
    )
    assert result["type"] == FlowResultType.FORM
    # Base error: the entity_id field sits inside a collapsed section.
    assert result["errors"] == {"base": "entity_id_conflict"}


@pytest.mark.asyncio
async def test_create_explicit_entity_id_no_usable_characters_errors(
    hass: HomeAssistant,
) -> None:
    """Garbage explicit entity IDs error instead of being silently dropped or munged.

    "light." slugifies to nothing (previously fell back to the name-derived
    id without a word) and "!!!" is munged to "unknown" by HA's slugify
    (previously created binary_sensor.unknown). A literal "unknown" remains
    a legitimate, if odd, choice.
    """
    result = await _reach_occupancy_form(hass)
    for garbage in ("light.", "???...", "!!!"):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall Occupancy",
                CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
                CONF_OCCUPANCY_TIMEOUT: 60,
                SECTION_ADVANCED: {CONF_ENTITY_ID: garbage},
            },
        )
        assert result["type"] == FlowResultType.FORM
        assert result["errors"] == {"base": "entity_id_invalid"}, garbage

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "unknown"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "unknown"


@pytest.mark.asyncio
async def test_create_blank_entity_id_already_exists_proceed(
    hass: HomeAssistant,
) -> None:
    """Blank entity ID whose name-derived entity ID is taken shows the Entity ID
    already exists step, then proceeds to _2."""
    hass.states.async_set("binary_sensor.hall", "off")

    result = await _reach_occupancy_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.MENU
    assert result["step_id"] == "confirm_entity_id"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_proceed"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    # Name-derived path pins nothing; HA does the _2 dedupe at registration.
    assert CONF_ENTITY_ID not in result["data"]
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, result["result"].entry_id
    )
    assert entity_id == "binary_sensor.hall_2"


@pytest.mark.asyncio
async def test_create_blank_entity_id_already_exists_change(
    hass: HomeAssistant,
) -> None:
    """Choosing 'go back' returns to the create form to set an entity_id."""
    hass.states.async_set("binary_sensor.hall", "off")

    result = await _reach_occupancy_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_change"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "occupancy"
    # The prior input is offered back as suggested values on the markers.
    suggested = {
        marker.schema: marker.description["suggested_value"]
        for marker in result["data_schema"].schema
        if getattr(marker, "description", None)
        and "suggested_value" in marker.description
    }
    assert suggested.get(CONF_NAME) == "Hall"

    # Now setting a distinct entity ID creates the entry cleanly.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.hall_motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
            SECTION_ADVANCED: {CONF_ENTITY_ID: "hall_presence"},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_ID] == "hall_presence"


@pytest.mark.asyncio
async def test_light_entity_id_parallels_switch(hass: HomeAssistant) -> None:
    """A light's explicit entity ID gives the Auto-off switch a matching
    _auto_off entity ID."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Kitchen",
            CONF_LIGHTS: ["light.kitchen_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            CONF_ENTITY_ID: "kitchen_virtual",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert (
        registry.async_get_entity_id("light", DOMAIN, entry.entry_id)
        == "light.kitchen_virtual"
    )
    assert (
        registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_auto_off")
        == "switch.kitchen_virtual_auto_off"
    )


# ---------------------------------------------------------------------------
# Assign one virtual sensor to several regular Virtual Lights
# ---------------------------------------------------------------------------


async def _reach_assign_kind(hass: HomeAssistant, kind_step: str) -> dict:
    """Init the flow and advance to the sensor assignment's form (sensor + mode)."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "assign_sensor"}
    )
    assert result["type"] == FlowResultType.MENU
    assert result["step_id"] == "assign_sensor"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": kind_step}
    )


def _light_entry(
    name: str, obj_id: str, *, timeout: int | None = 60, **refs
) -> MockConfigEntry:
    """A virtual-light entry with a pinned entity_id for predictable entity IDs."""
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: name,
            CONF_LIGHTS: [f"light.{obj_id}_real"],
            CONF_TURN_OFF_TIMEOUT: timeout,
            CONF_ENTITY_ID: obj_id,
            **refs,
        },
    )


@pytest.mark.asyncio
async def test_assign_occupancy_adds_and_removes(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Sensor assignment pre-selects lights that reference the sensor; the submitted set
    is authoritative."""
    # Occupancy sensor (30s occupancy timeout fixture) registers
    # binary_sensor.test_occupancy.
    already_light = _light_entry(
        "Hall", "hall", occupancy_sensor="binary_sensor.test_occupancy"
    )
    fresh_light = _light_entry("Kitchen", "kitchen")
    await setup_entries(hass, occupancy_entry, already_light, fresh_light)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "assign_occupancy"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "assign_lights"
    # The light already referencing this sensor is pre-selected.
    assert _suggested_values(result["data_schema"]) == {
        CONF_ASSIGN_LIGHTS: ["light.hall"]
    }

    # Swap: add the kitchen light, drop the hall light.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.kitchen"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    assert result["description_placeholders"] == {"assigned": "1", "removed": "1"}
    await hass.async_block_till_done()

    assert (
        entry_settings(fresh_light)[CONF_OCCUPANCY_SENSOR]
        == "binary_sensor.test_occupancy"
    )
    assert CONF_OCCUPANCY_SENSOR not in entry_settings(already_light)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "submitted", [{CONF_ASSIGN_LIGHTS: []}, {}], ids=["empty", "omitted"]
)
async def test_assign_occupancy_deselect_all_removes(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, submitted: dict
) -> None:
    """Deselecting every light removes the reference, however the field is sent."""
    hall = _light_entry("Hall", "hall", occupancy_sensor="binary_sensor.test_occupancy")
    await setup_entries(hass, occupancy_entry, hall)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], submitted
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["description_placeholders"] == {"assigned": "0", "removed": "1"}
    await hass.async_block_till_done()
    assert CONF_OCCUPANCY_SENSOR not in entry_settings(hall)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "submitted", [{CONF_SELECTED_ENTITIES: []}, {}], ids=["empty", "omitted"]
)
async def test_discovery_deselect_all_is_rejected(
    hass: HomeAssistant, submitted: dict
) -> None:
    """A discovery checklist with nothing picked is rejected, not refilled."""
    hass.states.async_set("sensor.office_lux", "42", {"device_class": "illuminance"})
    result = await _reach_discovery_select(hass, "discover_illuminance")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], submitted
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_illuminance_select"
    assert result["errors"] == {"base": "no_entities_selected"}


@pytest.mark.asyncio
async def test_assign_occupancy_maintain_uses_maintain_key(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """The maintain role writes the maintain reference, not the regular one."""
    light = _light_entry("Kitchen", "kitchen")
    await setup_entries(hass, occupancy_entry, light)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_MAINTAIN,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.kitchen"]}
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert cfg[CONF_MAINTAIN_OCCUPANCY_SENSOR] == "binary_sensor.test_occupancy"
    assert CONF_OCCUPANCY_SENSOR not in cfg


@pytest.mark.asyncio
async def test_assign_occupancy_skips_short_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A light whose turn-off timeout is below the sensor's occupancy timeout is
    skipped and reported."""
    short = _light_entry("Closet", "closet", timeout=20)  # < 30s occupancy timeout
    await setup_entries(hass, occupancy_entry, short)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.closet"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done_skipped"
    assert result["description_placeholders"]["assigned"] == "0"
    # Skipped lights are reported by their friendly name for identification.
    assert result["description_placeholders"]["skipped"] == "Closet"
    await hass.async_block_till_done()

    assert CONF_OCCUPANCY_SENSOR not in entry_settings(short)


@pytest.mark.asyncio
async def test_assign_illuminance_sets_mode(
    hass: HomeAssistant, illuminance_entry: MockConfigEntry
) -> None:
    """Assigning an illuminance sensor also stamps the chosen mode."""
    light = _light_entry("Kitchen", "kitchen")
    await setup_entries(hass, illuminance_entry, light)

    result = await _reach_assign_kind(hass, "assign_illuminance")
    assert result["step_id"] == "assign_illuminance"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_illuminance",
            CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_GATE_ONLY,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.kitchen"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert cfg[CONF_ILLUMINANCE_SENSOR] == "binary_sensor.test_illuminance"
    assert cfg[CONF_ILLUMINANCE_MODE] == ILLUMINANCE_MODE_GATE_ONLY


_ASSIGN_ROLES = {
    # Role: (kind step, sensor form, key the light stores)
    "occupancy": (
        "assign_occupancy",
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
        CONF_OCCUPANCY_SENSOR,
    ),
    "maintain": (
        "assign_occupancy",
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_MAINTAIN,
        },
        CONF_MAINTAIN_OCCUPANCY_SENSOR,
    ),
    "illuminance": (
        "assign_illuminance",
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_illuminance",
            CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_GATE_ONLY,
        },
        CONF_ILLUMINANCE_SENSOR,
    ),
    "schedule": (
        "assign_schedule",
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_schedule",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
        },
        CONF_SCHEDULE_SENSOR,
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_id_changes", [1, 2])
@pytest.mark.parametrize("assigned", [True, False], ids=["already_assigned", "new"])
@pytest.mark.parametrize("role", list(_ASSIGN_ROLES))
async def test_assign_keeps_a_selected_light_whose_entity_id_changed_while_open(
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    illuminance_entry: MockConfigEntry,
    schedule_entry: MockConfigEntry,
    role: str,
    assigned: bool,
    entity_id_changes: int,
) -> None:
    """A light still ticked under its former entity ID is the same light, so it keeps
    or gets the sensor; a light that was unticked loses it."""
    step, sensor_form, key = _ASSIGN_ROLES[role]
    sensor = sensor_form[CONF_ASSIGN_SENSOR]
    refs = {key: sensor} | {
        k: v
        for k, v in sensor_form.items()
        if k not in (CONF_ASSIGN_SENSOR, CONF_ASSIGN_ROLE)
    }
    hall = _light_entry("Hall", "hall", **(refs if assigned else {}))
    kitchen = _light_entry("Kitchen", "kitchen", **refs)
    await setup_entries(
        hass, occupancy_entry, illuminance_entry, schedule_entry, hall, kitchen
    )
    result = await _reach_assign_kind(hass, step)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], sensor_form
    )
    assert result["step_id"] == "assign_lights"
    for old, new in [("light.hall", "light.hall_new"), ("light.hall_new", "light.den")][
        :entity_id_changes
    ]:
        er.async_get(hass).async_update_entity(old, new_entity_id=new)
        await settle(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.hall"]}
    )
    assert result["reason"] == "assign_done"
    assert result["description_placeholders"] == {
        "assigned": "0" if assigned else "1",
        "removed": "1",
    }
    await hass.async_block_till_done()
    assert entry_settings(hall)[key] == sensor
    assert key not in entry_settings(kitchen)


@pytest.mark.asyncio
async def test_assign_aborts_when_no_lights(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """With no regular Virtual Lights, the second step aborts cleanly."""
    await setup_entries(hass, occupancy_entry)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_lights"


@pytest.mark.asyncio
async def test_assign_aborts_when_only_scheduled_lights_exist(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Virtual Scheduled Lights have sensors in each settings set, so none can be
    picked."""
    await _setup_night_schedule(hass)
    await setup_entries(hass, occupancy_entry, _scheduled_light_entry("Porch", "porch"))

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_lights"


# ---------------------------------------------------------------------------
# Create steps not covered above
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_config_flow_combined_occupancy(hass: HomeAssistant) -> None:
    """The combined flow rejects an empty trigger list, then creates the entry."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY}
    )
    assert result["step_id"] == "combined_occupancy"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Combined", CONF_TRIGGER_SENSORS: [], SECTION_ADVANCED: {}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_TRIGGER_SENSORS: "trigger_sensors_required"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.occ_a"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.occ_a"],
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "occupancy_sensor_role_overlap"}
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TRIGGER_SENSORS] == ["binary_sensor.occ_a"]
    assert suggested[CONF_MAINTAIN_SENSORS] == ["binary_sensor.occ_a"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.occ_a"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.occ_b"],
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ENTITY_TYPE] == ENTITY_TYPE_COMBINED_OCCUPANCY
    assert result["data"][CONF_TRIGGER_SENSORS] == ["binary_sensor.occ_a"]
    assert result["data"][CONF_MAINTAIN_SENSORS] == ["binary_sensor.occ_b"]


@pytest.mark.asyncio
async def test_config_flow_illuminance(hass: HomeAssistant) -> None:
    """Full config flow creates an illuminance sensor entry."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE}
    )
    assert result["step_id"] == "illuminance"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Illuminance",
            CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
            CONF_ILLUMINANCE_THRESHOLD: 25.0,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hall Illuminance"
    assert result["data"][CONF_ILLUMINANCE_SOURCE] == "sensor.hall_lux"
    assert result["data"][CONF_ILLUMINANCE_THRESHOLD] == 25.0
    # Unsubmitted hysteresis falls back to its schema default.
    assert result["data"][CONF_ILLUMINANCE_HYSTERESIS] == 0.0


@pytest.mark.asyncio
async def test_config_flow_illuminance_rejects_hysteresis_at_threshold(
    hass: HomeAssistant,
) -> None:
    """A hysteresis >= threshold would make dark unreachable and is rejected."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Illuminance",
            CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
            CONF_ILLUMINANCE_THRESHOLD: 10.0,
            CONF_ILLUMINANCE_HYSTERESIS: 10.0,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_ILLUMINANCE_HYSTERESIS: "hysteresis_too_large"}


# ---------------------------------------------------------------------------
# Options flows not covered above
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_illuminance_options_round_trip(
    hass: HomeAssistant, illuminance_entry: MockConfigEntry
) -> None:
    """Illuminance options replace the entry settings."""
    await setup_entries(hass, illuminance_entry)

    result = await hass.config_entries.options.async_init(illuminance_entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "illuminance"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Illuminance",
            CONF_ILLUMINANCE_SOURCE: "sensor.lux_2",
            CONF_ILLUMINANCE_THRESHOLD: 42.0,
            CONF_ILLUMINANCE_HYSTERESIS: 2.5,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    cfg = entry_settings(illuminance_entry)
    assert cfg[CONF_ILLUMINANCE_SOURCE] == "sensor.lux_2"
    assert cfg[CONF_ILLUMINANCE_THRESHOLD] == 42.0
    assert cfg[CONF_ILLUMINANCE_HYSTERESIS] == 2.5


@pytest.mark.asyncio
async def test_illuminance_options_reject_hysteresis_at_threshold(
    hass: HomeAssistant, illuminance_entry: MockConfigEntry
) -> None:
    """The options flow enforces the same hysteresis < threshold rule."""
    await setup_entries(hass, illuminance_entry)

    result = await hass.config_entries.options.async_init(illuminance_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Illuminance",
            CONF_ILLUMINANCE_SOURCE: "sensor.lux_2",
            CONF_ILLUMINANCE_THRESHOLD: 10.0,
            CONF_ILLUMINANCE_HYSTERESIS: 12.0,
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_ILLUMINANCE_HYSTERESIS: "hysteresis_too_large"}


async def _submit_illuminance_band(
    hass: HomeAssistant, form: str, band: dict[str, float]
) -> dict:
    """Submit a threshold and hysteresis on the create, options or discovery form."""
    hass.states.async_set("sensor.hall_lux", "42", {"device_class": "illuminance"})
    if form == "create":
        result = await _start_create(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE}
        )
        return await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall Illuminance",
                CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
                **band,
                SECTION_ADVANCED: {},
            },
        )
    if form == "options":
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
                CONF_NAME: "Hall Illuminance",
                CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
                CONF_ILLUMINANCE_THRESHOLD: 10.0,
            },
        )
        await setup_entries(hass, entry)
        result = await hass.config_entries.options.async_init(entry.entry_id)
        return await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall Illuminance",
                CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
                **band,
            },
        )
    result = await _reach_discovery_select(hass, "discover_illuminance")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["sensor.hall_lux"]}
    )
    return await hass.config_entries.flow.async_configure(result["flow_id"], band)


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["create", "options", "discovery"])
async def test_illuminance_forms_reject_zero_threshold(
    hass: HomeAssistant, form: str
) -> None:
    """A threshold of 0 would need a reading below 0 to go dark."""
    result = await _submit_illuminance_band(
        hass,
        form,
        {CONF_ILLUMINANCE_THRESHOLD: 0.0, CONF_ILLUMINANCE_HYSTERESIS: 0.0},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_ILLUMINANCE_THRESHOLD: "threshold_too_low"}


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["create", "options", "discovery"])
async def test_illuminance_forms_accept_small_threshold(
    hass: HomeAssistant, form: str
) -> None:
    """Any threshold above 0 can go dark at a reading of 0 lx."""
    result = await _submit_illuminance_band(
        hass,
        form,
        {CONF_ILLUMINANCE_THRESHOLD: 0.1, CONF_ILLUMINANCE_HYSTERESIS: 0.0},
    )
    assert result["type"] in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT)
    assert "errors" not in result or not result["errors"]


@pytest.mark.asyncio
async def test_combined_options_reject_constituent_above_turn_off_timeout(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Adding a slow constituent that outgrows a light that references it is
    rejected."""
    big = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Big Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_big",
            CONF_OCCUPANCY_TIMEOUT: 120,
        },
    )
    even = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Even Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_even",
            CONF_OCCUPANCY_TIMEOUT: 60,
        },
    )
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    light = _light_entry("Hall", "hall", occupancy_sensor="binary_sensor.combined")
    await setup_entries(hass, occupancy_entry, big, even, combined, light)

    result = await hass.config_entries.options.async_init(combined.entry_id)
    assert result["step_id"] == "combined_occupancy"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NAME: "Combined", CONF_TRIGGER_SENSORS: []},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_TRIGGER_SENSORS: "trigger_sensors_required"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: [
                "binary_sensor.test_occupancy",
                "binary_sensor.big_occupancy",  # 120s > the light's 60s
            ],
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "combined_occupancy_timeout_too_long"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: [
                "binary_sensor.test_occupancy",
                "binary_sensor.even_occupancy",  # equal to the light's 60s fits
            ],
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_combined_options_clear_maintain_sensors(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """An omitted maintain field clears it rather than resurrecting the old list.

    The frontend drops an emptied optional field from the submission, so a
    schema default would silently refill the previous maintain sensors.
    """
    hall = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Hall Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_hall",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.hall_occupancy"],
        },
    )
    await setup_entries(hass, occupancy_entry, hall, combined)

    result = await hass.config_entries.options.async_init(combined.entry_id)
    assert result["step_id"] == "combined_occupancy"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert not combined.options.get(CONF_MAINTAIN_SENSORS)


@pytest.mark.asyncio
async def test_combined_options_reject_direct_self_reference(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A combined occupancy sensor cannot include its own entity as a source."""
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    await setup_entries(hass, occupancy_entry, combined)

    result = await hass.config_entries.options.async_init(combined.entry_id)
    assert _selector_config(result, CONF_TRIGGER_SENSORS)["exclude_entities"] == [
        "binary_sensor.combined"
    ]
    assert _selector_config(result, CONF_MAINTAIN_SENSORS)["exclude_entities"] == [
        "binary_sensor.combined"
    ]


@pytest.mark.asyncio
async def test_combined_options_reject_indirect_cycle(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Editing an outer sensor cannot close a cycle through another combined."""
    outer = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Outer",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    inner = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Inner",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    await setup_entries(hass, occupancy_entry, outer, inner)

    result = await hass.config_entries.options.async_init(outer.entry_id)
    assert _selector_config(result, CONF_TRIGGER_SENSORS)["exclude_entities"] == [
        "binary_sensor.outer"
    ]

    # The form was rendered while Inner was safe. Make Inner reference Outer
    # before submitting to prove the submit check catches stale forms.
    hass.config_entries.async_update_entry(
        inner,
        options={
            CONF_NAME: "Inner",
            CONF_TRIGGER_SENSORS: ["binary_sensor.outer"],
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Outer",
            CONF_TRIGGER_SENSORS: ["binary_sensor.inner"],
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "combined_occupancy_cycle"}


@pytest.mark.asyncio
async def test_combined_options_allow_shared_acyclic_dependency(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Two branches may share a constituent when neither points back upstream."""
    left = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Left",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    right = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Right",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    outer = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Outer",
            CONF_TRIGGER_SENSORS: ["binary_sensor.left"],
        },
    )
    await setup_entries(hass, occupancy_entry, left, right, outer)

    result = await hass.config_entries.options.async_init(outer.entry_id)
    assert _selector_config(result, CONF_TRIGGER_SENSORS)["exclude_entities"] == [
        "binary_sensor.outer"
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Outer",
            CONF_TRIGGER_SENSORS: ["binary_sensor.left"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.right"],
        },
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_combined_options_reject_overlapping_roles(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Options cannot assign one occupancy sensor to both constituent roles."""
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    await setup_entries(hass, occupancy_entry, combined)

    result = await hass.config_entries.options.async_init(combined.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "occupancy_sensor_role_overlap"}
    suggested = _suggested_values(result["data_schema"])
    assert suggested[CONF_TRIGGER_SENSORS] == ["binary_sensor.test_occupancy"]
    assert suggested[CONF_MAINTAIN_SENSORS] == ["binary_sensor.test_occupancy"]


@pytest.mark.asyncio
async def test_occupancy_options_validate_through_nested_combined(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Raising a timeout checks lights referencing it through nested combineds."""
    inner = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Inner Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    outer = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Outer Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.inner_combined"],
        },
    )
    light = _light_entry(
        "Hall", "hall", occupancy_sensor="binary_sensor.outer_combined"
    )
    await setup_entries(hass, occupancy_entry, inner, outer, light)

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 90,  # > the light's 60s timeout
            SECTION_ADVANCED: {
                CONF_FALSE_DETECTION_GRACE: 0,
                CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT: 60,
            },
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_OCCUPANCY_TIMEOUT: "occupancy_timeout_too_long"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 60,  # equal to the light's 60s fits
            SECTION_ADVANCED: {
                CONF_FALSE_DETECTION_GRACE: 0,
                CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT: 60,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_assign_schedule_sets_mode(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Assigning a schedule sensor stamps the schedule sensor and mode."""
    light = _light_entry("Kitchen", "kitchen")
    await setup_entries(hass, schedule_entry, light)

    result = await _reach_assign_kind(hass, "assign_schedule")
    assert result["step_id"] == "assign_schedule"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_schedule",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.kitchen"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    await hass.async_block_till_done()

    cfg = entry_settings(light)
    assert cfg[CONF_SCHEDULE_SENSOR] == "binary_sensor.test_schedule"
    assert cfg[CONF_SCHEDULE_MODE] == SCHEDULE_MODE_GATE_TURN_OFF


@pytest.mark.asyncio
async def test_assign_schedule_rejects_non_schedule_sensor_from_stale_form(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Bulk assignment revalidates a sensor created after form rendering."""
    result = await _reach_assign_kind(hass, "assign_schedule")
    assert result["step_id"] == "assign_schedule"

    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
        },
    )
    assert result["step_id"] == "assign_schedule"
    assert result["errors"] == {CONF_ASSIGN_SENSOR: "schedule_sensor_not_schedule"}
    assert (
        "binary_sensor.test_occupancy"
        in _selector_config(result, CONF_ASSIGN_SENSOR)["exclude_entities"]
    )


# ---------------------------------------------------------------------------
# In-place virtual light type conversion
# ---------------------------------------------------------------------------


async def _reach_conversion(hass: HomeAssistant, direction: str) -> dict:
    """Start the add-entry flow and choose one conversion direction."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "convert_lights"}
    )
    assert result["step_id"] == "convert_lights"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": direction}
    )


@pytest.mark.asyncio
async def test_conversion_picker_labels_and_sorts_lights(hass: HomeAssistant) -> None:
    """The picker shows friendly light and schedule names in light-name order."""
    hass.states.async_set(
        "binary_sensor.night", "off", {"friendly_name": "Night Schedule"}
    )
    hass.states.async_set(
        "binary_sensor.dusk", "off", {"friendly_name": "Dusk Schedule"}
    )
    await setup_entries(
        hass,
        _light_entry(
            "Zulu",
            "zulu",
            schedule_sensor="binary_sensor.night",
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        ),
        _light_entry(
            "Alpha",
            "alpha",
            schedule_sensor="binary_sensor.dusk",
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        ),
    )

    result = await _reach_conversion(hass, "convert_to_scheduled")

    assert _selector_config(result, CONF_CONVERT_LIGHTS)["options"] == [
        {"value": "light.alpha", "label": "Alpha (Dusk Schedule)"},
        {"value": "light.zulu", "label": "Zulu (Night Schedule)"},
    ]


@pytest.mark.asyncio
async def test_convert_schedule_gated_light_to_scheduled_in_place(
    hass: HomeAssistant,
) -> None:
    """Conversion keeps identity and maps one light's settings into two sets."""
    source = _light_entry(
        "Kitchen",
        "kitchen",
        schedule_sensor="binary_sensor.night",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        occupancy_sensor="binary_sensor.occupancy",
        maintain_occupancy_sensor="binary_sensor.maintain",
        illuminance_sensor="binary_sensor.illuminance",
        door_sensor="binary_sensor.door",
        keep_on_entities=["input_boolean.guest"],
    )
    # Exercise conversion from entry settings held in options, not just
    # untouched data.
    light = MockConfigEntry(
        domain=DOMAIN,
        data=dict(source.data),
        options={
            key: value
            for key, value in source.data.items()
            if key not in (CONF_ENTITY_TYPE, CONF_ENTITY_ID)
        },
    )
    gate_keep = _light_entry(
        "Pantry",
        "pantry",
        schedule_sensor="binary_sensor.dusk",
        schedule_mode=SCHEDULE_MODE_GATE_KEEP,
    )
    hass.states.async_set("binary_sensor.night", "off", {"friendly_name": "Night"})
    hass.states.async_set("binary_sensor.dusk", "off", {"friendly_name": "Dusk"})
    await setup_entries(hass, light, gate_keep)
    original_entry_id = light.entry_id
    original_entities = {
        entity.entity_id
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), light.entry_id
        )
    }

    result = await _reach_conversion(hass, "convert_to_scheduled")
    assert result["step_id"] == "convert_to_scheduled"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CONVERT_LIGHTS: ["light.kitchen", "light.pantry"]},
    )
    assert result["step_id"] == "confirm_convert_to_scheduled"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIRM_CONVERSION: False}
    )
    assert result["step_id"] == "confirm_convert_to_scheduled"
    assert result["errors"] == {CONF_CONFIRM_CONVERSION: "confirmation_required"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIRM_CONVERSION: True}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "conversion_done"
    assert result["description_placeholders"] == {"count": "2"}
    await hass.async_block_till_done()

    assert light.entry_id == original_entry_id
    assert light.options == {}
    cfg = entry_settings(light)
    assert cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert cfg[CONF_ENTITY_ID] == "kitchen"
    assert cfg[CONF_SCHEDULE_SENSOR] == "binary_sensor.night"
    assert cfg[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_TURN_OFF
    inside = cfg[CONF_INSIDE_SCHEDULE_SETTINGS]
    outside = cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert inside[CONF_OCCUPANCY_SENSOR] == "binary_sensor.occupancy"
    assert inside[CONF_MAINTAIN_OCCUPANCY_SENSOR] == "binary_sensor.maintain"
    assert inside[CONF_ILLUMINANCE_SENSOR] == "binary_sensor.illuminance"
    assert inside[CONF_DOOR_SENSOR] == "binary_sensor.door"
    for key in (
        CONF_OCCUPANCY_SENSOR,
        CONF_MAINTAIN_OCCUPANCY_SENSOR,
        CONF_ILLUMINANCE_SENSOR,
        CONF_DOOR_SENSOR,
    ):
        assert key not in outside
    assert outside[CONF_KEEP_ON_ENTITIES] == ["input_boolean.guest"]
    assert {
        entity.entity_id
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), light.entry_id
        )
    } == original_entities
    gate_keep_cfg = entry_settings(gate_keep)
    assert gate_keep_cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert gate_keep_cfg[CONF_SCHEDULE_SENSOR] == "binary_sensor.dusk"
    assert gate_keep_cfg[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_KEEP


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("schedule_end_action", "expected_mode"),
    [
        (SCHEDULE_END_ACTION_KEEP, SCHEDULE_MODE_GATE_KEEP),
        (SCHEDULE_END_ACTION_SWITCH, SCHEDULE_MODE_GATE_SWITCH),
        (SCHEDULE_END_ACTION_TURN_OFF, SCHEDULE_MODE_GATE_TURN_OFF),
    ],
)
async def test_convert_scheduled_light_back_to_schedule_gated(
    hass: HomeAssistant, schedule_end_action: str, expected_mode: str
) -> None:
    """Reverse conversion keeps the inside settings and maps the At schedule end
    field."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_ENTITY_ID: "hall",
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night",
            CONF_SCHEDULE_END_ACTION: schedule_end_action,
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 300},
            CONF_INSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 45,
                CONF_OCCUPANCY_SENSOR: "binary_sensor.hall_occupancy",
            },
        },
    )
    hass.states.async_set("binary_sensor.night", "on")
    await setup_entries(hass, entry)

    result = await _reach_conversion(hass, "convert_to_regular")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONVERT_LIGHTS: ["light.hall"]}
    )
    assert result["step_id"] == "confirm_convert_to_regular"
    assert result["description_placeholders"] == {"lights": "Hall"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIRM_CONVERSION: True}
    )
    assert result["reason"] == "conversion_done"
    await hass.async_block_till_done()

    cfg = entry_settings(entry)
    assert cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT
    assert cfg[CONF_ENTITY_ID] == "hall"
    assert cfg[CONF_SCHEDULE_SENSOR] == "binary_sensor.night"
    assert cfg[CONF_SCHEDULE_MODE] == expected_mode
    assert cfg[CONF_TURN_OFF_TIMEOUT] == 45
    assert cfg[CONF_OCCUPANCY_SENSOR] == "binary_sensor.hall_occupancy"
    assert CONF_OUTSIDE_SCHEDULE_SETTINGS not in cfg
    assert CONF_INSIDE_SCHEDULE_SETTINGS not in cfg


async def _convert(hass: HomeAssistant, direction: str, light: str) -> None:
    """Run one light through a conversion direction to completion."""
    result = await _reach_conversion(hass, direction)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONVERT_LIGHTS: [light]}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIRM_CONVERSION: True}
    )
    assert result["reason"] == "conversion_done"
    await hass.async_block_till_done()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
async def test_conversion_round_trip_restores_settings_mapping(
    hass: HomeAssistant, mode: str
) -> None:
    """Converting to scheduled and back is lossless and leaks no top-level keys."""
    source = _light_entry(
        "Kitchen",
        "kitchen",
        timeout=45,
        schedule_sensor="binary_sensor.night",
        schedule_mode=mode,
        occupancy_sensor="binary_sensor.occupancy",
        maintain_occupancy_sensor="binary_sensor.maintain",
        illuminance_sensor="binary_sensor.illuminance",
        door_sensor="binary_sensor.door",
        keep_on_entities=["input_boolean.guest"],
    )
    original = dict(source.data)
    hass.states.async_set("binary_sensor.night", "off")
    await setup_entries(hass, source)

    await _convert(hass, "convert_to_scheduled", "light.kitchen")
    cfg = entry_settings(source)
    assert cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert (
        cfg[CONF_SCHEDULE_END_ACTION]
        == {
            SCHEDULE_MODE_GATE_TURN_OFF: SCHEDULE_END_ACTION_TURN_OFF,
            SCHEDULE_MODE_GATE_SWITCH: SCHEDULE_END_ACTION_SWITCH,
            SCHEDULE_MODE_GATE_KEEP: SCHEDULE_END_ACTION_KEEP,
        }[mode]
    )
    for settings_set in (CONF_INSIDE_SCHEDULE_SETTINGS, CONF_OUTSIDE_SCHEDULE_SETTINGS):
        for key in (
            CONF_ENTITY_TYPE,
            CONF_ENTITY_ID,
            CONF_NAME,
            CONF_LIGHTS,
            CONF_SCHEDULE_SENSOR,
            CONF_SCHEDULE_MODE,
            CONF_SCHEDULE_END_ACTION,
            CONF_INSIDE_SCHEDULE_SETTINGS,
            CONF_OUTSIDE_SCHEDULE_SETTINGS,
        ):
            assert key not in cfg[settings_set], (settings_set, key)
    assert cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS] == {
        CONF_TURN_OFF_TIMEOUT: 45,
        CONF_KEEP_ON_ENTITIES: ["input_boolean.guest"],
    }

    await _convert(hass, "convert_to_regular", "light.kitchen")
    assert source.options == {}
    assert entry_settings(source) == original


@pytest.mark.asyncio
@pytest.mark.parametrize("direction", ["convert_to_scheduled", "convert_to_regular"])
async def test_options_form_opened_before_a_conversion_is_rejected(
    hass: HomeAssistant, direction: str
) -> None:
    """A form of the old type cannot be saved over the converted light."""
    await _setup_night_schedule(hass)
    if direction == "convert_to_scheduled":
        light = _light_entry(
            "Kitchen",
            "kitchen",
            timeout=45,
            schedule_sensor="binary_sensor.night_schedule",
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        )
    else:
        light = _scheduled_light_entry("Kitchen", "kitchen")
    await setup_entries(hass, light)
    result = await hass.config_entries.options.async_init(light.entry_id)

    await _convert(hass, direction, "light.kitchen")
    converted = entry_settings(light)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Kitchen",
            CONF_LIGHTS: ["light.kitchen_real"],
            CONF_TURN_OFF_TIMEOUT: 45,
        }
        if direction == "convert_to_scheduled"
        else {
            CONF_NAME: "Kitchen",
            CONF_LIGHTS: ["light.kitchen_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    if direction == "convert_to_regular":
        # The Virtual Scheduled Light form only saves after both settings set steps.
        assert result["step_id"] == "scheduled_light_outside"
        for sections in (EMPTY_LIGHT_SECTIONS, EMPTY_INSIDE_LIGHT_SECTIONS):
            result = await hass.config_entries.options.async_configure(
                result["flow_id"], {**sections, CONF_TURN_OFF_TIMEOUT: 45}
            )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "entry_converted"
    assert entry_settings(light) == converted


@pytest.mark.asyncio
async def test_conversion_round_trip_keeps_a_derived_entity_id(
    hass: HomeAssistant,
) -> None:
    """A light created without an explicit entity ID keeps its derived one."""
    source = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Porch Lamp",
            CONF_LIGHTS: ["light.porch_real"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_SCHEDULE_SENSOR: "binary_sensor.night",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
        },
    )
    hass.states.async_set("binary_sensor.night", "off")
    await setup_entries(hass, source)
    registry = er.async_get(hass)
    entities = {
        e.entity_id
        for e in er.async_entries_for_config_entry(registry, source.entry_id)
    }
    assert "light.porch_lamp" in entities

    for direction in ("convert_to_scheduled", "convert_to_regular"):
        await _convert(hass, direction, "light.porch_lamp")
        assert CONF_ENTITY_ID not in source.data
        assert {
            e.entity_id
            for e in er.async_entries_for_config_entry(registry, source.entry_id)
        } == entities
        assert hass.states.get("light.porch_lamp") is not None


@pytest.mark.asyncio
async def test_conversion_excludes_follow_mode_lights(hass: HomeAssistant) -> None:
    """Follow schedules cannot be a Virtual Scheduled Light's schedule sensor."""
    await setup_entries(
        hass,
        _light_entry(
            "Porch",
            "porch",
            schedule_sensor="binary_sensor.night",
            schedule_mode="follow",
        ),
    )
    result = await _reach_conversion(hass, "convert_to_scheduled")
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_schedule_gated_lights"


@pytest.mark.asyncio
async def test_conversion_requires_at_least_one_selected_light(
    hass: HomeAssistant,
) -> None:
    """Submitting an empty eligible-light selection stays on the form."""
    await setup_entries(
        hass,
        _light_entry(
            "Kitchen",
            "kitchen",
            schedule_sensor="binary_sensor.night",
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        ),
    )

    result = await _reach_conversion(hass, "convert_to_scheduled")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONVERT_LIGHTS: []}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "convert_to_scheduled"
    assert result["errors"] == {CONF_CONVERT_LIGHTS: "no_lights_selected"}


@pytest.mark.asyncio
async def test_convert_to_regular_aborts_without_scheduled_lights(
    hass: HomeAssistant,
) -> None:
    """Reverse conversion reports when there are no eligible lights."""
    await setup_entries(hass, _light_entry("Kitchen", "kitchen"))

    result = await _reach_conversion(hass, "convert_to_regular")

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_scheduled_lights"


@pytest.mark.asyncio
async def test_bulk_conversion_is_atomic_when_selected_light_becomes_ineligible(
    hass: HomeAssistant,
) -> None:
    """A selected light that became ineligible aborts before any of the selected
    entries are rewritten."""
    kitchen = _light_entry(
        "Kitchen",
        "kitchen",
        schedule_sensor="binary_sensor.night",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    pantry = _light_entry(
        "Pantry",
        "pantry",
        schedule_sensor="binary_sensor.dusk",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    await setup_entries(hass, kitchen, pantry)
    kitchen_data = dict(kitchen.data)
    kitchen_options = dict(kitchen.options)

    result = await _reach_conversion(hass, "convert_to_scheduled")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CONVERT_LIGHTS: ["light.kitchen", "light.pantry"]},
    )
    assert result["step_id"] == "confirm_convert_to_scheduled"

    # Simulate an options edit after selection but before confirmation.
    hass.config_entries.async_update_entry(
        pantry,
        data={**pantry.data, CONF_SCHEDULE_MODE: SCHEDULE_MODE_FOLLOW},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIRM_CONVERSION: True}
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "conversion_lights_changed"
    assert dict(kitchen.data) == kitchen_data
    assert dict(kitchen.options) == kitchen_options
    assert entry_settings(kitchen)[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT
    assert entry_settings(pantry)[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT


@pytest.mark.asyncio
async def test_bulk_conversion_is_atomic_when_selected_light_is_removed(
    hass: HomeAssistant,
) -> None:
    """A selected light that was removed aborts before any surviving entry is
    rewritten."""
    kitchen = _light_entry(
        "Kitchen",
        "kitchen",
        schedule_sensor="binary_sensor.night",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    pantry = _light_entry(
        "Pantry",
        "pantry",
        schedule_sensor="binary_sensor.dusk",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    await setup_entries(hass, kitchen, pantry)
    kitchen_data = dict(kitchen.data)
    kitchen_options = dict(kitchen.options)

    result = await _reach_conversion(hass, "convert_to_scheduled")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CONVERT_LIGHTS: ["light.kitchen", "light.pantry"]},
    )
    assert result["step_id"] == "confirm_convert_to_scheduled"

    assert await hass.config_entries.async_remove(pantry.entry_id)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CONFIRM_CONVERSION: True}
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "conversion_lights_changed"
    assert dict(kitchen.data) == kitchen_data
    assert dict(kitchen.options) == kitchen_options
    assert entry_settings(kitchen)[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT


# ---------------------------------------------------------------------------
# Options flow: entry title, error paths, and reference-resolution edges
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_options_rename_updates_entry_title(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Renaming via the options flow syncs the config entry's title.

    HA ignores an options flow's title argument, so without the explicit
    sync the integrations page would keep showing the old name forever.
    The title and options land in one update, so a rename reloads the
    entry once, not twice.
    """
    await setup_entries(hass, occupancy_entry)

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    with patch.object(
        hass.config_entries,
        "async_reload",
        wraps=hass.config_entries.async_reload,
    ) as reload_spy:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_NAME: "Renamed Occupancy", SECTION_ADVANCED: {}}
        )
        assert result["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    assert occupancy_entry.title == "Renamed Occupancy"
    assert entry_settings(occupancy_entry)[CONF_NAME] == "Renamed Occupancy"
    assert reload_spy.call_count == 1


@pytest.mark.asyncio
async def test_schedule_options_reject_incomplete_window(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """The options flow rejects a half-filled window like the create flow."""
    await setup_entries(hass, schedule_entry)

    result = await hass.config_entries.options.async_init(schedule_entry.entry_id)
    result = await _choose_time_schedule_options(hass, result)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NAME: "Test Schedule", "start": {"time": "20:00:00"}, "end": {}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_incomplete"}


@pytest.mark.asyncio
async def test_light_options_require_lights(
    hass: HomeAssistant, light_entry: MockConfigEntry
) -> None:
    """The options flow rejects clearing the lights list entirely."""
    await setup_entries(hass, light_entry)

    result = await hass.config_entries.options.async_init(light_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**EMPTY_LIGHT_SECTIONS, CONF_NAME: "Test Light", CONF_LIGHTS: []},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "lights_required"}


@pytest.mark.asyncio
async def test_occupancy_options_pass_without_registered_entities(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """No registered entities → no lights that reference it → any timeout passes."""
    await setup_entries(hass, occupancy_entry)
    registry = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(registry, occupancy_entry.entry_id):
        registry.async_remove(ent.entity_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_TIMEOUT: 3600,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_skips_timeout_check_for_non_occupancy_refs(
    hass: HomeAssistant, illuminance_entry: MockConfigEntry
) -> None:
    """References that resolve to no occupancy timeout impose no constraint.

    Covers a reference to a MoLight entry of a non-occupancy type, one to a
    registered entity without a config entry, and one to another domain's
    entity: none of them can supply a timeout, so a tiny turn-off timeout is
    accepted.
    """
    await setup_entries(hass, illuminance_entry)
    registry = er.async_get(hass)
    loose = registry.async_get_or_create(
        "binary_sensor", "test", "uid_loose", suggested_object_id="loose_motion"
    )
    foreign_entry = MockConfigEntry(domain="other")
    foreign_entry.add_to_hass(hass)
    foreign = registry.async_get_or_create(
        "binary_sensor",
        "other",
        "uid_foreign",
        suggested_object_id="foreign_motion",
        config_entry=foreign_entry,
    )

    for index, (occupancy_ref, maintain_ref) in enumerate(
        (
            ("binary_sensor.test_illuminance", loose.entity_id),
            (foreign.entity_id, None),
        )
    ):
        result = await _start_create(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
        )
        sensors = {CONF_OCCUPANCY_SENSOR: occupancy_ref}
        if maintain_ref:
            sensors[CONF_MAINTAIN_OCCUPANCY_SENSOR] = maintain_ref
        user_input = {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: f"Loose Light {occupancy_ref}",
            # Each light gets its own real light: one belongs to one virtual light.
            CONF_LIGHTS: [f"light.some_real_{index}"],
            CONF_TURN_OFF_TIMEOUT: 1,
            SECTION_SENSORS: sensors,
        }
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input
        )
        assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_discover_candidates_from_registry(hass: HomeAssistant) -> None:
    """Discovery honors registry device classes and registry-level exclusions.

    Registered entities are matched on their (possibly overridden) registry
    device_class even without a live state; disabled entities and MoLight's
    own registrations are hidden even when a matching state exists.
    """
    registry = er.async_get(hass)
    pir = registry.async_get_or_create(
        "binary_sensor",
        "test",
        "uid_pir",
        suggested_object_id="reg_pir",
        original_device_class="motion",
        original_name="Reg PIR",
    )
    override = registry.async_get_or_create(
        "binary_sensor",
        "test",
        "uid_override",
        suggested_object_id="reg_override",
        original_device_class="door",
    )
    registry.async_update_entity(override.entity_id, device_class="occupancy")
    disabled = registry.async_get_or_create(
        "binary_sensor",
        "test",
        "uid_disabled",
        suggested_object_id="reg_disabled",
        original_device_class="occupancy",
    )
    registry.async_update_entity(
        disabled.entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    own = registry.async_get_or_create(
        "binary_sensor",
        DOMAIN,
        "uid_own",
        suggested_object_id="molight_own",
        original_device_class="occupancy",
    )
    # A matching state must not re-offer what the registry already excludes.
    hass.states.async_set(own.entity_id, "off", {"device_class": "occupancy"})
    # Another domain: hidden.
    registry.async_get_or_create(
        "sensor", "test", "uid_lux", suggested_object_id="reg_lux"
    )
    # Registered with a non-matching class, or overridden to one: hidden.
    registry.async_get_or_create(
        "binary_sensor",
        "test",
        "uid_door",
        suggested_object_id="reg_door",
        original_device_class="door",
    )
    demoted = registry.async_get_or_create(
        "binary_sensor",
        "test",
        "uid_demoted",
        suggested_object_id="reg_demoted",
        original_device_class="motion",
    )
    registry.async_update_entity(demoted.entity_id, device_class="door")
    # Already wrapped by a MoLight entry: hidden.
    wrapped = registry.async_get_or_create(
        "binary_sensor",
        "test",
        "uid_wrapped",
        suggested_object_id="reg_wrapped",
        original_device_class="motion",
    )
    MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Wrapped",
            CONF_OCCUPANCY_SOURCE: wrapped.entity_id,
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    ).add_to_hass(hass)

    result = await _reach_discovery_select(hass, "discover_occupancy")
    assert result["type"] == FlowResultType.FORM
    assert _offered_candidates(result) == {pir.entity_id, override.entity_id}


@pytest.mark.asyncio
async def test_assign_ignores_stale_light_pick(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A submitted light no longer backed by an entry is skipped, not crashed."""
    light = _light_entry("Kitchen", "kitchen")
    await setup_entries(hass, occupancy_entry, light)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.ghost"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    assert result["description_placeholders"] == {"assigned": "0", "removed": "0"}


@pytest.mark.asyncio
async def test_config_flow_schedule_requires_window(hass: HomeAssistant) -> None:
    """An empty schedule form is rejected: it would create a sensor that is
    permanently off, which nothing can ever follow or gate on."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await _choose_time_schedule(hass, result)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Empty Schedule", "start": {}, "end": {}, SECTION_ADVANCED: {}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_required"}

    # Completing the window creates the entry as usual.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Empty Schedule",
            "start": {"time": "21:00:00"},
            "end": {"time": "23:00:00"},
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TIME_WINDOWS] == [
        {"start": {"time": "21:00:00"}, "end": {"time": "23:00:00"}}
    ]


@pytest.mark.asyncio
async def test_schedule_options_require_window(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """The options flow rejects clearing the window entirely, like the create flow."""
    await setup_entries(hass, schedule_entry)

    result = await hass.config_entries.options.async_init(schedule_entry.entry_id)
    result = await _choose_time_schedule_options(hass, result)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_NAME: "Test Schedule", "start": {}, "end": {}}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "window_required"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entity_type", "taken", "user_input"),
    [
        pytest.param(
            ENTITY_TYPE_COMBINED_OCCUPANCY,
            "binary_sensor.taken",
            {CONF_NAME: "X", CONF_TRIGGER_SENSORS: ["binary_sensor.occ_a"]},
            id="combined",
        ),
        pytest.param(
            ENTITY_TYPE_ILLUMINANCE,
            "binary_sensor.taken",
            {CONF_NAME: "X", CONF_ILLUMINANCE_SOURCE: "sensor.lux_a"},
            id="illuminance",
        ),
        pytest.param(
            ENTITY_TYPE_SCHEDULE,
            "binary_sensor.taken",
            {
                CONF_NAME: "X",
                "start": {"time": "21:00:00"},
                "end": {"time": "23:00:00"},
            },
            id="schedule",
        ),
        pytest.param(
            ENTITY_TYPE_LIGHT,
            "light.taken",
            {
                **EMPTY_LIGHT_SECTIONS,
                CONF_NAME: "X",
                CONF_LIGHTS: ["light.real_x"],
            },
            id="light",
        ),
    ],
)
async def test_explicit_entity_id_conflict_all_create_steps(
    hass: HomeAssistant, entity_type: str, taken: str, user_input: dict
) -> None:
    """Every create step re-shows its form on an explicit entity_id clash."""
    hass.states.async_set(taken, "off")

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: entity_type}
    )
    if entity_type == ENTITY_TYPE_SCHEDULE:
        result = await _choose_time_schedule(hass, result)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**user_input, SECTION_ADVANCED: {CONF_ENTITY_ID: "taken"}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "entity_id_conflict"}


@pytest.mark.asyncio
async def test_assign_noop_leaves_entry_untouched(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Re-assigning a sensor that a light already carries must not rewrite the entry
    (a rewrite would needlessly reload it)."""
    light = _light_entry(
        "Hall", "hall", occupancy_sensor="binary_sensor.test_occupancy"
    )
    await setup_entries(hass, occupancy_entry, light)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.hall"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    assert result["description_placeholders"] == {"assigned": "0", "removed": "0"}
    await hass.async_block_till_done()

    # No options were written; the reference still comes from the entry data.
    assert not light.options
    assert (
        entry_settings(light)[CONF_OCCUPANCY_SENSOR] == "binary_sensor.test_occupancy"
    )


# ---------------------------------------------------------------------------
# A transition none of the chosen lights could apply
#
# Mirrors the double-click check: only a positive "none of them can" rejects.
# A light with no state yet can't be judged, so the transition is allowed through.
# ---------------------------------------------------------------------------

PLUG = "light.plug"  # positively cannot fade
DIMMER = "light.dimmer"  # positively can fade


def _no_fade(hass: HomeAssistant, entity_id: str = PLUG) -> None:
    hass.states.async_set(entity_id, "off", {"supported_features": 0})


def _can_fade(hass: HomeAssistant, entity_id: str = DIMMER) -> None:
    hass.states.async_set(
        entity_id, "off", {"supported_features": LightEntityFeature.TRANSITION}
    )


async def _submit_light_create(hass: HomeAssistant, lights: list[str]) -> dict:
    """Submit the create form with a 2s auto-on transition on the given lights."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Fade Light",
            CONF_LIGHTS: lights,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_AUTO_ON_TRANSITION: 2},
        },
    )


@pytest.mark.asyncio
async def test_light_flow_rejects_transition_no_light_can_apply(
    hass: HomeAssistant,
) -> None:
    """A transition on lights that all positively report no transition support is
    rejected rather than silently ignored."""
    _no_fade(hass)
    result = await _submit_light_create(hass, [PLUG])

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "transition_unsupported"}

    # Clearing the transition lets the same lights through.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Fade Light",
            CONF_LIGHTS: [PLUG],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_allows_transition_when_a_light_can_apply_it(
    hass: HomeAssistant,
) -> None:
    """One capable light is enough; mixed groups are the documented case."""
    _no_fade(hass)
    _can_fade(hass)
    result = await _submit_light_create(hass, [PLUG, DIMMER])

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_AUTO_ON_TRANSITION] == 2


@pytest.mark.asyncio
async def test_light_flow_allows_transition_when_lights_cannot_be_judged(
    hass: HomeAssistant,
) -> None:
    """A light that isn't in the state machine yet can't be judged, so the transition
    is allowed and simply does nothing until it proves itself."""
    result = await _submit_light_create(hass, ["light.not_created_yet"])

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_allows_transition_when_any_light_is_unjudgeable(
    hass: HomeAssistant,
) -> None:
    """An unjudgeable member keeps the whole set unjudgeable, so the transition is
    allowed: the known member being incapable is not proof about the rest."""
    _no_fade(hass)
    result = await _submit_light_create(hass, [PLUG, "light.not_created_yet"])

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_options_reject_transition_no_light_can_apply(
    hass: HomeAssistant,
) -> None:
    """The same guard applies when editing an existing light."""
    _no_fade(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Fade Light",
            CONF_LIGHTS: [PLUG],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Fade Light",
            CONF_LIGHTS: [PLUG],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_AUTO_OFF_TRANSITION: 3},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "transition_unsupported"}


@pytest.mark.asyncio
async def test_settings_set_form_rejects_transition_no_light_can_apply(
    hass: HomeAssistant,
) -> None:
    """A settings set's form carries no light picker; the guard reads
    the members from the shared first form."""
    await _setup_night_schedule(hass)
    _no_fade(hass)

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: [PLUG],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_AUTO_ON_TRANSITION: 2},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "scheduled_light_outside"
    assert result["errors"] == {"base": "transition_unsupported"}


@pytest.mark.asyncio
async def test_discover_light_defaults_reject_transition_no_light_can_apply(
    hass: HomeAssistant,
) -> None:
    """Discovery applies one settings set to every pick, so the guard reads the
    selected lights rather than a single member list."""
    _no_fade(hass)

    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: [PLUG]}
    )
    assert result["step_id"] == "discover_light_defaults"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**EMPTY_LIGHT_SECTIONS, SECTION_BEHAVIOR: {CONF_AUTO_ON_TRANSITION: 2}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "transition_unsupported_pick"}
    assert result["description_placeholders"] == {"entity_id": PLUG}


@pytest.mark.asyncio
async def test_discover_light_defaults_reject_transition_one_pick_cannot_apply(
    hass: HomeAssistant,
) -> None:
    """Every pick becomes its own regular Virtual Light entry, so one capable pick must
    not carry an incapable one through the shared capability checks."""
    _no_fade(hass)
    _can_fade(hass)

    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: [DIMMER, PLUG]}
    )
    assert result["step_id"] == "discover_light_defaults"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**EMPTY_LIGHT_SECTIONS, SECTION_BEHAVIOR: {CONF_AUTO_ON_TRANSITION: 2}},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "transition_unsupported_pick"}
    assert result["description_placeholders"] == {"entity_id": PLUG}


# ---------------------------------------------------------------------------
# A color none of the chosen lights could show
#
# Color temperature and RGB are separate capabilities, so they are judged
# separately: a tunable-white bulb has one and not the other.
# ---------------------------------------------------------------------------

WHITE = "light.white"  # dimmable only, no color, no color temperature
TUNABLE = "light.tunable"  # color temperature, but cannot show a color
RGB = "light.rgb"  # full color


def _modes(hass: HomeAssistant, entity_id: str, modes: list[str]) -> None:
    hass.states.async_set(entity_id, "off", {"supported_color_modes": modes})


async def _submit_light_create_colors(
    hass: HomeAssistant, lights: list[str], behavior: dict
) -> dict:
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Color Light",
            CONF_LIGHTS: lights,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: behavior,
        },
    )


@pytest.mark.asyncio
async def test_light_flow_rejects_color_temp_no_light_can_show(
    hass: HomeAssistant,
) -> None:
    """An auto-on color temperature on brightness-only lights is rejected."""
    _modes(hass, WHITE, ["brightness"])
    result = await _submit_light_create_colors(
        hass, [WHITE], {CONF_AUTO_ON_COLOR_TEMP: 2700}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "color_temp_unsupported"}


@pytest.mark.asyncio
async def test_light_flow_rejects_stage_color_temp_no_light_can_show(
    hass: HomeAssistant,
) -> None:
    """The stage color temperatures face the same capability check as the
    auto-on one."""
    _modes(hass, WHITE, ["brightness"])
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Color Light",
            CONF_LIGHTS: [WHITE],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {
                CONF_WARN_DURATION: 20,
                CONF_WARN_COLOR_TEMP: 2200,
            },
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "color_temp_unsupported"}


@pytest.mark.asyncio
async def test_light_flow_rejects_color_no_light_can_show(hass: HomeAssistant) -> None:
    """An auto-on color on lights that can only do color temperature is
    rejected: the two capabilities are judged separately."""
    _modes(hass, TUNABLE, ["color_temp"])
    result = await _submit_light_create_colors(
        hass, [TUNABLE], {CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "color_unsupported"}


@pytest.mark.asyncio
async def test_light_flow_allows_color_temp_on_a_tunable_light(
    hass: HomeAssistant,
) -> None:
    """The same light that can't show a color still accepts a color temperature."""
    _modes(hass, TUNABLE, ["color_temp"])
    result = await _submit_light_create_colors(
        hass, [TUNABLE], {CONF_AUTO_ON_COLOR_TEMP: 2700}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_allows_color_when_one_member_can_show_it(
    hass: HomeAssistant,
) -> None:
    """Mixed groups are the documented case: one capable member is enough."""
    _modes(hass, WHITE, ["brightness"])
    _modes(hass, RGB, ["hs"])
    result = await _submit_light_create_colors(
        hass, [WHITE, RGB], {CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_allows_color_when_lights_cannot_be_judged(
    hass: HomeAssistant,
) -> None:
    """A light reporting only "unknown" color modes hasn't decided yet, so it
    can't be used as proof that a color would be ignored."""
    _modes(hass, WHITE, ["unknown"])
    result = await _submit_light_create_colors(
        hass, [WHITE], {CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_rejects_warn_stage_color(
    hass: HomeAssistant,
) -> None:
    """The warn stage color is covered too, not just the auto-on one."""
    _modes(hass, WHITE, ["brightness"])
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Color Light",
            CONF_LIGHTS: [WHITE],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {
                CONF_WARN_DURATION: 20,
                CONF_WARN_RGB_COLOR: [255, 0, 0],
            },
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "color_unsupported"}


@pytest.mark.asyncio
async def test_light_options_reject_color_no_light_can_show(
    hass: HomeAssistant,
) -> None:
    """The same guard applies when editing an existing light."""
    _modes(hass, WHITE, ["brightness"])
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Color Light",
            CONF_LIGHTS: [WHITE],
            CONF_TURN_OFF_TIMEOUT: 300,
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Color Light",
            CONF_LIGHTS: [WHITE],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_AUTO_ON_RGB_COLOR: [0, 0, 255]},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "color_unsupported"}


@pytest.mark.asyncio
async def test_light_flow_allows_color_when_a_light_offers_no_modes(
    hass: HomeAssistant,
) -> None:
    """A light present in the state machine but offering no color modes at
    all is unjudgeable too, not incapable."""
    hass.states.async_set(WHITE, "off")
    result = await _submit_light_create_colors(
        hass, [WHITE], {CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


# ---------------------------------------------------------------------------
# A brightness none of the chosen lights could apply
# ---------------------------------------------------------------------------

PLAIN = "light.plain"  # on/off only, not dimmable


@pytest.mark.asyncio
async def test_light_flow_rejects_brightness_no_light_can_apply(
    hass: HomeAssistant,
) -> None:
    """An auto-on brightness on on/off-only lights is rejected."""
    _modes(hass, PLAIN, ["onoff"])
    result = await _submit_light_create_colors(
        hass, [PLAIN], {CONF_AUTO_ON_BRIGHTNESS: 60}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "brightness_unsupported"}


@pytest.mark.asyncio
async def test_light_flow_allows_brightness_on_a_dimmable_light(
    hass: HomeAssistant,
) -> None:
    """A dimmable member accepts it, as before."""
    _modes(hass, WHITE, ["brightness"])
    result = await _submit_light_create_colors(
        hass, [WHITE], {CONF_AUTO_ON_BRIGHTNESS: 60}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_allows_blink_fully_off_on_onoff_lights(
    hass: HomeAssistant,
) -> None:
    """An effect brightness of 0 is a blink fully off, sent as turn_off, the
    one visible warning that works without dimming, so it must not be rejected."""
    _modes(hass, PLAIN, ["onoff"])
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Plain Light",
            CONF_LIGHTS: [PLAIN],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {CONF_EFFECT_DURATION: 5, CONF_EFFECT_BRIGHTNESS: 0},
        },
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_light_flow_rejects_dimmed_effect_on_onoff_lights(
    hass: HomeAssistant,
) -> None:
    """A non-zero effect brightness is a dim, so it is rejected."""
    _modes(hass, PLAIN, ["onoff"])
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Plain Light",
            CONF_LIGHTS: [PLAIN],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {CONF_EFFECT_DURATION: 5, CONF_EFFECT_BRIGHTNESS: 40},
        },
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "brightness_unsupported"}


@pytest.mark.asyncio
async def test_light_flow_allows_brightness_when_lights_cannot_be_judged(
    hass: HomeAssistant,
) -> None:
    """Fail open, as with every other capability check."""
    result = await _submit_light_create_colors(
        hass, ["light.not_created_yet"], {CONF_AUTO_ON_BRIGHTNESS: 60}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY


# ---------------------------------------------------------------------------
# Bulk assignment and Virtual Scheduled Lights
#
# A Virtual Scheduled Light has its own sensors in each settings set, so there is no
# single reference to write. It used to be offered and then silently dropped,
# leaving the summary reporting a successful no-op.
# ---------------------------------------------------------------------------


def _scheduled_light_entry(name: str, obj_id: str) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: name,
            CONF_LIGHTS: [f"light.{obj_id}_real"],
            CONF_ENTITY_ID: obj_id,
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 300},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
    )


@pytest.mark.asyncio
async def test_assign_lights_picker_excludes_scheduled_lights(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A Virtual Scheduled Light is never offered as a light to assign."""
    await _setup_night_schedule(hass)
    regular = _light_entry("Hall", "hall")
    scheduled = _scheduled_light_entry("Hallway Night", "hallway_night")
    await setup_entries(hass, occupancy_entry, regular, scheduled)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    assert result["step_id"] == "assign_lights"
    excluded = _selector_config(result, CONF_ASSIGN_LIGHTS)["exclude_entities"]
    assert "light.hallway_night" in excluded
    assert "light.hall" not in excluded


@pytest.mark.asyncio
async def test_assign_lights_rejects_scheduled_light_from_stale_form(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """One created after the form rendered slips past the picker's exclusion
    snapshot, so the handler re-checks; it used to abort with a
    successful-looking "assigned: 0, removed: 0"."""
    await _setup_night_schedule(hass)
    regular = _light_entry("Hall", "hall")
    await setup_entries(hass, occupancy_entry, regular)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy",
            CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY,
        },
    )
    assert result["step_id"] == "assign_lights"

    # Created only now, so the rendered schema could not exclude it.
    scheduled = _scheduled_light_entry("Hallway Night", "hallway_night")
    await setup_entries(hass, scheduled)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ASSIGN_LIGHTS: ["light.hall", "light.hallway_night"]},
    )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "assign_lights"
    assert result["errors"] == {CONF_ASSIGN_LIGHTS: "assign_lights_scheduled"}
    # Nothing was applied: not even the valid pick alongside it.
    assert CONF_OCCUPANCY_SENSOR not in entry_settings(regular)
    # The submitted selection is preserved so it needn't be rebuilt.
    assert _suggested_values(result["data_schema"])[CONF_ASSIGN_LIGHTS] == [
        "light.hall",
        "light.hallway_night",
    ]

    # Dropping the Virtual Scheduled Light lets the rest through.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.hall"]}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "assign_done"
    await hass.async_block_till_done()
    assert (
        entry_settings(regular)[CONF_OCCUPANCY_SENSOR] == "binary_sensor.test_occupancy"
    )


@pytest.mark.asyncio
async def test_light_flow_rejects_effect_brightness_on_disabled_stage(
    hass: HomeAssistant,
) -> None:
    """A positive effect brightness with the stage disabled is rejected rather
    than stored and silently ignored, like every other stage value."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {CONF_EFFECT_DURATION: 0, CONF_EFFECT_BRIGHTNESS: 40},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "effect_brightness_requires_duration"}


@pytest.mark.asyncio
async def test_light_flow_allows_zero_effect_brightness_on_disabled_stage(
    hass: HomeAssistant,
) -> None:
    """0 is the default and blinks the lights fully off, so it is never a mistake."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_WARNING: {CONF_EFFECT_DURATION: 0, CONF_EFFECT_BRIGHTNESS: 0},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.allow_error_log
async def test_discovery_count_reflects_entries_that_actually_got_created(
    hass: HomeAssistant,
) -> None:
    """The summary reports what was created, not what was attempted; the
    imports are awaited, so a failure is counted out and logged."""
    hass.states.async_set(
        "binary_sensor.hall_motion", "off", {"device_class": "motion"}
    )
    hass.states.async_set("binary_sensor.porch_pir", "off", {"device_class": "motion"})

    real_import = MoLightConfigFlow.async_step_import

    async def _fail_the_porch(self, import_data):
        if import_data[CONF_OCCUPANCY_SOURCE] == "binary_sensor.porch_pir":
            msg = "boom"
            raise ValueError(msg)
        return await real_import(self, import_data)

    result = await _reach_discovery_select(hass, "discover_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SELECTED_ENTITIES: [
                "binary_sensor.hall_motion",
                "binary_sensor.porch_pir",
            ]
        },
    )
    with patch.object(MoLightConfigFlow, "async_step_import", _fail_the_porch):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {SECTION_ADVANCED: {}}
        )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "discovery_done"
    # Two were attempted; only one survived.
    assert result["description_placeholders"] == {"count": "1"}
    await hass.async_block_till_done()

    wrapped = {
        entry_settings(e).get(CONF_OCCUPANCY_SOURCE)
        for e in hass.config_entries.async_entries(DOMAIN)
    }
    assert "binary_sensor.hall_motion" in wrapped
    assert "binary_sensor.porch_pir" not in wrapped


_DISCOVERY_TYPES = {
    "occupancy": (
        "binary_sensor",
        {"device_class": "motion"},
        CONF_OCCUPANCY_SOURCE,
        {SECTION_ADVANCED: {}},
    ),
    "illuminance": (
        "sensor",
        {"device_class": "illuminance"},
        CONF_ILLUMINANCE_SOURCE,
        {},
    ),
    "light": ("light", {}, CONF_LIGHTS, EMPTY_LIGHT_SECTIONS),
}


_DISCOVERY_WRAPPERS = {
    "occupancy": {
        CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
        CONF_NAME: "Desk Occupancy",
        CONF_OCCUPANCY_TIMEOUT: 30,
    },
    "illuminance": {CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE, CONF_NAME: "Desk Lux"},
    "light": {
        CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
        CONF_NAME: "Desk Wrapper",
        CONF_TURN_OFF_TIMEOUT: 60,
    },
}


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type", list(_DISCOVERY_TYPES))
async def test_discovery_flows_submitted_together_wrap_a_pick_once(
    hass: HomeAssistant, entity_type: str
) -> None:
    """Two flows that pick the same source create one virtual entity; the other
    skips it."""
    domain, attrs, key, defaults = _DISCOVERY_TYPES[entity_type]
    pick = f"{domain}.desk"
    hass.states.async_set(pick, "off", attrs)
    flows = []
    for _ in range(2):
        result = await _reach_discovery_select(hass, f"discover_{entity_type}")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_SELECTED_ENTITIES: [pick]}
        )
        assert result["step_id"] == f"discover_{entity_type}_defaults"
        flows.append(result["flow_id"])

    results = await asyncio.gather(
        *(
            hass.config_entries.flow.async_configure(flow, dict(defaults))
            for flow in flows
        )
    )
    await hass.async_block_till_done()

    assert sorted(
        (r["reason"], r["description_placeholders"]["count"]) for r in results
    ) == [("discovery_done", "1"), ("discovery_done_skipped", "0")]
    wrapped = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(key) in (pick, [pick])
    ]
    assert len(wrapped) == 1
    assert not hass.data[DATA_DISCOVERY_RESERVED]


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type", list(_DISCOVERY_TYPES))
async def test_discovery_skips_a_pick_wrapped_while_the_form_was_open(
    hass: HomeAssistant, entity_type: str
) -> None:
    """A pick that another flow wrapped meanwhile is skipped, and the summary says
    so."""
    domain, attrs, key, defaults = _DISCOVERY_TYPES[entity_type]
    picks = [f"{domain}.desk", f"{domain}.hall"]
    for entity_id in picks:
        hass.states.async_set(entity_id, "off", attrs)
    result = await _reach_discovery_select(hass, f"discover_{entity_type}")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: picks}
    )
    assert result["step_id"] == f"discover_{entity_type}_defaults"

    wrapper = dict(_DISCOVERY_WRAPPERS[entity_type])
    wrapper[key] = [picks[0]] if key == CONF_LIGHTS else picks[0]
    MockConfigEntry(domain=DOMAIN, data=wrapper).add_to_hass(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], dict(defaults)
    )
    await hass.async_block_till_done()

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "discovery_done_skipped"
    assert result["description_placeholders"] == {"count": "1", "skipped": "1"}
    wrapped = [
        source
        for e in hass.config_entries.async_entries(DOMAIN)
        for source in (
            entry_settings(e).get(key)
            if key == CONF_LIGHTS
            else [entry_settings(e).get(key)]
        )
    ]
    assert sorted(wrapped) == picks


# ---------------------------------------------------------------------------
# Validation error paths: re-rendered forms, real entities, eligibility
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_schedule_source_explicit_entity_id_conflict_errors(
    hass: HomeAssistant,
) -> None:
    """A taken explicit entity ID re-renders the binary sensor schedule form with the
    error."""
    hass.states.async_set("binary_sensor.taken", "off")
    hass.states.async_set("binary_sensor.house_mode", "off")
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "House Mode Schedule",
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            SECTION_ADVANCED: {CONF_ENTITY_ID: "taken"},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "schedule_source"
    assert result["errors"] == {"base": "entity_id_conflict"}


@pytest.mark.asyncio
async def test_light_selection_step_rejects_blank_option(
    hass: HomeAssistant,
) -> None:
    """A whitespace-only option is incomplete, not silently stored."""
    hass.states.async_set(
        "select.wled_preset", "Warm White", {"options": ["Warm White"]}
    )
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )
    assert result["step_id"] == "light_selection"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "   "}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "turn_on_selection_incomplete"}


@pytest.mark.asyncio
async def test_options_light_selection_invalid_option_errors(
    hass: HomeAssistant,
) -> None:
    """The options flow's selection step re-renders on a rejected option."""
    hass.states.async_set(
        "select.wled_preset", "Warm White", {"options": ["Warm White"]}
    )
    light = _light_entry("WLED", "wled")
    await setup_entries(hass, light)

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "WLED",
            CONF_LIGHTS: ["light.wled_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled_preset"]},
        },
    )
    assert result["step_id"] == "light_selection"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Missing"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "light_selection"
    assert result["errors"] == {"base": "turn_on_selection_invalid_option"}


@pytest.mark.asyncio
async def test_convert_to_scheduled_requires_a_schedule(
    hass: HomeAssistant,
) -> None:
    """A light with gate modes but no schedule sensor is not convertible."""
    light = _light_entry("Hall", "hall", schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF)
    await setup_entries(hass, light)

    result = await _reach_conversion(hass, "convert_to_scheduled")
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_schedule_gated_lights"


@pytest.mark.asyncio
async def test_options_light_rejects_non_molight_schedule_sensor(
    hass: HomeAssistant,
) -> None:
    """A registered binary sensor from another integration is not a schedule."""
    foreign = MockConfigEntry(domain="test")
    foreign.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "test",
        "foreign-sched",
        suggested_object_id="foreign_sched",
        config_entry=foreign,
    )
    light = _light_entry("Hall", "hall")
    await setup_entries(hass, light)

    result = await hass.config_entries.options.async_init(light.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_SCHEDULE_SENSOR: "binary_sensor.foreign_sched"},
        },
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "schedule_sensor_not_schedule"}


@pytest.mark.asyncio
async def test_combined_options_tolerate_real_constituents(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Cycle detection skips constituents it cannot resolve to MoLight entries.

    A stale form can submit a registered real sensor or a state-only one;
    neither can form a cycle, and neither may crash the edit or have it rejected.
    """
    foreign = MockConfigEntry(domain="test")
    foreign.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "test",
        "foreign-occ",
        suggested_object_id="foreign_occ",
        config_entry=foreign,
    )
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
        },
    )
    await setup_entries(hass, occupancy_entry, combined)

    result = await hass.config_entries.options.async_init(combined.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Combined",
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_MAINTAIN_SENSORS: [
                "binary_sensor.foreign_occ",
                "binary_sensor.never_registered",
            ],
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert combined.options[CONF_MAINTAIN_SENSORS] == [
        "binary_sensor.foreign_occ",
        "binary_sensor.never_registered",
    ]


def _combined_schedule_entry(name: str, inputs: list[str]) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE,
            CONF_NAME: name,
            CONF_SCHEDULE_INPUTS: inputs,
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ANY,
            CONF_SCHEDULE_INVERT: False,
        },
    )


@pytest.mark.asyncio
async def test_config_flow_combined_schedule(
    hass: HomeAssistant,
    schedule_entry: MockConfigEntry,
    occupancy_entry: MockConfigEntry,
) -> None:
    """Inputs are required and must be MoLight schedules."""
    await setup_entries(hass, schedule_entry)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE}
    )
    assert result["step_id"] == "combined_schedule"
    assert _selector_config(result, CONF_SCHEDULE_INPUTS)["multiple"] is True

    base = {
        CONF_NAME: "Bedside",
        CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ALL,
        CONF_SCHEDULE_INVERT: True,
        SECTION_ADVANCED: {},
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**base, CONF_SCHEDULE_INPUTS: []}
    )
    assert result["errors"] == {CONF_SCHEDULE_INPUTS: "schedule_inputs_required"}

    # Created after the form was rendered, so only the submit check stops it.
    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**base, CONF_SCHEDULE_INPUTS: ["binary_sensor.test_occupancy"]},
    )
    assert result["errors"] == {CONF_SCHEDULE_INPUTS: "schedule_sensor_not_schedule"}
    picker = _selector_config(result, CONF_SCHEDULE_INPUTS)
    assert "binary_sensor.test_occupancy" in picker["exclude_entities"]
    assert "binary_sensor.test_schedule" not in picker["exclude_entities"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**base, CONF_SCHEDULE_INPUTS: ["binary_sensor.test_schedule"]},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE,
        CONF_NAME: "Bedside",
        CONF_SCHEDULE_INPUTS: ["binary_sensor.test_schedule"],
        CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ALL,
        CONF_SCHEDULE_INVERT: True,
    }


@pytest.mark.asyncio
async def test_combined_schedule_options_reject_cycles(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """A combined schedule can't include itself, directly or through another."""
    outer = _combined_schedule_entry("Outer", ["binary_sensor.test_schedule"])
    inner = _combined_schedule_entry("Inner", ["binary_sensor.test_schedule"])
    await setup_entries(hass, schedule_entry, outer, inner)

    result = await hass.config_entries.options.async_init(outer.entry_id)
    assert result["step_id"] == "combined_schedule"
    excluded = _selector_config(result, CONF_SCHEDULE_INPUTS)["exclude_entities"]
    assert "binary_sensor.outer" in excluded
    assert "binary_sensor.inner" not in excluded

    # Inner is made to reference Outer after the form was rendered.
    hass.config_entries.async_update_entry(
        inner,
        options={
            CONF_NAME: "Inner",
            CONF_SCHEDULE_INPUTS: ["binary_sensor.outer"],
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ANY,
            CONF_SCHEDULE_INVERT: False,
        },
    )
    edit = {
        CONF_NAME: "Outer",
        CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ANY,
        CONF_SCHEDULE_INVERT: False,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**edit, CONF_SCHEDULE_INPUTS: ["binary_sensor.inner"]}
    )
    assert result["errors"] == {"base": "combined_schedule_cycle"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **edit,
            CONF_SCHEDULE_INPUTS: ["binary_sensor.test_schedule"],
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ALL,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry_settings(outer)[CONF_SCHEDULE_OPERATOR] == SCHEDULE_OPERATOR_ALL


@pytest.mark.asyncio
async def test_combined_schedule_is_a_schedule_everywhere(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Lights can use a combined schedule; a binary sensor schedule can't mirror one."""
    await setup_entries(hass, schedule_entry)
    mirror = await _start_create(hass)
    mirror = await hass.config_entries.flow.async_configure(
        mirror["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    mirror = await hass.config_entries.flow.async_configure(
        mirror["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    combined = _combined_schedule_entry("Bedside", ["binary_sensor.test_schedule"])
    await setup_entries(hass, combined)

    mirror = await hass.config_entries.flow.async_configure(
        mirror["flow_id"],
        {
            CONF_NAME: "Mirror",
            CONF_SCHEDULE_SOURCE: "binary_sensor.bedside",
            CONF_SCHEDULE_INVERT: False,
            SECTION_ADVANCED: {},
        },
    )
    assert mirror["errors"] == {
        CONF_SCHEDULE_SOURCE: "schedule_source_molight_schedule"
    }
    assert (
        "binary_sensor.bedside"
        in _selector_config(mirror, CONF_SCHEDULE_SOURCE)["exclude_entities"]
    )

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    assert (
        "binary_sensor.bedside"
        not in _section_selector_config(result, SECTION_SENSORS, CONF_SCHEDULE_SENSOR)[
            "exclude_entities"
        ]
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Bedside Lamp",
            CONF_LIGHTS: ["light.bedside"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {
                CONF_SCHEDULE_SENSOR: "binary_sensor.bedside",
                CONF_SCHEDULE_MODE: SCHEDULE_MODE_FOLLOW,
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_SCHEDULE_SENSOR] == "binary_sensor.bedside"


# ---------------------------------------------------------------------------
# Member lights and keep-on entities that lead back to the light itself
# ---------------------------------------------------------------------------


async def _submit_light_options(
    hass: HomeAssistant,
    result: dict,
    lights: list[str],
    sensors: dict | None = None,
) -> dict:
    return await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            SECTION_SENSORS: sensors or {},
            CONF_NAME: "Hall",
            CONF_LIGHTS: lights,
            CONF_TURN_OFF_TIMEOUT: 60,
        },
    )


async def _pass_wrapped_lights(
    hass: HomeAssistant, result: dict, *, options: bool = True
) -> dict:
    """Submit the step that names the virtual lights a light now wraps."""
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "confirm_wrapped_lights"
    flows = hass.config_entries.options if options else hass.config_entries.flow
    return await flows.async_configure(result["flow_id"], {})


@pytest.mark.asyncio
async def test_light_options_picker_excludes_member_cycles(
    hass: HomeAssistant,
) -> None:
    """The member picker hides the light itself and every light that includes it."""
    await _setup_night_schedule(hass)
    hall = _light_entry("Hall", "hall")
    outer = _light_entry("Outer", "outer")
    outer.data[CONF_LIGHTS][:] = ["light.hall"]
    top = _scheduled_light_entry("Top", "top")
    top.data[CONF_LIGHTS][:] = ["light.outer"]
    shared = _light_entry("Shared", "shared")
    other = _light_entry("Other", "other")
    other.data[CONF_LIGHTS][:] = ["light.shared"]
    await setup_entries(hass, hall, outer, top, shared, other)

    result = await hass.config_entries.options.async_init(hall.entry_id)
    # The lights that include it, and the lights other virtual lights control.
    assert _selector_config(result, CONF_LIGHTS)["exclude_entities"] == [
        "light.hall",
        "light.outer",
        "light.shared",
        "light.top",
    ]
    # A virtual light outside the cycle that no other light wraps is a valid
    # member; the light it wraps is hidden, since it belongs to it alone.
    result = await _submit_light_options(hass, result, ["light.other"])
    result = await _pass_wrapped_lights(hass, result)
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_light_options_reject_cycle_from_stale_form(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A light that came to include this one after the form opened is rejected."""
    await _setup_night_schedule(hass)
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)
    result = await hass.config_entries.options.async_init(hall.entry_id)

    outer = (
        _scheduled_light_entry("Outer", "outer")
        if scheduled
        else _light_entry("Outer", "outer")
    )
    outer.data[CONF_LIGHTS][:] = ["light.hall"]
    await setup_entries(hass, outer)
    result = await _submit_light_options(hass, result, ["light.outer"])
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_member_cycle"}


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_light_options_final_page_rejects_cycle_closed_meanwhile(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A cycle that another light's save closed behind a later step is rejected."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    outer = _light_entry("Outer", "outer")
    await setup_entries(hass, hall, outer)
    settings_set = {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}

    result = await hass.config_entries.options.async_init(hall.entry_id)
    if scheduled:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.outer"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
        assert result["step_id"] == "scheduled_light_outside"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], settings_set
        )
        assert result["step_id"] == "scheduled_light_inside"
    else:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                **settings_set,
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.outer"],
                SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
            },
        )
        assert result["step_id"] == "light_selection"

    # Outer comes to include Hall while Hall's last step is open.
    other = await hass.config_entries.options.async_init(outer.entry_id)
    other = await hass.config_entries.options.async_configure(
        other["flow_id"],
        {**settings_set, CONF_NAME: "Outer", CONF_LIGHTS: ["light.hall"]},
    )
    other = await _pass_wrapped_lights(hass, other)
    assert other["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**settings_set, SECTION_STANDBY: {}}
        if scheduled
        else {CONF_TURN_ON_SELECTION_OPTION: "Cozy"},
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "light_member_cycle"
    assert entry_settings(hall)[CONF_LIGHTS] == ["light.hall_real"]


@pytest.mark.asyncio
async def test_light_options_reject_itself_with_entity_id_changed_after_form_opened(
    hass: HomeAssistant,
) -> None:
    """The submit check resolves the light by entry, not by the form's entity ID."""
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)
    result = await hass.config_entries.options.async_init(hall.entry_id)
    er.async_get(hass).async_update_entity("light.hall", new_entity_id="light.hall_2")
    await hass.async_block_till_done()

    result = await _submit_light_options(hass, result, ["light.hall_2"])
    assert result["errors"] == {CONF_LIGHTS: "light_member_cycle"}


@pytest.mark.asyncio
@pytest.mark.allow_warning_log  # two lights wrap Night: load names the shared light
async def test_scheduled_light_options_reject_member_cycle(
    hass: HomeAssistant,
) -> None:
    """The Virtual Scheduled Light's member picker and submit apply the same rule."""
    await _setup_night_schedule(hass)
    night = _scheduled_light_entry("Night", "night")
    outer = _light_entry("Outer", "outer")
    outer.data[CONF_LIGHTS][:] = ["light.night"]
    await setup_entries(hass, night, outer)

    result = await hass.config_entries.options.async_init(night.entry_id)
    assert _selector_config(result, CONF_LIGHTS)["exclude_entities"] == [
        "light.night",
        "light.outer",
    ]
    second_outer = _light_entry("Second Outer", "second_outer")
    second_outer.data[CONF_LIGHTS][:] = ["light.night"]
    await setup_entries(hass, second_outer)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            CONF_LIGHTS: ["light.second_outer"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_LIGHTS: "light_member_cycle"}


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_create_picker_hides_lights_other_virtual_lights_control(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A light belongs to one virtual light: the picker hides one that another
    controls, a group containing it, and a virtual light that another wraps."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.hall_real", "off")
    hass.states.async_set("light.free", "off")
    hass.states.async_set(
        "light.group", "off", {"entity_id": ["light.hall_real", "light.free"]}
    )
    hall = _light_entry("Hall", "hall")
    outer = _light_entry("Outer", "outer")
    outer.data[CONF_LIGHTS][:] = ["light.hall"]
    await setup_entries(hass, hall, outer)

    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT
            if scheduled
            else ENTITY_TYPE_LIGHT
        },
    )

    assert _selector_config(result, CONF_LIGHTS)["exclude_entities"] == [
        "light.group",
        "light.hall",
        "light.hall_real",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["create", "discovery"])
async def test_light_pickers_scan_virtual_lights_once_per_render(
    hass: HomeAssistant, form: str
) -> None:
    """Hiding shared lights reads the virtual lights once per render, not once
    per light in Home Assistant, which stalls a large home's event loop."""
    from custom_components.molight import helpers  # noqa: PLC0415

    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)

    async def _scans(lights: int) -> int:
        for n in range(lights):
            hass.states.async_set(f"light.bulb_{n}", "off")
        with patch.object(
            helpers, "virtual_light_entries", wraps=helpers.virtual_light_entries
        ) as scan:
            if form == "create":
                result = await _start_create(hass)
                await hass.config_entries.flow.async_configure(
                    result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
                )
            else:
                await _reach_discovery_select(hass, "discover_light")
        return scan.call_count

    assert await _scans(2) == await _scans(40)


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_create_rejects_a_light_wrapped_while_the_form_was_open(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A light that another virtual light took while the form was open is rejected."""
    await _setup_night_schedule(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT
            if scheduled
            else ENTITY_TYPE_LIGHT
        },
    )
    assert _selector_config(result, CONF_LIGHTS)["exclude_entities"] == []
    await setup_entries(hass, _light_entry("Hall", "hall"))

    if scheduled:
        user_input = {
            CONF_NAME: "Other",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        }
    else:
        user_input = {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Other",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_TURN_OFF_TIMEOUT: 60,
        }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_shared"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "members",
    [["light.other_real"], ["light.group"], ["light.other", "light.other_real"]],
    ids=["direct", "through_a_group", "beside_the_light_that_has_it"],
)
async def test_light_options_reject_a_light_another_virtual_light_controls(
    hass: HomeAssistant, members: list[str]
) -> None:
    """Directly, through a light group, or next to the virtual light that has
    it; wrapping that virtual light alone is the way to control it from here."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.group", "off", {"entity_id": ["light.other_real"]})
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)
    result = await hass.config_entries.options.async_init(hall.entry_id)
    # Other takes its light while Hall's form is open.
    await setup_entries(hass, _light_entry("Other", "other"))

    result = await _submit_light_options(hass, result, members)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_shared"}

    result = await _submit_light_options(hass, result, ["light.other"])
    result = await _pass_wrapped_lights(hass, result)
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
async def test_scheduled_light_options_reject_a_light_another_virtual_light_controls(
    hass: HomeAssistant,
) -> None:
    """The Virtual Scheduled Light's member picker and submit apply the same rule."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.other_real", "off")
    night = _scheduled_light_entry("Night", "night")
    await setup_entries(hass, night, _light_entry("Other", "other"))

    result = await hass.config_entries.options.async_init(night.entry_id)
    assert _selector_config(result, CONF_LIGHTS)["exclude_entities"] == [
        "light.night",
        "light.other_real",
    ]
    await setup_entries(hass, _light_entry("Late", "late"))
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            CONF_LIGHTS: ["light.late_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    assert result["step_id"] == "scheduled_light"
    assert result["errors"] == {CONF_LIGHTS: "light_shared"}


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_light_options_final_page_rejects_a_light_taken_meanwhile(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A light that another light's save took behind a later step is rejected."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    outer = _light_entry("Outer", "outer")
    await setup_entries(hass, hall, outer)
    settings_set = {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}

    result = await hass.config_entries.options.async_init(hall.entry_id)
    if scheduled:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.free"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
        assert result["step_id"] == "scheduled_light_outside"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], settings_set
        )
        assert result["step_id"] == "scheduled_light_inside"
    else:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                **settings_set,
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.free"],
                SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
            },
        )
        assert result["step_id"] == "light_selection"

    # Outer takes the light while Hall's last step is open.
    other = await hass.config_entries.options.async_init(outer.entry_id)
    other = await hass.config_entries.options.async_configure(
        other["flow_id"],
        {**settings_set, CONF_NAME: "Outer", CONF_LIGHTS: ["light.free"]},
    )
    assert other["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**settings_set, SECTION_STANDBY: {}}
        if scheduled
        else {CONF_TURN_ON_SELECTION_OPTION: "Cozy"},
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "light_shared"
    assert entry_settings(hall)[CONF_LIGHTS] == ["light.hall_real"]


@pytest.mark.asyncio
@pytest.mark.parametrize("taken", ["by_another_light", "by_a_group_edit", "own_id"])
@pytest.mark.parametrize(
    "last_step",
    [
        "selection",
        "entity_id",
        "wrapped_lights",
        "scheduled_inside",
        "scheduled_entity_id",
    ],
)
async def test_light_create_final_page_rejects_a_light_taken_meanwhile(
    hass: HomeAssistant, last_step: str, taken: str
) -> None:
    """A new light's last step rejects a light that another light took behind it,
    or a member group that came to name the entity ID the new light will get."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    hass.states.async_set("light.group", "off", {"entity_id": ["light.spare"]})
    if last_step.endswith("entity_id"):
        hass.states.async_set("light.new", "off")
    outer = _light_entry("Outer", "outer")
    await setup_entries(hass, outer, _light_entry("Inner", "inner"))
    member = "light.free" if taken == "by_another_light" else "light.group"
    settings_set = {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}

    result = await _start_create(hass)
    if last_step.startswith("scheduled"):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "New",
                CONF_LIGHTS: [member],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                SECTION_ADVANCED: {},
            },
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], settings_set
        )
        assert result["step_id"] == "scheduled_light_inside"
        if last_step == "scheduled_entity_id":
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {**settings_set, SECTION_STANDBY: {}}
            )
    else:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
        )
        user_input = {
            **settings_set,
            SECTION_ADVANCED: {},
            CONF_NAME: "New",
            CONF_LIGHTS: [member],
        }
        if last_step == "selection":
            user_input[SECTION_BEHAVIOR] = {
                CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]
            }
        elif last_step == "wrapped_lights":
            user_input[CONF_LIGHTS] = [member, "light.inner"]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input
        )
    expected_step = {
        "selection": "light_selection",
        "wrapped_lights": "confirm_wrapped_lights",
        "scheduled_inside": "scheduled_light_inside",
    }.get(last_step, "confirm_entity_id")
    assert result["step_id"] == expected_step

    # Outer takes the light while the new light's last step is open.
    if taken == "by_another_light":
        other = await hass.config_entries.options.async_init(outer.entry_id)
        other = await hass.config_entries.options.async_configure(
            other["flow_id"],
            {**settings_set, CONF_NAME: "Outer", CONF_LIGHTS: ["light.free"]},
        )
        assert other["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
    elif taken == "own_id":
        own_id = "light.new_2" if last_step.endswith("entity_id") else "light.new"
        hass.states.async_set(
            "light.group", "off", {"entity_id": ["light.spare", own_id]}
        )
    else:
        hass.states.async_set(
            "light.group", "off", {"entity_id": ["light.spare", "light.outer_real"]}
        )

    if last_step == "selection":
        user_input = {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    elif last_step == "scheduled_inside":
        user_input = {**settings_set, SECTION_STANDBY: {}}
    elif last_step == "wrapped_lights":
        user_input = {}
    else:
        user_input = {"next_step_id": "entity_id_proceed"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == (
        "scheduled_light" if last_step.startswith("scheduled") else "light"
    )
    assert result["errors"] == {
        CONF_LIGHTS: "light_member_cycle" if taken == "own_id" else "light_shared"
    }
    assert len(hass.config_entries.async_entries(DOMAIN)) == 3


_KEEP_ON_FINAL_PAGES = [
    "create_selection",
    "create_wrapped_lights",
    "create_entity_id",
    "scheduled_create_inside",
    "scheduled_create_entity_id",
    "options_selection",
    "options_wrapped_lights",
    "scheduled_options_inside",
    "scheduled_options_selection",
    "discovery_selection",
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "edited", ["member", "own_id", None], ids=["group_edited", "own_id", "control"]
)
@pytest.mark.parametrize("last_step", _KEEP_ON_FINAL_PAGES)
async def test_light_final_page_rechecks_a_keep_on_group_edited_behind_it(
    hass: HomeAssistant, last_step: str, edited: str | None
) -> None:
    """A keep-on group that gains the light's member, or the entity ID the light
    has or will get, behind a later step would hold it on for good, so the final
    save is rejected."""
    await _setup_night_schedule(hass)
    member = "light.subject_real"
    hass.states.async_set(member, "off")
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    hass.states.async_set("light.keep", "off", {"entity_id": ["light.spare"]})
    if last_step.endswith("entity_id"):
        hass.states.async_set("light.subject", "off")
    await setup_entries(hass, _light_entry("Inner", "inner"))
    flow = hass.config_entries.flow
    scheduled = last_step.startswith("scheduled")
    if last_step.startswith("scheduled_options"):
        entry = _scheduled_light_entry("Subject", "subject")
    elif last_step.startswith("options"):
        entry = _light_entry("Subject", "subject")
    else:
        entry = None
    if entry is not None:
        await setup_entries(hass, entry)
        flow = hass.config_entries.options
    keep_on = {SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: ["light.keep"]}}
    select = {SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]}}
    settings_set = {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    members = [member, "light.inner"] if "wrapped" in last_step else [member]

    if last_step == "discovery_selection":
        result = await _reach_discovery_select(hass, "discover_light")
        result = await flow.async_configure(
            result["flow_id"], {CONF_SELECTED_ENTITIES: [member]}
        )
        result = await flow.async_configure(
            result["flow_id"], {**settings_set, **keep_on, **select}
        )
    elif scheduled:
        if entry is None:
            result = await _start_create(hass)
            result = await flow.async_configure(
                result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
            )
            first = {SECTION_ADVANCED: {}}
        else:
            result = await flow.async_init(entry.entry_id)
            first = {CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP}
        result = await flow.async_configure(
            result["flow_id"],
            {
                **first,
                CONF_NAME: "Subject",
                CONF_LIGHTS: members,
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            },
        )
        result = await flow.async_configure(
            result["flow_id"], {**settings_set, **keep_on}
        )
        assert result["step_id"] == "scheduled_light_inside"
        if not last_step.endswith("inside"):
            inside = {**settings_set, SECTION_STANDBY: {}}
            if last_step.endswith("selection"):
                inside.update(select)
            result = await flow.async_configure(result["flow_id"], inside)
    else:
        if entry is None:
            result = await _start_create(hass)
            result = await flow.async_configure(
                result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
            )
            user_input = {SECTION_ADVANCED: {}}
        else:
            result = await flow.async_init(entry.entry_id)
            user_input = {}
        user_input.update(
            {**settings_set, **keep_on, CONF_NAME: "Subject", CONF_LIGHTS: members}
        )
        if last_step.endswith("selection"):
            user_input.update(select)
        result = await flow.async_configure(result["flow_id"], user_input)
    assert (
        result["step_id"]
        == {
            "selection": (
                "scheduled_light_selection" if scheduled else "light_selection"
            ),
            "lights": "confirm_wrapped_lights",
            "id": "confirm_entity_id",
            "inside": "scheduled_light_inside",
        }[last_step.rsplit("_", 1)[-1]]
    )

    if edited:
        # A new light whose entity ID is taken gets the next free one.
        if last_step.endswith("entity_id"):
            own_id = "light.subject_2"
        elif last_step.startswith("discovery"):
            own_id = f"{member}_2"
        else:
            own_id = "light.subject"
        added = member if edited == "member" else own_id
        hass.states.async_set(
            "light.keep", "off", {"entity_id": ["light.spare", added]}
        )
    if last_step.endswith("selection"):
        user_input = {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    elif last_step.endswith("inside"):
        user_input = {**settings_set, SECTION_STANDBY: {}}
    elif last_step.endswith("entity_id"):
        user_input = {"next_step_id": "entity_id_proceed"}
    else:
        user_input = {}
    result = await flow.async_configure(result["flow_id"], user_input)

    if not edited:
        assert result["type"] in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT)
        assert result.get("reason") in (None, "discovery_done")
        return
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "keep_on_entity_own"}
    if last_step == "discovery_selection":
        assert result["step_id"] == "discover_light_defaults"
    else:
        assert result["step_id"] == (
            "scheduled_light_outside" if scheduled else "light"
        )
    if entry is not None:
        assert CONF_KEEP_ON_ENTITIES not in entry_settings(entry)


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
@pytest.mark.parametrize("absent", ["entity_deleted", "not_set_up"])
async def test_a_light_entry_without_its_light_entity_keeps_its_lights(
    hass: HomeAssistant, scheduled: bool, absent: str
) -> None:
    """Its lights stay its own until the entry itself is deleted."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.hall_real", "off")
    hass.states.async_set("light.spare", "off")
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    if absent == "entity_deleted":
        await setup_entries(hass, hall)
        er.async_get(hass).async_remove("light.hall")
        await hass.async_block_till_done()
    else:
        hall.add_to_hass(hass)
    user_input = {
        **EMPTY_LIGHT_CREATE_SECTIONS,
        CONF_NAME: "Other",
        CONF_LIGHTS: ["light.hall_real"],
        CONF_TURN_OFF_TIMEOUT: 60,
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    assert result["errors"] == {CONF_LIGHTS: "light_shared"}
    fresh = await _start_create(hass)
    fresh = await hass.config_entries.flow.async_configure(
        fresh["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    assert "light.hall_real" in _selector_config(fresh, CONF_LIGHTS)["exclude_entities"]
    discovery = await _reach_discovery_select(hass, "discover_light")
    assert _offered_candidates(discovery) == {"light.spare"}

    assert await hass.config_entries.async_remove(hall.entry_id)
    await hass.async_block_till_done()
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY


_WRAP_FORMS = [
    "create",
    "create_selection",
    "options",
    "options_selection",
    "scheduled_create",
    "scheduled_options",
]


def _entry_named(hass: HomeAssistant, name: str) -> MockConfigEntry:
    return next(
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_NAME) == name
    )


async def _open_wrap_form(hass: HomeAssistant, form: str) -> dict:
    """Open the form that picks a light's members, for the light named Den."""
    if form.startswith(("create", "scheduled_create")):
        result = await _start_create(hass)
        return await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT
                if form.startswith("scheduled")
                else ENTITY_TYPE_LIGHT
            },
        )
    return await hass.config_entries.options.async_init(
        _entry_named(hass, "Den").entry_id
    )


async def _submit_wrap_form(
    hass: HomeAssistant,
    form: str,
    result: dict,
    lights: list[str],
    *,
    first_page_only: bool = False,
) -> dict:
    """Submit every step of a Den light form up to its save, or just the first."""
    options = "options" in form
    manager = hass.config_entries.options if options else hass.config_entries.flow
    advanced = {} if options else {SECTION_ADVANCED: {}}
    if form.startswith("scheduled"):
        shared = {
            CONF_NAME: "Den",
            CONF_LIGHTS: lights,
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            **advanced,
        }
        if options:
            shared[CONF_SCHEDULE_END_ACTION] = SCHEDULE_END_ACTION_KEEP
        result = await manager.async_configure(result["flow_id"], shared)
        if first_page_only:
            return result
        result = await manager.async_configure(
            result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
        )
        return await manager.async_configure(
            result["flow_id"],
            {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60},
        )
    user_input = {
        **EMPTY_LIGHT_SECTIONS,
        **advanced,
        CONF_NAME: "Den",
        CONF_LIGHTS: lights,
        CONF_TURN_OFF_TIMEOUT: 60,
    }
    if form.endswith("selection"):
        user_input[SECTION_BEHAVIOR] = {
            CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]
        }
    result = await manager.async_configure(result["flow_id"], user_input)
    if first_page_only:
        return result
    if form.endswith("selection"):
        assert result["step_id"] == "light_selection"
        result = await manager.async_configure(
            result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
        )
    return result


async def _setup_wrap_test(hass: HomeAssistant, form: str) -> None:
    """Set up Other to wrap and, for a Configure form, the light Den itself."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    entries = [_light_entry("Other", "other")]
    if "options" in form:
        entries.append(
            _scheduled_light_entry("Den", "den")
            if form.startswith("scheduled")
            else _light_entry("Den", "den")
        )
    await setup_entries(hass, *entries)


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _WRAP_FORMS)
async def test_light_forms_point_out_a_wrapped_virtual_light(
    hass: HomeAssistant, form: str
) -> None:
    """The step names the virtual light, after every other step, and saves
    exactly what the same form saves for a real light."""
    await _setup_wrap_test(hass, form)
    options = "options" in form

    result = await _open_wrap_form(hass, form)
    result = await _submit_wrap_form(hass, form, result, ["light.free"])
    assert result["type"] == FlowResultType.CREATE_ENTRY
    plain = result["data"] if options else dict(result["result"].data)
    if not options:
        await hass.config_entries.async_remove(result["result"].entry_id)
    await settle(hass)

    result = await _open_wrap_form(hass, form)
    result = await _submit_wrap_form(hass, form, result, ["light.other"])
    assert result["step_id"] == "confirm_wrapped_lights"
    assert result["description_placeholders"] == {"lights": "Other"}
    assert result["data_schema"].schema == {}
    result = await _pass_wrapped_lights(hass, result, options=options)

    assert result["type"] == FlowResultType.CREATE_ENTRY
    saved = result["data"] if options else dict(result["result"].data)
    assert saved == {**plain, CONF_LIGHTS: ["light.other"]}
    if form.endswith("selection"):
        assert saved[CONF_TURN_ON_SELECTION_OPTION] == "Cozy"


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _WRAP_FORMS)
@pytest.mark.parametrize("member", ["real", "group"])
async def test_light_forms_skip_the_page_for_real_lights_and_groups(
    hass: HomeAssistant, form: str, member: str
) -> None:
    """Only a virtual light keeps a timer of its own."""
    await _setup_wrap_test(hass, form)
    hass.states.async_set("light.free", "off")
    hass.states.async_set("light.group", "off", {"entity_id": ["light.free"]})

    result = await _open_wrap_form(hass, form)
    result = await _submit_wrap_form(hass, form, result, [f"light.{member}"])
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_light_options_point_out_only_a_newly_wrapped_light(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A save that keeps a wrapped light goes straight through; one that adds
    another names just the new one."""
    form = "scheduled_options" if scheduled else "options"
    await _setup_wrap_test(hass, form)
    await setup_entries(hass, _light_entry("Third", "third"))
    den = _entry_named(hass, "Den")
    hass.config_entries.async_update_entry(
        den, options={**entry_settings(den), CONF_LIGHTS: ["light.other"]}
    )
    await settle(hass)

    result = await _open_wrap_form(hass, form)
    result = await _submit_wrap_form(hass, form, result, ["light.other"])
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await settle(hass)

    result = await _open_wrap_form(hass, form)
    result = await _submit_wrap_form(hass, form, result, ["light.other", "light.third"])
    assert result["step_id"] == "confirm_wrapped_lights"
    assert result["description_placeholders"] == {"lights": "Third"}
    result = await _pass_wrapped_lights(hass, result)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_LIGHTS] == ["light.other", "light.third"]


@pytest.mark.asyncio
async def test_light_create_points_out_a_wrapped_light_once(
    hass: HomeAssistant,
) -> None:
    """Going back from the Entity ID already exists step does not show the
    step again."""
    await _setup_wrap_test(hass, "create")
    hass.states.async_set("light.den", "off")

    result = await _open_wrap_form(hass, "create")
    result = await _submit_wrap_form(hass, "create", result, ["light.other"])
    result = await _pass_wrapped_lights(hass, result, options=False)
    assert result["step_id"] == "confirm_entity_id"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_change"}
    )
    assert result["step_id"] == "light"

    result = await _submit_wrap_form(hass, "create", result, ["light.other"])
    assert result["step_id"] == "confirm_entity_id"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_proceed"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["result"].data[CONF_LIGHTS] == ["light.other"]


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _WRAP_FORMS)
@pytest.mark.parametrize("change", ["removed", "entity_id_changed"])
@pytest.mark.allow_warning_log
async def test_wrapped_light_page_follows_a_light_changed_while_open(
    hass: HomeAssistant, form: str, change: str
) -> None:
    """A wrapped light deleted behind the step is rejected as on any last step;
    one whose entity ID changed is saved under the new one without the
    step again."""
    await _setup_wrap_test(hass, form)
    options = "options" in form
    result = await _open_wrap_form(hass, form)
    result = await _submit_wrap_form(hass, form, result, ["light.other"])
    assert result["step_id"] == "confirm_wrapped_lights"

    other = _entry_named(hass, "Other")
    if change == "removed":
        await hass.config_entries.async_remove(other.entry_id)
    else:
        er.async_get(hass).async_update_entity(
            "light.other", new_entity_id="light.new_id"
        )
    await settle(hass)
    result = await _pass_wrapped_lights(hass, result, options=options)
    await settle(hass)

    if change == "entity_id_changed":
        assert result["type"] == FlowResultType.CREATE_ENTRY
        saved = result["data"] if options else result["result"].data
        assert saved[CONF_LIGHTS] == ["light.new_id"]
    elif options:
        assert result["type"] == FlowResultType.ABORT
        assert result["reason"] == "reference_removed"
    else:
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == (
            "scheduled_light" if form.startswith("scheduled") else "light"
        )
        assert result["errors"] == {"base": "reference_removed"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "form", ["create", "options", "scheduled_create", "scheduled_options"]
)
@pytest.mark.parametrize("nesting", ["group", "group_in_a_group"])
async def test_light_forms_reject_a_group_holding_a_virtual_light(
    hass: HomeAssistant, form: str, nesting: str
) -> None:
    """Through a group, the virtual light's own timer would pass for a person,
    so the form asks for the group's lights directly."""
    await _setup_wrap_test(hass, form)
    hass.states.async_set("light.lamp", "off")
    hass.states.async_set("light.living", "off", {"entity_id": ["light.lamp"]})
    hass.states.async_set("light.upstairs", "off", {"entity_id": ["light.living"]})
    group = "light.living" if nesting == "group" else "light.upstairs"

    result = await _open_wrap_form(hass, form)
    assert group not in _selector_config(result, CONF_LIGHTS)["exclude_entities"]
    # The group takes in the virtual light while the form is open.
    hass.states.async_set(
        "light.living", "off", {"entity_id": ["light.lamp", "light.other"]}
    )
    result = await _submit_wrap_form(hass, form, result, [group], first_page_only=True)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_group_virtual"}
    excluded = _selector_config(result, CONF_LIGHTS)["exclude_entities"]
    assert {"light.living", "light.upstairs"} <= set(excluded)
    assert "light.lamp" not in excluded
    assert "light.other" not in excluded

    result = await _submit_wrap_form(hass, form, result, ["light.lamp", "light.other"])
    result = await _pass_wrapped_lights(hass, result, options="options" in form)
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["options_selection", "scheduled_options"])
async def test_light_options_final_page_rejects_a_group_given_a_virtual_light(
    hass: HomeAssistant, form: str
) -> None:
    """A group that came to hold a virtual light behind a later step is rejected."""
    await _setup_wrap_test(hass, form)
    hass.states.async_set("light.lamp", "off")
    hass.states.async_set("light.living", "off", {"entity_id": ["light.lamp"]})
    den = _entry_named(hass, "Den")
    stored = entry_settings(den)[CONF_LIGHTS]
    result = await _open_wrap_form(hass, form)
    manager = hass.config_entries.options
    if form == "scheduled_options":
        result = await manager.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Den",
                CONF_LIGHTS: ["light.living"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
        result = await manager.async_configure(
            result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
        )
        assert result["step_id"] == "scheduled_light_inside"
        last_step = {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    else:
        result = await manager.async_configure(
            result["flow_id"],
            {
                **EMPTY_LIGHT_SECTIONS,
                CONF_NAME: "Den",
                CONF_LIGHTS: ["light.living"],
                CONF_TURN_OFF_TIMEOUT: 60,
                SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
            },
        )
        assert result["step_id"] == "light_selection"
        last_step = {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}

    hass.states.async_set(
        "light.living", "off", {"entity_id": ["light.lamp", "light.other"]}
    )
    result = await manager.async_configure(result["flow_id"], last_step)
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "light_group_virtual"
    assert entry_settings(den)[CONF_LIGHTS] == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("nesting", ["group", "group_in_a_group"])
async def test_discovery_skips_a_group_holding_a_virtual_light(
    hass: HomeAssistant, nesting: str
) -> None:
    """Discovery offers the group's lights, not the group."""
    await setup_entries(hass, _light_entry("Other", "other"))
    hass.states.async_set("light.lamp", "off")
    hass.states.async_set("light.plain", "off", {"entity_id": ["light.lamp"]})
    hass.states.async_set(
        "light.living", "off", {"entity_id": ["light.lamp", "light.other"]}
    )
    if nesting == "group_in_a_group":
        hass.states.async_set("light.living", "off", {"entity_id": ["light.lamp"]})
        hass.states.async_set(
            "light.inner_group", "off", {"entity_id": ["light.other"]}
        )
        hass.states.async_set(
            "light.upstairs", "off", {"entity_id": ["light.inner_group"]}
        )

    result = await _reach_discovery_select(hass, "discover_light")
    options = _selector_config(result, CONF_SELECTED_ENTITIES)["options"]
    offered = {option["value"] for option in options}
    assert {"light.lamp", "light.plain"} <= offered
    assert not offered & {"light.living", "light.upstairs", "light.inner_group"} - (
        {"light.living"} if nesting == "group_in_a_group" else set()
    )


@pytest.mark.asyncio
async def test_discovery_skips_a_light_another_virtual_light_controls_through_a_group(
    hass: HomeAssistant,
) -> None:
    """A bulb in a group that a virtual light controls, and a group around a bulb that a
    virtual light controls, both already belong to that virtual light."""
    hass.states.async_set("light.bulb", "off")
    hass.states.async_set("light.taken", "off", {"entity_id": ["light.bulb"]})
    hass.states.async_set("light.lamp", "off")
    hass.states.async_set("light.around", "off", {"entity_id": ["light.lamp"]})
    owner = _light_entry("Owner", "owner")
    owner.data[CONF_LIGHTS][:] = ["light.taken"]
    keeper = _light_entry("Keeper", "keeper")
    keeper.data[CONF_LIGHTS][:] = ["light.lamp"]
    hass.states.async_set("light.free", "off")
    await setup_entries(hass, owner, keeper)

    result = await _reach_discovery_select(hass, "discover_light")
    options = _selector_config(result, CONF_SELECTED_ENTITIES)["options"]
    offered = {option["value"] for option in options}
    assert "light.free" in offered
    assert not offered & {"light.bulb", "light.taken", "light.around", "light.lamp"}


def _overlap_lights(hass: HomeAssistant) -> None:
    """Bulb and Lamp, Kitchen around Bulb, Both around the two, and Porch
    around a light that is no candidate."""
    for entity_id, name, members in (
        ("light.bulb", "Bulb", None),
        ("light.lamp", "Lamp", None),
        ("light.kitchen", "Kitchen", ["light.bulb"]),
        ("light.both", "Both", ["light.bulb", "light.lamp"]),
        ("light.porch", "Porch", ["light.not_here"]),
    ):
        attrs = {"friendly_name": name}
        if members:
            attrs["entity_id"] = members
        hass.states.async_set(entity_id, "off", attrs)


@pytest.mark.asyncio
async def test_discovery_preselects_no_two_picks_that_share_a_light(
    hass: HomeAssistant,
) -> None:
    """Every candidate is offered, but a group whose lights are ticked is not."""
    _overlap_lights(hass)

    result = await _reach_discovery_select(hass, "discover_light")
    options = _selector_config(result, CONF_SELECTED_ENTITIES)["options"]
    assert {o["value"] for o in options} == {
        "light.bulb",
        "light.lamp",
        "light.kitchen",
        "light.both",
        "light.porch",
    }
    assert _offered_candidates(result) == {"light.bulb", "light.lamp", "light.porch"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("picks", "names"),
    [
        (["light.bulb", "light.kitchen"], {"first": "Bulb", "second": "Kitchen"}),
        (["light.kitchen", "light.both"], {"first": "Kitchen", "second": "Both"}),
    ],
    ids=["a_light_and_its_group", "two_groups_sharing_a_light"],
)
async def test_discovery_rejects_two_picks_that_share_a_light(
    hass: HomeAssistant, picks: list[str], names: dict[str, str]
) -> None:
    """Each pick becomes its own regular Virtual Light, and two would fight over the
    shared light, so the checklist names them and keeps the ticks."""
    _overlap_lights(hass)
    result = await _reach_discovery_select(hass, "discover_light")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: picks}
    )
    assert result["step_id"] == "discover_light_select"
    assert result["errors"] == {"base": "discovery_picks_overlap"}
    assert result["description_placeholders"] == names
    assert _offered_candidates(result) == set(picks)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: picks[1:]}
    )
    assert result["step_id"] == "discover_light_defaults"


def _light_entry_count(hass: HomeAssistant) -> int:
    return sum(
        entry_settings(e)[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT
        for e in hass.config_entries.async_entries(DOMAIN)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("last_step", ["defaults", "selection"])
@pytest.mark.parametrize(
    ("picks", "edited", "members"),
    [
        (["light.bulb", "light.porch"], "light.porch", ["light.bulb"]),
        (["light.kitchen", "light.porch"], "light.porch", ["light.bulb"]),
    ],
    ids=["a_group_gains_a_picked_light", "two_groups_come_to_share_a_light"],
)
async def test_discovery_rechecks_picks_a_group_edit_made_overlap(
    hass: HomeAssistant,
    picks: list[str],
    edited: str,
    members: list[str],
    last_step: str,
) -> None:
    """A group edited behind a later step sends the flow back to the checklist."""
    _overlap_lights(hass)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: picks}
    )
    assert result["step_id"] == "discover_light_defaults"
    defaults = dict(EMPTY_LIGHT_SECTIONS)
    if last_step == "selection":
        defaults[SECTION_BEHAVIOR] = {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]}
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], defaults
        )
        assert result["step_id"] == "light_selection"

    hass.states.async_set(edited, "off", {"entity_id": members})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
        if last_step == "selection"
        else defaults,
    )
    assert result["step_id"] == "discover_light_select"
    assert result["errors"] == {"base": "discovery_picks_overlap"}
    assert _offered_candidates(result) == set(picks)
    assert _light_entry_count(hass) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("first", "second", "created"),
    [
        ("light.bulb", "light.kitchen", 1),
        ("light.kitchen", "light.bulb", 1),
        ("light.kitchen", "light.both", 1),
        ("light.bulb", "light.porch", 2),
    ],
    ids=[
        "a_light_then_its_group",
        "a_group_then_its_light",
        "two_groups_sharing_a_light",
        "control_no_shared_light",
    ],
)
async def test_light_discoveries_submitted_together_do_not_share_a_light(
    hass: HomeAssistant, first: str, second: str, created: int
) -> None:
    """A light that a picked group contains is reserved like the group itself."""
    _overlap_lights(hass)
    flows = []
    for pick in (first, second):
        result = await _reach_discovery_select(hass, "discover_light")
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_SELECTED_ENTITIES: [pick]}
        )
        assert result["step_id"] == "discover_light_defaults"
        flows.append(result["flow_id"])

    results = await asyncio.gather(
        *(
            hass.config_entries.flow.async_configure(flow, dict(EMPTY_LIGHT_SECTIONS))
            for flow in flows
        )
    )
    await hass.async_block_till_done()

    assert sum(int(r["description_placeholders"]["count"]) for r in results) == created
    assert _light_entry_count(hass) == created
    assert not hass.data[DATA_DISCOVERY_RESERVED]


@pytest.mark.asyncio
@pytest.mark.parametrize("create_first", [False, True])
@pytest.mark.parametrize("pick", ["light.bulb", "light.kitchen"])
async def test_light_create_and_discovery_submitted_together_share_no_light(
    hass: HomeAssistant, pick: str, create_first: bool
) -> None:
    """Whichever is submitted first gets the light; the other leaves it alone."""
    _overlap_lights(hass)
    discovery = await _reach_discovery_select(hass, "discover_light")
    discovery = await hass.config_entries.flow.async_configure(
        discovery["flow_id"], {CONF_SELECTED_ENTITIES: [pick]}
    )
    create = await _start_create(hass)
    create = await hass.config_entries.flow.async_configure(
        create["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )

    submissions = [
        hass.config_entries.flow.async_configure(
            discovery["flow_id"], dict(EMPTY_LIGHT_SECTIONS)
        ),
        hass.config_entries.flow.async_configure(
            create["flow_id"],
            {
                **EMPTY_LIGHT_CREATE_SECTIONS,
                CONF_NAME: "Created",
                CONF_LIGHTS: ["light.bulb"],
                CONF_TURN_OFF_TIMEOUT: 60,
            },
        ),
    ]
    if create_first:
        submissions.reverse()
    results = await asyncio.gather(*submissions)
    await hass.async_block_till_done()

    discovered, created = reversed(results) if create_first else results
    if create_first:
        assert created["type"] == FlowResultType.CREATE_ENTRY
        assert discovered["reason"] == "discovery_done_skipped"
    else:
        assert discovered["description_placeholders"]["count"] == "1"
        assert created["errors"] == {CONF_LIGHTS: "light_shared"}
    assert _light_entry_count(hass) == 1


@pytest.mark.asyncio
async def test_light_options_reject_own_keep_on_entities(
    hass: HomeAssistant,
) -> None:
    """A light can't be kept on by its own light or Auto-off switch."""
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)

    result = await hass.config_entries.options.async_init(hall.entry_id)
    assert _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ] == ["event.hall_events", "light.hall", "switch.hall_auto_off"]
    # A stale form still knows the switch by its former entity ID.
    er.async_get(hass).async_update_entity(
        "switch.hall_auto_off", new_entity_id="switch.hall_hold"
    )
    await hass.async_block_till_done()
    result = await _submit_light_options(
        hass,
        result,
        ["light.hall_real"],
        {CONF_KEEP_ON_ENTITIES: ["input_boolean.guest_mode", "switch.hall_hold"]},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "keep_on_entity_own"}


@pytest.mark.asyncio
async def test_scheduled_light_options_reject_own_keep_on_entities(
    hass: HomeAssistant,
) -> None:
    """A Virtual Scheduled Light's inside and outside settings apply the same keep-on
    rule."""
    await _setup_night_schedule(hass)
    night = _scheduled_light_entry("Night", "night")
    await setup_entries(hass, night)

    result = await hass.config_entries.options.async_init(night.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            CONF_LIGHTS: ["light.night_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ] == ["event.night_events", "light.night", "switch.night_auto_off"]
    er.async_get(hass).async_update_entity(
        "switch.night_auto_off", new_entity_id="switch.night_hold"
    )
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: ["switch.night_hold"]},
            CONF_TURN_OFF_TIMEOUT: 60,
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert result["errors"] == {"base": "keep_on_entity_own"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ] == ["event.night_events", "light.night", "switch.night_hold"]


@pytest.mark.asyncio
async def test_light_options_stored_own_keep_on_entity_gets_friendly_error(
    hass: HomeAssistant,
) -> None:
    """A keep-on entity stored before the check stays selectable, so the
    submit check can name it instead of the schema rejecting the form."""
    hall = _light_entry(
        "Hall", "hall", **{CONF_KEEP_ON_ENTITIES: ["switch.hall_auto_off"]}
    )
    await setup_entries(hass, hall)

    result = await hass.config_entries.options.async_init(hall.entry_id)
    assert _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ] == ["event.hall_events", "light.hall"]
    result = await _submit_light_options(
        hass,
        result,
        ["light.hall_real"],
        {CONF_KEEP_ON_ENTITIES: ["switch.hall_auto_off"]},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "keep_on_entity_own"}


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
@pytest.mark.allow_warning_log
async def test_light_options_stored_member_cycle_gets_friendly_error(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """A member cycle stored before the check is reported, not a schema error."""
    await _setup_night_schedule(hass)
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    outer = _light_entry("Outer", "outer")
    hall.data[CONF_LIGHTS][:] = ["light.outer"]
    outer.data[CONF_LIGHTS][:] = ["light.hall"]
    await setup_entries(hass, hall, outer)

    result = await hass.config_entries.options.async_init(hall.entry_id)
    assert _selector_config(result, CONF_LIGHTS)["exclude_entities"] == ["light.hall"]
    if scheduled:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.outer"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
    else:
        result = await _submit_light_options(hass, result, ["light.outer"])
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_member_cycle"}


@pytest.mark.asyncio
async def test_scheduled_light_options_stored_own_keep_on_entity_gets_friendly_error(
    hass: HomeAssistant,
) -> None:
    """Each settings form keeps a stored own keep-on entity selectable."""
    await _setup_night_schedule(hass)
    night = _scheduled_light_entry("Night", "night")
    night.data[CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_KEEP_ON_ENTITIES] = [
        "switch.night_auto_off"
    ]
    await setup_entries(hass, night)

    result = await hass.config_entries.options.async_init(night.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night",
            CONF_LIGHTS: ["light.night_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ] == ["event.night_events", "light.night"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: ["switch.night_auto_off"]},
            CONF_TURN_OFF_TIMEOUT: 60,
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert result["errors"] == {"base": "keep_on_entity_own"}

    # The inside settings store none, so the switch is excluded there.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ] == ["event.night_events", "light.night", "switch.night_auto_off"]


# ---------------------------------------------------------------------------
# Submit checks shared by every form that edits a Virtual Light's settings
# ---------------------------------------------------------------------------

SUBJECT_MEMBER = "light.subject_real"
_ALL_MODES = ["rgb", "color_temp"]

# case: (member color modes, member features, settings submitted, error)
_SHARED_LIGHT_CASES = {
    "turn_off_timeout": (
        _ALL_MODES,
        LightEntityFeature.TRANSITION,
        {
            CONF_TURN_OFF_TIMEOUT: 20,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
        {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"},
    ),
    # A maintain occupancy sensor's visits feed the turn-off timer the same way.
    "maintain_timeout": (
        _ALL_MODES,
        LightEntityFeature.TRANSITION,
        {
            CONF_TURN_OFF_TIMEOUT: 20,
            SECTION_SENSORS: {
                CONF_MAINTAIN_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"
            },
        },
        {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"},
    ),
    "stage_transition": (
        _ALL_MODES,
        LightEntityFeature.TRANSITION,
        {SECTION_WARNING: {CONF_EFFECT_DURATION: 10, CONF_EFFECT_TRANSITION: 11}},
        {"base": "effect_transition_too_long"},
    ),
    "color_conflict": (
        _ALL_MODES,
        LightEntityFeature.TRANSITION,
        {
            SECTION_BEHAVIOR: {
                CONF_AUTO_ON_COLOR_TEMP: 3000,
                CONF_AUTO_ON_RGB_COLOR: [255, 0, 0],
            }
        },
        {"base": "auto_on_color_conflict"},
    ),
    "transition_support": (
        _ALL_MODES,
        0,
        {SECTION_BEHAVIOR: {CONF_AUTO_ON_TRANSITION: 2}},
        {"base": "transition_unsupported"},
    ),
    "color_support": (
        ["brightness"],
        LightEntityFeature.TRANSITION,
        {SECTION_BEHAVIOR: {CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]}},
        {"base": "color_unsupported"},
    ),
    "brightness_support": (
        ["onoff"],
        LightEntityFeature.TRANSITION,
        {SECTION_BEHAVIOR: {CONF_AUTO_ON_BRIGHTNESS: 60}},
        {"base": "brightness_unsupported"},
    ),
}
# Discovery gives every pick its own entry, so it names the pick that fails.
_PICK_CASES = {"transition_support", "color_support", "brightness_support"}


async def _reach_light_settings_form(hass: HomeAssistant, form: str) -> dict:
    """Open one of the forms that edit a Virtual Light's settings."""
    if form == "create":
        result = await _start_create(hass)
        return await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
        )
    if form == "options":
        entry = _light_entry("Subject", "subject")
        await setup_entries(hass, entry)
        return await hass.config_entries.options.async_init(entry.entry_id)
    if form == "scheduled_create":
        result = await _start_create(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
        )
        return await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Subject",
                CONF_LIGHTS: [SUBJECT_MEMBER],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                SECTION_ADVANCED: {},
            },
        )
    if form == "scheduled_options":
        entry = _scheduled_light_entry("Subject", "subject")
        await setup_entries(hass, entry)
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Subject",
                CONF_LIGHTS: [SUBJECT_MEMBER],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
        # The inside settings, so the two Virtual Scheduled Light forms cover both
        # settings sets.
        return await hass.config_entries.options.async_configure(
            result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
        )
    result = await _reach_discovery_select(hass, "discover_light")
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: [SUBJECT_MEMBER]}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("case", list(_SHARED_LIGHT_CASES))
@pytest.mark.parametrize(
    "form", ["create", "options", "scheduled_create", "scheduled_options", "discovery"]
)
async def test_light_settings_forms_share_submit_checks(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, form: str, case: str
) -> None:
    """Every form that edits a light's settings rejects the same mistakes."""
    modes, features, settings, expected = _SHARED_LIGHT_CASES[case]
    hass.states.async_set(
        SUBJECT_MEMBER,
        "off",
        {"supported_color_modes": modes, "supported_features": features},
    )
    await _setup_night_schedule(hass)
    await setup_entries(hass, occupancy_entry)
    result = await _reach_light_settings_form(hass, form)
    step_id = result["step_id"]

    submitted = {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300, **settings}
    if form in ("create", "options"):
        submitted.update({CONF_NAME: "Subject", CONF_LIGHTS: [SUBJECT_MEMBER]})
    if form == "create":
        submitted[SECTION_ADVANCED] = {}
    configure = (
        hass.config_entries.options.async_configure
        if form.endswith("options")
        else hass.config_entries.flow.async_configure
    )
    if form == "scheduled_options":
        submitted[SECTION_STANDBY] = {}  # it reaches the inside form
    result = await configure(result["flow_id"], submitted)

    if form == "discovery" and case in _PICK_CASES:
        expected = {"base": f"{expected['base']}_pick"}
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == step_id
    assert result["errors"] == expected


@pytest.mark.asyncio
async def test_combined_schedule_options_validate_inputs(
    hass: HomeAssistant,
    schedule_entry: MockConfigEntry,
    occupancy_entry: MockConfigEntry,
) -> None:
    """The options form applies the create form's input rules."""
    combined = _combined_schedule_entry("Bedside", ["binary_sensor.test_schedule"])
    await setup_entries(hass, schedule_entry, combined)
    result = await hass.config_entries.options.async_init(combined.entry_id)
    base = {
        CONF_NAME: "Bedside",
        CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ANY,
        CONF_SCHEDULE_INVERT: False,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**base, CONF_SCHEDULE_INPUTS: []}
    )
    assert result["errors"] == {CONF_SCHEDULE_INPUTS: "schedule_inputs_required"}

    # Created after the form was rendered, so only the submit check stops it.
    await setup_entries(hass, occupancy_entry)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**base, CONF_SCHEDULE_INPUTS: ["binary_sensor.test_occupancy"]},
    )
    assert result["errors"] == {CONF_SCHEDULE_INPUTS: "schedule_sensor_not_schedule"}


async def _raise_occupancy_timeout(
    hass: HomeAssistant, entry: MockConfigEntry, seconds: int
) -> None:
    """Edit the occupancy fixture's timeout; no saved light references it yet."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: seconds,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


_TOO_SHORT = {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}


@pytest.mark.asyncio
async def test_light_selection_step_rejects_timeout_raised_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A sensor's occupancy timeout raised behind the create flow's selection step
    sends the user back to the light form with the timeout error."""
    await setup_entries(hass, occupancy_entry)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    form = {
        **EMPTY_LIGHT_CREATE_SECTIONS,
        CONF_NAME: "Hall",
        CONF_LIGHTS: ["light.hall_real"],
        CONF_TURN_OFF_TIMEOUT: 60,
        SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
    }
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], form)
    assert result["step_id"] == "light_selection"

    await _raise_occupancy_timeout(hass, occupancy_entry, 120)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "light"
    assert result["errors"] == _TOO_SHORT

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**form, CONF_TURN_OFF_TIMEOUT: 120}
    )
    assert result["step_id"] == "light_selection"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Cozy"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TURN_OFF_TIMEOUT] == 120


@pytest.mark.asyncio
async def test_scheduled_light_inside_page_rejects_timeout_raised_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A sensor's occupancy timeout raised while the inside form is open sends the user
    back to the outside form that references the sensor."""
    await _setup_night_schedule(hass)
    await setup_entries(hass, occupancy_entry)
    outside = {
        **EMPTY_LIGHT_SECTIONS,
        CONF_TURN_OFF_TIMEOUT: 60,
        SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
    }
    inside = {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], outside)
    assert result["step_id"] == "scheduled_light_inside"

    await _raise_occupancy_timeout(hass, occupancy_entry, 120)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], inside)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "scheduled_light_outside"
    assert result["errors"] == _TOO_SHORT

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**outside, CONF_TURN_OFF_TIMEOUT: 120}
    )
    assert result["step_id"] == "scheduled_light_inside"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], inside)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 120


@pytest.mark.asyncio
async def test_entity_id_already_exists_rejects_timeout_raised_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A sensor's occupancy timeout raised while the Entity ID already exists
    step is open sends the user back to the light form."""
    await setup_entries(hass, occupancy_entry)
    hass.states.async_set("light.hall", "off")  # the name-derived entity ID is taken
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["type"] == FlowResultType.MENU
    assert result["step_id"] == "confirm_entity_id"

    await _raise_occupancy_timeout(hass, occupancy_entry, 120)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_proceed"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "light"
    assert result["errors"] == _TOO_SHORT


@pytest.mark.asyncio
async def test_discovery_selection_step_rejects_timeout_raised_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """A sensor's occupancy timeout raised behind the discovery selection step sends
    the user back to the shared defaults form."""
    await setup_entries(hass, occupancy_entry)
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    hass.states.async_set("select.desk_preset", "Relax", {"options": ["Relax"]})
    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
            SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.desk_preset"]},
        },
    )
    assert result["step_id"] == "light_selection"

    await _raise_occupancy_timeout(hass, occupancy_entry, 120)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TURN_ON_SELECTION_OPTION: "Relax"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_light_defaults"
    assert result["errors"] == _TOO_SHORT
    assert not [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(entry).get(CONF_LIGHTS) == ["light.desk"]
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
async def test_light_options_final_page_rejects_timeout_raised_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, scheduled: bool
) -> None:
    """A light newly referencing a sensor does not reference it in storage yet, so the
    sensor's occupancy timeout can be raised behind the light's last step: the save is
    rejected with the timeout error on the referencing form."""
    await _setup_night_schedule(hass)
    hass.states.async_set("select.scene", "Cozy", {"options": ["Cozy"]})
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    await setup_entries(hass, occupancy_entry, hall)
    referencing = {
        **EMPTY_LIGHT_SECTIONS,
        CONF_TURN_OFF_TIMEOUT: 60,
        SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
    }

    result = await hass.config_entries.options.async_init(hall.entry_id)
    if scheduled:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.hall_real"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], referencing
        )
        assert result["step_id"] == "scheduled_light_inside"
    else:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                **referencing,
                CONF_NAME: "Hall",
                CONF_LIGHTS: ["light.hall_real"],
                SECTION_BEHAVIOR: {CONF_TURN_ON_SELECTION_ENTITIES: ["select.scene"]},
            },
        )
        assert result["step_id"] == "light_selection"

    await _raise_occupancy_timeout(hass, occupancy_entry, 120)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
        if scheduled
        else {CONF_TURN_ON_SELECTION_OPTION: "Cozy"},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "scheduled_light_outside" if scheduled else "light"
    assert result["errors"] == _TOO_SHORT
    settings = entry_settings(hall)
    if scheduled:
        settings = settings[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert CONF_OCCUPANCY_SENSOR not in settings


async def _reach_scheduled_light_inside(hass: HomeAssistant) -> dict:
    """Create a Virtual Scheduled Light up to its inside-schedule form."""
    await _setup_night_schedule(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Porch",
            CONF_LIGHTS: ["light.porch_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert SECTION_STANDBY not in {str(key) for key in result["data_schema"].schema}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 30}
    )
    assert result["step_id"] == "scheduled_light_inside"
    return result


@pytest.mark.asyncio
async def test_scheduled_light_inside_form_stores_standby(
    hass: HomeAssistant,
) -> None:
    """Only the inside-schedule form offers standby; its values are stored flat."""
    result = await _reach_scheduled_light_inside(hass)
    assert SECTION_STANDBY in {str(key) for key in result["data_schema"].schema}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 30,
            SECTION_STANDBY: {
                CONF_STANDBY_BRIGHTNESS: 1,
                CONF_STANDBY_COLOR_MODE: COLOR_MODE_TEMP,
                CONF_STANDBY_COLOR_TEMP: 2222,
                CONF_STANDBY_RGB_COLOR: [255, 0, 0],
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    inside = result["data"][CONF_INSIDE_SCHEDULE_SETTINGS]
    assert inside[CONF_STANDBY_BRIGHTNESS] == 1
    assert inside[CONF_STANDBY_COLOR_TEMP] == 2222
    assert CONF_STANDBY_RGB_COLOR not in inside
    assert CONF_STANDBY_COLOR_MODE not in inside
    assert not set(STANDBY_KEYS) & set(result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("hour", "state"), [(12, "off"), (22, "on")], ids=["outside", "inside"]
)
async def test_scheduled_light_created_with_standby_starts_by_its_schedule(
    hass: HomeAssistant, freezer, hour: int, state: str
) -> None:
    """A light created inside its schedule window comes straight on at standby."""
    freezer.move_to(f"2026-01-14 {hour}:00:00-08:00")
    result = await _reach_scheduled_light_inside(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 30,
            SECTION_STANDBY: {CONF_STANDBY_BRIGHTNESS: 1},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.night_schedule").state == state
    assert hass.states.get("light.porch").state == state


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("standby", "error"),
    [
        ({CONF_STANDBY_COLOR_TEMP: 2222}, "standby_color_requires_brightness"),
        (
            {
                CONF_STANDBY_BRIGHTNESS: 1,
                CONF_STANDBY_COLOR_TEMP: 2222,
                CONF_STANDBY_RGB_COLOR: [255, 0, 0],
            },
            "standby_color_conflict",
        ),
    ],
)
async def test_scheduled_light_standby_validation(
    hass: HomeAssistant, standby: dict, error: str
) -> None:
    """A standby color needs the brightness that enables standby, and one color."""
    result = await _reach_scheduled_light_inside(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 30,
            SECTION_STANDBY: standby,
        },
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert result["errors"] == {"base": error}


@pytest.mark.asyncio
async def test_scheduled_light_standby_needs_a_dimmable_light(
    hass: HomeAssistant,
) -> None:
    """A standby brightness is rejected when no member can dim."""
    hass.states.async_set(
        "light.porch_real", "off", {"supported_color_modes": ["onoff"]}
    )
    result = await _reach_scheduled_light_inside(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 30,
            SECTION_STANDBY: {CONF_STANDBY_BRIGHTNESS: 1},
        },
    )
    assert result["errors"] == {"base": "brightness_unsupported"}


@pytest.mark.asyncio
async def test_scheduled_light_options_prefill_and_clear_standby(
    hass: HomeAssistant,
) -> None:
    """Editing shows the stored standby, and blanking it turns standby off."""
    await _setup_night_schedule(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **_scheduled_light_entry("Porch", "porch").data,
            CONF_INSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_STANDBY_BRIGHTNESS: 5,
                CONF_STANDBY_RGB_COLOR: [255, 120, 0],
            },
        },
    )
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Porch",
            CONF_LIGHTS: ["light.porch_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert _suggested_values(result["data_schema"])[SECTION_STANDBY] == {
        CONF_STANDBY_BRIGHTNESS: 5,
        CONF_STANDBY_COLOR_MODE: COLOR_MODE_RGB,
        CONF_STANDBY_RGB_COLOR: [255, 120, 0],
    }

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_STANDBY: {
                CONF_STANDBY_COLOR_MODE: COLOR_MODE_NONE,
                CONF_STANDBY_RGB_COLOR: [255, 120, 0],
            },
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    inside = entry_settings(entry)[CONF_INSIDE_SCHEDULE_SETTINGS]
    assert not set(STANDBY_KEYS) & set(inside)


@pytest.mark.asyncio
async def test_conversion_to_schedule_gated_drops_standby(hass: HomeAssistant) -> None:
    """A schedule-gated light has no standby, so conversion leaves none behind."""
    await _setup_night_schedule(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **_scheduled_light_entry("Porch", "porch").data,
            CONF_INSIDE_SCHEDULE_SETTINGS: {
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_AUTO_ON_BRIGHTNESS: 100,
                CONF_STANDBY_BRIGHTNESS: 1,
                CONF_STANDBY_COLOR_TEMP: 2222,
            },
        },
    )
    await setup_entries(hass, entry)

    await _convert(hass, "convert_to_regular", "light.porch")
    cfg = entry_settings(entry)
    assert cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT
    assert cfg[CONF_AUTO_ON_BRIGHTNESS] == 100
    assert not set(STANDBY_KEYS) & set(cfg)


# ---------------------------------------------------------------------------
# Name: every create and edit form
# ---------------------------------------------------------------------------

_NAME_FORMS = [
    "occupancy",
    "combined_occupancy",
    "illuminance",
    "schedule_time",
    "schedule_source",
    "combined_schedule",
    "light",
    "scheduled_light",
    "remote",
]
_REMOTE_BUTTONS = {
    **{action: {} for _single, _double, action in REMOTE_ACTION_FIELDS},
    SECTION_ON_VALUES: {},
    REMOTE_ACTION_ON: {CONF_ON_BUTTONS_SINGLE: ["event.pico_on"]},
}


def _form_values(schema) -> dict:
    """What a form submits untouched: its defaults and suggested values."""
    out: dict = {}
    for marker, value in schema.schema.items():
        if isinstance(value, section):
            out[marker.schema] = _form_values(value.schema)
        elif (
            getattr(marker, "description", None)
            and "suggested_value" in marker.description
        ):
            out[marker.schema] = marker.description["suggested_value"]
        elif not isinstance(marker.default, vol.Undefined):
            out[marker.schema] = marker.default()
    return out


def _name_form_entry(form: str) -> MockConfigEntry:
    """An entry of the type each form edits, named Den."""
    data: dict[str, Any] = {
        "occupancy": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
        },
        "combined_occupancy": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_TRIGGER_SENSORS: ["binary_sensor.occ_a"],
        },
        "illuminance": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
            CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
            CONF_ILLUMINANCE_THRESHOLD: 25.0,
        },
        "schedule_time": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME,
            "time_windows": [{"start": {"time": "21:00"}, "end": {"time": "07:00"}}],
        },
        "schedule_source": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
        },
        "combined_schedule": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE,
            CONF_SCHEDULE_INPUTS: ["binary_sensor.night_schedule"],
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ALL,
        },
        "light": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_LIGHTS: ["light.real_1"],
            CONF_TURN_OFF_TIMEOUT: 60,
        },
        "scheduled_light": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_LIGHTS: ["light.real_1"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
            CONF_INSIDE_SCHEDULE_SETTINGS: {CONF_TURN_OFF_TIMEOUT: 60},
        },
        "remote": {
            CONF_ENTITY_TYPE: ENTITY_TYPE_REMOTE,
            CONF_TARGET_LIGHTS: ["light.real_1"],
            CONF_BRIGHTNESS_STEP: 10,
            CONF_ON_BUTTONS_SINGLE: ["event.pico_on"],
        },
    }[form]
    return MockConfigEntry(domain=DOMAIN, title="Den", data={CONF_NAME: "Den", **data})


async def _open_name_form(
    hass: HomeAssistant, form: str, flow: str
) -> tuple[dict, Any, dict, MockConfigEntry | None]:
    """Open a form with a Name field.

    Returns its result, the flow manager, valid values for the other fields
    and, when editing, the entry.
    """
    await _setup_night_schedule(hass)
    hass.states.async_set("binary_sensor.house_mode", "off")
    entry = _name_form_entry(form)
    definition = entry.data.get(CONF_SCHEDULE_DEFINITION)
    if flow == "options":
        await setup_entries(hass, entry)
        manager = hass.config_entries.options
        result = await manager.async_init(entry.entry_id)
        if result["step_id"] == "schedule":
            result = await manager.async_configure(
                result["flow_id"], {CONF_SCHEDULE_DEFINITION: definition}
            )
        values = _form_values(result["data_schema"])
        if form == "remote":
            values.update(_REMOTE_BUTTONS)
        return result, manager, values, entry
    manager = hass.config_entries.flow
    result = await _start_create(hass)
    result = await manager.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: entry.data[CONF_ENTITY_TYPE]}
    )
    if definition is not None:
        result = await manager.async_configure(
            result["flow_id"], {CONF_SCHEDULE_DEFINITION: definition}
        )
    values = {
        "occupancy": {
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion",
            CONF_OCCUPANCY_TIMEOUT: 60,
        },
        "combined_occupancy": {CONF_TRIGGER_SENSORS: ["binary_sensor.occ_a"]},
        "illuminance": {
            CONF_ILLUMINANCE_SOURCE: "sensor.hall_lux",
            CONF_ILLUMINANCE_THRESHOLD: 25.0,
        },
        "schedule_time": {"start": {"time": "21:00:00"}, "end": {"time": "07:00:00"}},
        "schedule_source": {
            CONF_SCHEDULE_SOURCE: "binary_sensor.house_mode",
            CONF_SCHEDULE_INVERT: False,
        },
        "combined_schedule": {
            CONF_SCHEDULE_INPUTS: ["binary_sensor.night_schedule"],
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ALL,
            CONF_SCHEDULE_INVERT: False,
        },
        "light": {
            **EMPTY_LIGHT_SECTIONS,
            CONF_LIGHTS: ["light.real_1"],
            CONF_TURN_OFF_TIMEOUT: 60,
        },
        "scheduled_light": {
            CONF_LIGHTS: ["light.real_1"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        },
        "remote": {
            CONF_TARGET_LIGHTS: ["light.real_1"],
            CONF_BRIGHTNESS_STEP: 10,
            **_REMOTE_BUTTONS,
        },
    }[form]
    if form != "remote":
        values = {**values, SECTION_ADVANCED: {}}
    return result, manager, values, None


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
@pytest.mark.parametrize("form", _NAME_FORMS)
@pytest.mark.parametrize("name", ["", "   "], ids=["empty", "blank"])
async def test_every_form_rejects_a_blank_name(
    hass: HomeAssistant, flow: str, form: str, name: str
) -> None:
    """A blank Name would make an empty title and an entity ID like
    light.unknown."""
    result, manager, values, entry = await _open_name_form(hass, form, flow)

    result = await manager.async_configure(
        result["flow_id"], {**values, CONF_NAME: name}
    )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_NAME: "name_required"}
    if entry is not None:
        assert entry.title == "Den"
        assert entry_settings(entry)[CONF_NAME] == "Den"


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
@pytest.mark.parametrize("form", _NAME_FORMS)
async def test_every_form_strips_the_name(
    hass: HomeAssistant, flow: str, form: str
) -> None:
    """Spaces around a Name are dropped from the title and the stored name."""
    result, manager, values, entry = await _open_name_form(hass, form, flow)

    result = await manager.async_configure(
        result["flow_id"], {**values, CONF_NAME: "  Hall  "}
    )

    if form == "scheduled_light":
        # The name is kept for the settings steps that follow.
        assert result["step_id"] == "scheduled_light_outside"
        assert result["errors"] in (None, {})
        result = await manager.async_configure(
            result["flow_id"], _form_values(result["data_schema"])
        )
        result = await manager.async_configure(
            result["flow_id"], _form_values(result["data_schema"])
        )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    if entry is None:
        assert result["title"] == "Hall"
        assert result["data"][CONF_NAME] == "Hall"
    else:
        assert entry.title == "Hall"
        assert entry_settings(entry)[CONF_NAME] == "Hall"


# ---------------------------------------------------------------------------
# Stage durations: whole seconds, as the light runs them
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("form", "flow"),
    [
        ("light", "create"),
        ("light", "options"),
        ("scheduled_light", "create"),
        ("scheduled_light", "options"),
    ],
)
@pytest.mark.parametrize(
    ("warning", "error"),
    [
        (
            {CONF_EFFECT_DURATION: 2.5, CONF_EFFECT_TRANSITION: 2.5},
            "effect_transition_too_long",
        ),
        (
            {CONF_WARN_DURATION: 2.5, CONF_WARN_TRANSITION: 2.5},
            "warn_transition_too_long",
        ),
        (
            {CONF_EFFECT_DURATION: 0.5, CONF_EFFECT_BRIGHTNESS: 50},
            "effect_brightness_requires_duration",
        ),
        (
            {
                CONF_EFFECT_DURATION: 0.5,
                CONF_EFFECT_BRIGHTNESS: 30,
                CONF_EFFECT_RGB_COLOR: [255, 0, 0],
            },
            "effect_color_requires_duration",
        ),
        (
            {CONF_WARN_DURATION: 0.5, CONF_WARN_BRIGHTNESS: 50},
            "warn_values_require_duration",
        ),
        ({CONF_EFFECT_DURATION: 2.5, CONF_EFFECT_TRANSITION: 2}, None),
    ],
    ids=[
        "effect_transition",
        "warn_transition",
        "effect_brightness",
        "effect_color",
        "warn_values",
        "transition_within_whole_seconds",
    ],
)
async def test_stage_rules_use_the_whole_seconds_the_light_runs(
    hass: HomeAssistant, form: str, flow: str, warning: dict, error: str | None
) -> None:
    """A 0.5 s stage is disabled and a 2.5 s one runs 2 s, so judge them so."""
    result, manager, values, _entry = await _open_name_form(hass, form, flow)
    values[CONF_NAME] = "Den"
    if form == "scheduled_light":
        result = await manager.async_configure(result["flow_id"], values)
        assert result["step_id"] == "scheduled_light_outside"
        values = _form_values(result["data_schema"])
    values[SECTION_WARNING] = {**values.get(SECTION_WARNING, {}), **warning}

    result = await manager.async_configure(result["flow_id"], values)

    if error is None:
        assert not result.get("errors")
    else:
        assert result["type"] == FlowResultType.FORM
        assert result["errors"] == {"base": error}


# ---------------------------------------------------------------------------
# A reference removed, or its entity ID changed, while a form is open
# ---------------------------------------------------------------------------


def _subject_cfg(hass: HomeAssistant) -> dict:
    """The entry settings of the light that the shared light forms edit or create."""
    (entry,) = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_LIGHTS) == [SUBJECT_MEMBER]
    ]
    return entry_settings(entry)


async def _change_occupancy_sensor(
    hass: HomeAssistant, entry: MockConfigEntry, change: str
) -> None:
    """Delete the occupancy fixture's entry, or change its entity ID."""
    if change == "removed":
        await hass.config_entries.async_remove(entry.entry_id)
    else:
        er.async_get(hass).async_update_entity(
            "binary_sensor.test_occupancy",
            new_entity_id="binary_sensor.hall_presence",
        )
    await settle(hass)


async def _submit_subject_settings(
    hass: HomeAssistant, form: str, result: dict, settings: dict
) -> dict:
    """Submit one light settings form, and the inside form after a create's outside."""
    submitted = {**EMPTY_LIGHT_SECTIONS, **settings}
    if form in ("create", "options"):
        submitted.update({CONF_NAME: "Subject", CONF_LIGHTS: [SUBJECT_MEMBER]})
    if form == "create":
        submitted[SECTION_ADVANCED] = {}
    if form == "scheduled_options":
        submitted[SECTION_STANDBY] = {}
    manager = (
        hass.config_entries.options
        if form.endswith("options")
        else hass.config_entries.flow
    )
    result = await manager.async_configure(result["flow_id"], submitted)
    if form == "scheduled_create" and result.get("step_id") == "scheduled_light_inside":
        result = await manager.async_configure(
            result["flow_id"],
            {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300},
        )
    await settle(hass)
    return result


_LIGHT_FORMS = [
    "create",
    "options",
    "scheduled_create",
    "scheduled_options",
    "discovery",
]


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _LIGHT_FORMS)
async def test_light_forms_offer_door_sensors_and_door_covers(
    hass: HomeAssistant, form: str
) -> None:
    """The door picker takes a door binary sensor or a door, garage or gate cover."""
    hass.states.async_set(SUBJECT_MEMBER, "off", {"supported_color_modes": ["onoff"]})
    await _setup_night_schedule(hass)
    result = await _reach_light_settings_form(hass, form)

    assert _section_selector_config(result, SECTION_SENSORS, CONF_DOOR_SENSOR)[
        "filter"
    ] == [
        {
            "domain": ["binary_sensor"],
            "device_class": ["door", "garage_door", "opening", "window"],
        },
        {"domain": ["cover"], "device_class": ["door", "garage", "gate"]},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _LIGHT_FORMS)
async def test_light_forms_do_not_save_a_sensor_deleted_while_open(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, form: str
) -> None:
    """The final save rejects a sensor the form offered before its entry was deleted."""
    hass.states.async_set(SUBJECT_MEMBER, "off", {"supported_color_modes": ["onoff"]})
    await _setup_night_schedule(hass)
    await setup_entries(hass, occupancy_entry)
    result = await _reach_light_settings_form(hass, form)
    await _change_occupancy_sensor(hass, occupancy_entry, "removed")

    result = await _submit_subject_settings(
        hass,
        form,
        result,
        {
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
    )

    if form in ("create", "scheduled_create"):
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == (
            "light" if form == "create" else "scheduled_light_outside"
        )
        assert result["errors"] == {"base": "reference_removed"}
    else:
        assert result["type"] == FlowResultType.ABORT
        assert result["reason"] == "reference_removed"
        assert result["description_placeholders"] == {
            "entity_id": "binary_sensor.test_occupancy"
        }
    cfgs = [
        entry_settings(e)
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_LIGHTS) == [SUBJECT_MEMBER]
    ]
    assert "binary_sensor.test_occupancy" not in str(cfgs)


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _LIGHT_FORMS)
async def test_light_forms_follow_a_sensor_whose_entity_id_changed_while_open(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, form: str
) -> None:
    """The former entity ID validates, timeout check included, and saves as
    the new one."""
    hass.states.async_set(SUBJECT_MEMBER, "off", {"supported_color_modes": ["onoff"]})
    await _setup_night_schedule(hass)
    await setup_entries(hass, occupancy_entry)
    result = await _reach_light_settings_form(hass, form)
    step_id = result["step_id"]
    await _change_occupancy_sensor(hass, occupancy_entry, "entity_id_changed")
    sensors = {SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"}}

    result = await _submit_subject_settings(
        hass, form, result, {CONF_TURN_OFF_TIMEOUT: 20, **sensors}
    )
    assert result["step_id"] == step_id
    assert result["errors"] == _TOO_SHORT

    result = await _submit_subject_settings(
        hass, form, result, {CONF_TURN_OFF_TIMEOUT: 60, **sensors}
    )
    assert result["type"] in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT)
    assert result.get("reason") in (None, "discovery_done")
    cfg = _subject_cfg(hass)
    settings_set = cfg.get(
        CONF_OUTSIDE_SCHEDULE_SETTINGS
        if form == "scheduled_create"
        else CONF_INSIDE_SCHEDULE_SETTINGS,
        cfg,
    )
    assert settings_set[CONF_OCCUPANCY_SENSOR] == "binary_sensor.hall_presence"


class _SingleButton(RealButton):
    """A remote button with only the single event type."""

    _attr_event_types = ["single"]  # noqa: RUF012


_ENTITY_ID_CHANGED_WHILE_OPEN = {
    # Kind: (entity, new entity ID, submission with the former and new entity IDs,
    # expected errors)
    "remote_binding": (
        "event.button",
        "event.new_button",
        {
            REMOTE_ACTION_ON: {CONF_ON_BUTTONS_SINGLE: ["event.button"]},
            REMOTE_ACTION_OFF: {CONF_OFF_BUTTONS_SINGLE: ["event.new_button"]},
        },
        {"base": "button_click_conflict"},
    ),
    "remote_double_click": (
        "event.single_button",
        "event.new_button",
        {REMOTE_ACTION_ON: {CONF_ON_BUTTONS_DOUBLE: ["event.single_button"]}},
        {"base": "double_click_unsupported"},
    ),
    "combined_occupancy_roles": (
        "binary_sensor.test_occupancy",
        "binary_sensor.new_occupancy",
        {
            CONF_TRIGGER_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.new_occupancy"],
        },
        {"base": "occupancy_sensor_role_overlap"},
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
@pytest.mark.parametrize("kind", list(_ENTITY_ID_CHANGED_WHILE_OPEN))
async def test_forms_check_an_entity_id_changed_while_open_under_the_new_one(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, kind: str, flow: str
) -> None:
    """Its former entity ID and its new one are the same entity, and it is judged as
    it is now, so a conflict between them is rejected instead of saved."""
    entity_id, new_id, submitted, expected = _ENTITY_ID_CHANGED_WHILE_OPEN[kind]
    await add_real(hass, RealButton("button"), _SingleButton("single_button"))
    await setup_entries(hass, occupancy_entry)
    if kind.startswith("remote"):
        entity_type = ENTITY_TYPE_REMOTE
        base = {
            CONF_NAME: "Subject",
            CONF_TARGET_LIGHTS: ["light.test_light"],
            CONF_BRIGHTNESS_STEP: 10,
            **{action: {} for _single, _double, action in REMOTE_ACTION_FIELDS},
            SECTION_ON_VALUES: {},
        }
        stored = {CONF_ON_BUTTONS_SINGLE: [entity_id]}
    else:
        entity_type = ENTITY_TYPE_COMBINED_OCCUPANCY
        base = {CONF_NAME: "Subject"}
        stored = {CONF_TRIGGER_SENSORS: [entity_id]}
    if flow == "create":
        manager = hass.config_entries.flow
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: entity_type}
        )
        if entity_type == ENTITY_TYPE_COMBINED_OCCUPANCY:
            base[SECTION_ADVANCED] = {}
    else:
        manager = hass.config_entries.options
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: entity_type,
                CONF_NAME: "Subject",
                CONF_TARGET_LIGHTS: ["light.test_light"],
                CONF_BRIGHTNESS_STEP: 10,
                **stored,
            }
            if entity_type == ENTITY_TYPE_REMOTE
            else {CONF_ENTITY_TYPE: entity_type, CONF_NAME: "Subject", **stored},
        )
        await setup_entries(hass, entry)
        result = await manager.async_init(entry.entry_id)
    er.async_get(hass).async_update_entity(entity_id, new_entity_id=new_id)
    await settle(hass)

    result = await manager.async_configure(result["flow_id"], {**base, **submitted})
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == expected
    assert len(hass.config_entries.async_entries(DOMAIN)) == (
        1 if flow == "create" else 2
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
async def test_combined_schedule_accepts_an_input_whose_entity_id_changed_while_open(
    hass: HomeAssistant, schedule_entry: MockConfigEntry, flow: str
) -> None:
    """The former entity ID names the schedule, and saves as the new one."""
    other = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Other Schedule",
            CONF_TIME_WINDOWS: [{"start": {"time": "01:00"}, "end": {"time": "02:00"}}],
        },
    )
    await setup_entries(hass, schedule_entry, other)
    submitted = {
        CONF_NAME: "Subject",
        CONF_SCHEDULE_INPUTS: ["binary_sensor.test_schedule"],
    }
    if flow == "create":
        manager = hass.config_entries.flow
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE}
        )
        submitted[SECTION_ADVANCED] = {}
    else:
        manager = hass.config_entries.options
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE,
                CONF_NAME: "Subject",
                CONF_SCHEDULE_INPUTS: ["binary_sensor.other_schedule"],
            },
        )
        await setup_entries(hass, entry)
        result = await manager.async_init(entry.entry_id)
    er.async_get(hass).async_update_entity(
        "binary_sensor.test_schedule", new_entity_id="binary_sensor.day"
    )
    await settle(hass)

    result = await manager.async_configure(result["flow_id"], submitted)
    assert result["type"] == FlowResultType.CREATE_ENTRY, result.get("errors")
    saved = result["result"] if flow == "create" else entry
    assert entry_settings(saved)[CONF_SCHEDULE_INPUTS] == ["binary_sensor.day"]


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
@pytest.mark.parametrize("change", ["removed", "entity_id_changed"])
@pytest.mark.allow_warning_log
async def test_scheduled_light_schedule_changed_before_the_last_form(
    hass: HomeAssistant, flow: str, change: str
) -> None:
    """The schedule picked on the first form is re-checked when the last is saved."""
    await _setup_night_schedule(hass)
    (schedule,) = hass.config_entries.async_entries(DOMAIN)
    shared = {
        CONF_NAME: "Subject",
        CONF_LIGHTS: [SUBJECT_MEMBER],
        CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
    }
    if flow == "create":
        manager = hass.config_entries.flow
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
        )
        shared[SECTION_ADVANCED] = {}
    else:
        manager = hass.config_entries.options
        entry = _scheduled_light_entry("Subject", "subject")
        entry.data[CONF_LIGHTS][:] = [SUBJECT_MEMBER]
        await setup_entries(hass, entry)
        result = await manager.async_init(entry.entry_id)
        shared[CONF_SCHEDULE_END_ACTION] = SCHEDULE_END_ACTION_KEEP
    result = await manager.async_configure(result["flow_id"], shared)
    result = await manager.async_configure(
        result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
    )
    assert result["step_id"] == "scheduled_light_inside"

    if change == "removed":
        await hass.config_entries.async_remove(schedule.entry_id)
    else:
        er.async_get(hass).async_update_entity(
            "binary_sensor.night_schedule", new_entity_id="binary_sensor.evening"
        )
    await settle(hass)
    result = await manager.async_configure(
        result["flow_id"], {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60}
    )
    await settle(hass)

    if change == "entity_id_changed":
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert _subject_cfg(hass)[CONF_SCHEDULE_SENSOR] == "binary_sensor.evening"
    elif flow == "create":
        assert result["step_id"] == "scheduled_light"
        assert result["errors"] == {"base": "reference_removed"}
    else:
        assert result["type"] == FlowResultType.ABORT
        assert result["reason"] == "reference_removed"
        assert CONF_SCHEDULE_SENSOR not in _subject_cfg(hass)


_ASSIGN_KINDS = {
    # kind step: (sensor fixture, the form's other fields, the key it writes)
    "assign_occupancy": (
        "occupancy_entry",
        {CONF_ASSIGN_ROLE: ASSIGN_ROLE_OCCUPANCY},
        CONF_OCCUPANCY_SENSOR,
    ),
    "assign_maintain": (
        "occupancy_entry",
        {CONF_ASSIGN_ROLE: ASSIGN_ROLE_MAINTAIN},
        CONF_MAINTAIN_OCCUPANCY_SENSOR,
    ),
    "assign_illuminance": (
        "illuminance_entry",
        {CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_GATE_ONLY},
        CONF_ILLUMINANCE_SENSOR,
    ),
    "assign_schedule": (
        "schedule_entry",
        {CONF_SCHEDULE_MODE: DEFAULT_SCHEDULE_MODE},
        CONF_SCHEDULE_SENSOR,
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["removed", "entity_id_changed"])
@pytest.mark.parametrize("kind", list(_ASSIGN_KINDS))
async def test_sensor_assignment_checks_the_sensor_again_when_lights_are_picked(
    hass: HomeAssistant, request: pytest.FixtureRequest, kind: str, change: str
) -> None:
    """A sensor deleted after it was picked is not written; one whose entity ID
    changed is."""
    fixture, fields, key = _ASSIGN_KINDS[kind]
    sensor_entry = request.getfixturevalue(fixture)
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, sensor_entry, hall)
    (sensor,) = [
        e.entity_id
        for e in er.async_entries_for_config_entry(
            er.async_get(hass), sensor_entry.entry_id
        )
        if e.domain == "binary_sensor"
    ]
    result = await _reach_assign_kind(
        hass, "assign_occupancy" if kind == "assign_maintain" else kind
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_SENSOR: sensor, **fields}
    )
    assert result["step_id"] == "assign_lights"

    if change == "removed":
        await hass.config_entries.async_remove(sensor_entry.entry_id)
    else:
        er.async_get(hass).async_update_entity(sensor, new_entity_id=f"{sensor}_new")
    await settle(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.hall"]}
    )
    await settle(hass)

    if change == "removed":
        assert result["reason"] == "reference_removed"
        assert key not in entry_settings(hall)
    else:
        assert result["reason"] == "assign_done"
        assert entry_settings(hall)[key] == f"{sensor}_new"


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
async def test_combined_occupancy_does_not_save_a_constituent_deleted_while_open(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, flow: str
) -> None:
    """A constituent deleted while the form was open is rejected."""
    other = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Desk Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_2",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    await setup_entries(hass, occupancy_entry, other)
    submitted = {
        CONF_NAME: "Both",
        CONF_TRIGGER_SENSORS: [
            "binary_sensor.desk_occupancy",
            "binary_sensor.test_occupancy",
        ],
    }
    if flow == "create":
        manager = hass.config_entries.flow
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY}
        )
        submitted[SECTION_ADVANCED] = {}
    else:
        combined = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
                CONF_NAME: "Both",
                CONF_TRIGGER_SENSORS: submitted[CONF_TRIGGER_SENSORS],
            },
        )
        await setup_entries(hass, combined)
        manager = hass.config_entries.options
        result = await manager.async_init(combined.entry_id)

    await hass.config_entries.async_remove(occupancy_entry.entry_id)
    await settle(hass)
    result = await manager.async_configure(result["flow_id"], submitted)
    await settle(hass)

    if flow == "create":
        assert result["errors"] == {"base": "reference_removed"}
    else:
        assert result["reason"] == "reference_removed"
        assert entry_settings(combined)[CONF_TRIGGER_SENSORS] == [
            "binary_sensor.desk_occupancy"
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
async def test_remote_does_not_save_a_target_light_deleted_while_open(
    hass: HomeAssistant, flow: str
) -> None:
    """A virtual light deleted while the remote's form was open is rejected."""
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)
    submitted = {
        CONF_NAME: "Pico",
        CONF_TARGET_LIGHTS: ["light.hall"],
        CONF_BRIGHTNESS_STEP: 10,
        **_REMOTE_BUTTONS,
    }
    if flow == "create":
        manager = hass.config_entries.flow
        result = await _start_create(hass)
        result = await manager.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_REMOTE}
        )
    else:
        remote = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_REMOTE,
                CONF_NAME: "Pico",
                CONF_TARGET_LIGHTS: ["light.hall"],
                CONF_BRIGHTNESS_STEP: 10,
                CONF_ON_BUTTONS_SINGLE: ["event.pico_on"],
            },
        )
        await setup_entries(hass, remote)
        manager = hass.config_entries.options
        result = await manager.async_init(remote.entry_id)

    await hass.config_entries.async_remove(hall.entry_id)
    await settle(hass)
    result = await manager.async_configure(result["flow_id"], submitted)
    await settle(hass)

    if flow == "create":
        assert result["errors"] == {"base": "reference_removed"}
    else:
        assert result["reason"] == "reference_removed"
        assert entry_settings(remote)[CONF_TARGET_LIGHTS] == []


@pytest.mark.asyncio
async def test_entity_id_already_exists_does_not_save_a_sensor_deleted_meanwhile(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Going ahead from the Entity ID already exists step checks the references
    again."""
    hass.states.async_set("light.hall", "off")
    await setup_entries(hass, occupancy_entry)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_TURN_OFF_TIMEOUT: 60,
            SECTION_SENSORS: {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
        },
    )
    assert result["step_id"] == "confirm_entity_id"

    await hass.config_entries.async_remove(occupancy_entry.entry_id)
    await settle(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "entity_id_proceed"}
    )
    assert result["reason"] == "reference_removed"
    assert hass.config_entries.async_entries(DOMAIN) == []


@pytest.mark.asyncio
async def test_an_id_taken_again_after_its_removal_is_accepted(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry
) -> None:
    """Only an entity ID that no entity holds counts as removed."""
    await setup_entries(hass, occupancy_entry)
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)
    result = await hass.config_entries.options.async_init(hall.entry_id)
    await hass.config_entries.async_remove(occupancy_entry.entry_id)
    await settle(hass)
    replacement = MockConfigEntry(domain=DOMAIN, data=dict(occupancy_entry.data))
    await setup_entries(hass, replacement)
    assert hass.states.get("binary_sensor.test_occupancy") is not None

    result = await _submit_light_options(
        hass,
        result,
        ["light.hall_real"],
        {CONF_OCCUPANCY_SENSOR: "binary_sensor.test_occupancy"},
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry_settings(hall)[CONF_OCCUPANCY_SENSOR] == "binary_sensor.test_occupancy"


# ---------------------------------------------------------------------------
# A member cycle through a Home Assistant light group
# ---------------------------------------------------------------------------


def _group_entry(name: str, members: list[str]) -> MockConfigEntry:
    """A light group helper's entry."""
    return MockConfigEntry(
        domain="group",
        title=name,
        options={
            "group_type": "light",
            "name": name,
            "entities": members,
            "hide_members": False,
        },
    )


async def _light_group(hass: HomeAssistant, name: str, members: list[str]) -> str:
    """Set up a light group helper and return its entity ID."""
    for member in members:
        if hass.states.get(member) is None:
            hass.states.async_set(member, "off")
    entry = _group_entry(name, members)
    await setup_entries(hass, entry)
    await hass.async_block_till_done()
    (entity_id,) = [
        e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    ]
    assert hass.states.get(entity_id).attributes["entity_id"] == members
    return entity_id


async def _generic_group(
    hass: HomeAssistant, object_id: str, entities: list[str]
) -> None:
    """Set up a generic Home Assistant group, as group.set makes one."""
    assert await async_setup_component(hass, "group", {})
    await hass.services.async_call(
        "group", "set", {"object_id": object_id, "entities": entities}, blocking=True
    )
    await hass.async_block_till_done()


def _group_helper(hass: HomeAssistant, name: str, members: list[str]) -> str:
    """Register a light group helper that has not loaded, so it has no state."""
    entry = _group_entry(name, members)
    entry.add_to_hass(hass)
    return (
        er.async_get(hass)
        .async_get_or_create(
            "light",
            "group",
            entry.entry_id,
            config_entry=entry,
            suggested_object_id=name,
        )
        .entity_id
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
@pytest.mark.parametrize("via", ["group", "unloaded_helper", "group_of_outer"])
async def test_light_options_reject_a_light_group_that_includes_the_light(
    hass: HomeAssistant, scheduled: bool, via: str
) -> None:
    """A light group naming the light, or a light that includes it, is a cycle."""
    await _setup_night_schedule(hass)
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    outer = _light_entry("Outer", "outer")
    outer.data[CONF_LIGHTS][:] = ["light.hall"]
    await setup_entries(hass, hall, outer)
    # Opened first, so its picker still offers the group set up next.
    result = await hass.config_entries.options.async_init(hall.entry_id)
    if via == "group":
        group = await _light_group(hass, "Kitchen", ["light.hall", "light.bulb"])
    elif via == "group_of_outer":
        group = await _light_group(hass, "Kitchen", ["light.outer", "light.bulb"])
    else:
        group = _group_helper(hass, "kitchen", ["light.bulb", "light.hall"])

    fresh = await hass.config_entries.options.async_init(hall.entry_id)
    assert group in _selector_config(fresh, CONF_LIGHTS)["exclude_entities"]
    if scheduled:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hall",
                CONF_LIGHTS: [group],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
    else:
        result = await _submit_light_options(hass, result, [group])
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_member_cycle"}


@pytest.mark.asyncio
async def test_light_options_accept_a_light_group_without_the_light(
    hass: HomeAssistant,
) -> None:
    """A group of other lights, even one sharing a member, is a valid member."""
    hall = _light_entry("Hall", "hall")
    await setup_entries(hass, hall)
    group = await _light_group(hass, "Kitchen", ["light.hall_real", "light.bulb"])

    result = await hass.config_entries.options.async_init(hall.entry_id)
    assert group not in _selector_config(result, CONF_LIGHTS)["exclude_entities"]
    result = await _submit_light_options(hass, result, [group])
    assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
@pytest.mark.parametrize("taken", [False, True], ids=["free", "taken_name"])
async def test_new_light_rejects_a_member_group_that_already_names_it(
    hass: HomeAssistant, scheduled: bool, taken: bool
) -> None:
    """A group set up first, naming the entity ID the new light will get, is a
    cycle, including the suffixed entity ID a taken name leads to."""
    await _setup_night_schedule(hass)
    hass.states.async_set("light.bulb", "off")
    own_id = "light.hall"
    if taken:
        hass.states.async_set("light.hall", "off")
        own_id = "light.hall_2"
    await setup_entries(hass, _group_entry("Kitchen", [own_id, "light.bulb"]))
    group = "light.kitchen"
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT
            if scheduled
            else ENTITY_TYPE_LIGHT
        },
    )
    submitted = {CONF_NAME: "Hall", CONF_LIGHTS: [group], SECTION_ADVANCED: {}}
    if scheduled:
        submitted[CONF_SCHEDULE_SENSOR] = "binary_sensor.night_schedule"
    else:
        submitted.update({**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 60})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], submitted
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {CONF_LIGHTS: "light_member_cycle"}

    # Under another entity ID the group no longer names it.
    submitted[SECTION_ADVANCED] = {CONF_ENTITY_ID: "hall_lamps"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], submitted
    )
    assert not result.get("errors")
    assert result.get("step_id") in (None, "scheduled_light_outside")


# ---------------------------------------------------------------------------
# Keep-on entities that would always hold, or never could
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("form", _LIGHT_FORMS)
@pytest.mark.parametrize(
    ("keep_on", "error"),
    [
        (SUBJECT_MEMBER, "keep_on_entity_own"),
        ("group.room", "keep_on_entity_own"),
        ("media_player.tv", "keep_on_entity_never_on"),
        ("person.alex", "keep_on_entity_never_on"),
    ],
    ids=["member", "generic_group_with_member", "media_player", "person"],
)
async def test_light_forms_reject_keep_on_entities_that_cannot_hold(
    hass: HomeAssistant, form: str, keep_on: str, error: str
) -> None:
    """A member, or a group with it, is on whenever the light is; a media
    player never reads on."""
    hass.states.async_set(SUBJECT_MEMBER, "off", {"supported_color_modes": ["onoff"]})
    await _generic_group(hass, "room", [SUBJECT_MEMBER])
    await _setup_night_schedule(hass)
    result = await _reach_light_settings_form(hass, form)
    step_id = result["step_id"]
    excluded = _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ]

    if keep_on in excluded:
        # Where the members are known by now, the picker leaves them out.
        assert form not in ("create", "discovery")
    else:
        result = await _submit_subject_settings(
            hass,
            form,
            result,
            {
                CONF_TURN_OFF_TIMEOUT: 300,
                SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: [keep_on]},
            },
        )
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == step_id
        assert result["errors"] == {"base": error}

    result = await _submit_subject_settings(
        hass,
        form,
        result,
        {
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: ["input_boolean.guest"]},
        },
    )
    assert not result.get("errors")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("form", "taken"),
    [
        ("create", False),
        ("create", True),
        ("scheduled_create", False),
        ("scheduled_create", True),
        ("discovery", False),
    ],
    ids=[
        "create",
        "create_id_taken",
        "scheduled_create",
        "scheduled_create_id_taken",
        "discovery",
    ],
)
async def test_new_light_rejects_a_keep_on_group_naming_its_future_id(
    hass: HomeAssistant, form: str, taken: bool
) -> None:
    """A group set up first, naming the entity ID the new light will get, is on
    whenever the light is, including the suffixed entity ID a taken one leads
    to."""
    hass.states.async_set(SUBJECT_MEMBER, "off", {"supported_color_modes": ["onoff"]})
    await _setup_night_schedule(hass)
    if taken:
        hass.states.async_set("light.subject", "off")
    # Discovery names the light after its member, whose own entity ID is taken.
    own_id = (
        f"{SUBJECT_MEMBER}_2"
        if form == "discovery"
        else "light.subject_2"
        if taken
        else "light.subject"
    )
    await _generic_group(hass, "around", [own_id])
    result = await _reach_light_settings_form(hass, form)
    excluded = _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ]

    if "group.around" in excluded:
        # Named on the first step, the Virtual Scheduled Light's entity ID is known
        # by now.
        assert form == "scheduled_create"
    else:
        result = await _submit_subject_settings(
            hass,
            form,
            result,
            {
                CONF_TURN_OFF_TIMEOUT: 300,
                SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: ["group.around"]},
            },
        )
        assert result["errors"] == {"base": "keep_on_entity_own"}

    result = await _submit_subject_settings(
        hass, form, result, {CONF_TURN_OFF_TIMEOUT: 300}
    )
    if taken:
        assert result["step_id"] == "confirm_entity_id"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "entity_id_proceed"}
        )
    assert result["type"] in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT)
    await settle(hass)
    assert er.async_get(hass).async_get(own_id).platform == DOMAIN


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
@pytest.mark.allow_warning_log
async def test_keep_on_lights_that_are_on_whenever_the_light_is(
    hass: HomeAssistant, scheduled: bool
) -> None:
    """Lights and groups sharing a member at any depth, or including it, never
    let it off; a generic group counts like a light group."""
    await _setup_night_schedule(hass)
    inner = _light_entry("Inner", "inner")  # wraps light.inner_real
    hall = (
        _scheduled_light_entry("Hall", "hall")
        if scheduled
        else _light_entry("Hall", "hall")
    )
    hall.data[CONF_LIGHTS][:] = ["light.hall_real", "light.inner"]
    outer = _light_entry("Outer", "outer")
    outer.data[CONF_LIGHTS][:] = ["light.hall"]
    elsewhere = _light_entry("Elsewhere", "elsewhere")
    for real in ("light.hall_real", "light.inner_real", "light.elsewhere_real"):
        hass.states.async_set(real, "off")
    await setup_entries(hass, inner, hall, outer, elsewhere)
    group = await _light_group(hass, "Downstairs", ["light.hall_real", "light.lamp"])
    for object_id, entities in (
        ("room", ["light.hall_real", "input_boolean.guest"]),
        ("house", ["group.room"]),
        ("around_light", ["light.hall"]),
        ("around_group", [group]),
        ("porch", ["light.elsewhere_real"]),
    ):
        await _generic_group(hass, object_id, entities)
    lit_with = [
        group,
        "group.around_group",
        "group.around_light",
        "group.house",
        "group.room",
        "light.inner",
        "light.inner_real",
        "light.outer",
    ]

    result = await hass.config_entries.options.async_init(hall.entry_id)
    shared = {
        CONF_NAME: "Hall",
        CONF_LIGHTS: ["light.hall_real", "light.inner"],
        CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
        CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
    }
    if scheduled:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], shared
        )
    excluded = _section_selector_config(result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES)[
        "exclude_entities"
    ]
    assert set(lit_with) <= set(excluded)
    assert not {"light.elsewhere", "group.porch"} & set(excluded)
    (domains,) = [
        f["domain"]
        for f in _section_selector_config(
            result, SECTION_SENSORS, CONF_KEEP_ON_ENTITIES
        )["filter"]
    ]
    assert {"input_boolean", "switch", "binary_sensor", "light"} <= set(domains)
    assert not {"media_player", "person", "climate"} & set(domains)

    for keep_on in lit_with:
        # Saved before the check existed: the picker still offers what is stored.
        hass.config_entries.async_update_entry(
            hall,
            options={
                k: v for k, v in entry_settings(hall).items() if k != CONF_ENTITY_TYPE
            }
            | ({} if scheduled else {CONF_KEEP_ON_ENTITIES: [keep_on]}),
        )
        if scheduled:
            hass.config_entries.async_update_entry(
                hall,
                options={
                    **hall.options,
                    CONF_INSIDE_SCHEDULE_SETTINGS: {
                        CONF_TURN_OFF_TIMEOUT: 60,
                        CONF_KEEP_ON_ENTITIES: [keep_on],
                    },
                },
            )
        await hass.async_block_till_done()
        opened = await hass.config_entries.options.async_init(hall.entry_id)
        if scheduled:
            opened = await hass.config_entries.options.async_configure(
                opened["flow_id"], shared
            )
            opened = await hass.config_entries.options.async_configure(
                opened["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
            )
            assert opened["step_id"] == "scheduled_light_inside"
            submitted = await hass.config_entries.options.async_configure(
                opened["flow_id"],
                {
                    **EMPTY_INSIDE_LIGHT_SECTIONS,
                    CONF_TURN_OFF_TIMEOUT: 300,
                    SECTION_SENSORS: {CONF_KEEP_ON_ENTITIES: [keep_on]},
                },
            )
        else:
            submitted = await _submit_light_options(
                hass,
                opened,
                ["light.hall_real", "light.inner"],
                {CONF_KEEP_ON_ENTITIES: [keep_on]},
            )
        assert submitted["errors"] == {"base": "keep_on_entity_own"}, keep_on


# ---------------------------------------------------------------------------
# A brightness percentage below 1 counts as blank
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        (
            {CONF_STANDBY_BRIGHTNESS: 0.5, CONF_STANDBY_COLOR_TEMP: 2700},
            {"base": "standby_color_requires_brightness"},
        ),
        ({CONF_WARN_BRIGHTNESS: 0.5, CONF_WARN_DURATION: 0}, {}),
        ({CONF_EFFECT_BRIGHTNESS: 0.5, CONF_EFFECT_DURATION: 0}, {}),
    ],
    ids=["standby_color", "warn", "effect"],
)
def test_color_rules_treat_a_brightness_below_one_percent_as_blank(
    settings: dict, expected: dict
) -> None:
    """The light truncates the percentage, so the rules judge it truncated."""
    assert _validate_colors(settings) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key",
    [
        CONF_AUTO_ON_BRIGHTNESS,
        CONF_EFFECT_BRIGHTNESS,
        CONF_WARN_BRIGHTNESS,
        CONF_STANDBY_BRIGHTNESS,
    ],
)
async def test_brightness_support_ignores_a_brightness_below_one_percent(
    hass: HomeAssistant, key: str
) -> None:
    """An on/off-only light can take a brightness the light will never send."""
    hass.states.async_set(PLAIN, "off", {"supported_color_modes": ["onoff"]})
    assert _validate_brightness_support(hass, {key: 0.5}, [PLAIN]) == {}
    assert _validate_brightness_support(hass, {key: 1}, [PLAIN]) == {
        "base": "brightness_unsupported"
    }


@pytest.mark.asyncio
async def test_remote_preset_needs_a_brightness_of_at_least_one_percent(
    hass: HomeAssistant,
) -> None:
    """A preset whose only value truncates to 0% has nothing to send."""
    cfg = {
        CONF_TARGET_LIGHTS: ["light.hall"],
        CONF_PRESET_1_BUTTONS_SINGLE: ["event.pico_fav"],
        CONF_PRESET_1_BRIGHTNESS: 0.5,
    }
    assert _validate_remote(hass, cfg) == {"base": "preset_values_required"}
    assert _validate_remote(hass, {**cfg, CONF_PRESET_1_BRIGHTNESS: 1}) == {}


# ---------------------------------------------------------------------------
# The turn-off timeout >= occupancy timeout check, from the sensor's side
# ---------------------------------------------------------------------------


def _referencing_light(scheduled: bool, key: str, sensor: str) -> MockConfigEntry:
    """A 60 s light, or a Virtual Scheduled Light's inside settings, that references the
    sensor."""
    if not scheduled:
        return _light_entry("Hall", "hall", **{key: sensor})
    entry = _scheduled_light_entry("Hall", "hall")
    entry.data[CONF_INSIDE_SCHEDULE_SETTINGS][key] = sensor
    return entry


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduled", [False, True], ids=["light", "scheduled_light"])
@pytest.mark.parametrize("key", [CONF_OCCUPANCY_SENSOR, CONF_MAINTAIN_OCCUPANCY_SENSOR])
async def test_occupancy_options_check_lights_using_it_in_either_role(
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    scheduled: bool,
    key: str,
) -> None:
    """Raising a sensor's occupancy timeout above the turn-off timeout of a light
    that references it is rejected."""
    await _setup_night_schedule(hass)
    await setup_entries(
        hass,
        occupancy_entry,
        _referencing_light(scheduled, key, "binary_sensor.test_occupancy"),
    )

    for seconds, error in ((61, "occupancy_timeout_too_long"), (60, None)):
        result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Test Occupancy",
                CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
                CONF_OCCUPANCY_TIMEOUT: seconds,
                SECTION_ADVANCED: {},
            },
        )
        if error:
            assert result["errors"] == {CONF_OCCUPANCY_TIMEOUT: error}
        else:
            assert result["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outer_first", [True, False], ids=["outer_first", "inner_first"]
)
async def test_occupancy_options_check_lights_through_nested_combined_sensors(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, outer_first: bool
) -> None:
    """A light on an outer combined sensor references the sensors two levels down."""
    outer = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Outer",
            CONF_TRIGGER_SENSORS: ["binary_sensor.inner"],
        },
    )
    inner = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Inner",
            CONF_MAINTAIN_SENSORS: ["binary_sensor.test_occupancy"],
            CONF_TRIGGER_SENSORS: [],
        },
    )
    combined = (outer, inner) if outer_first else (inner, outer)
    await setup_entries(hass, occupancy_entry, *combined)
    assert [
        entry_settings(e)[CONF_NAME]
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e)[CONF_ENTITY_TYPE] == ENTITY_TYPE_COMBINED_OCCUPANCY
    ] == (["Outer", "Inner"] if outer_first else ["Inner", "Outer"])
    await setup_entries(
        hass, _light_entry("Hall", "hall", occupancy_sensor="binary_sensor.outer")
    )

    result = await hass.config_entries.options.async_init(occupancy_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 120,
            SECTION_ADVANCED: {},
        },
    )
    assert result["errors"] == {CONF_OCCUPANCY_TIMEOUT: "occupancy_timeout_too_long"}


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [ASSIGN_ROLE_OCCUPANCY, ASSIGN_ROLE_MAINTAIN])
async def test_assign_occupancy_accepts_a_timeout_equal_to_the_sensors(
    hass: HomeAssistant, occupancy_entry: MockConfigEntry, role: str
) -> None:
    """The check is turn-off timeout >= occupancy timeout, so equal is enough."""
    equal = _light_entry("Closet", "closet", timeout=30)  # the sensor's 30 s
    await setup_entries(hass, occupancy_entry, equal)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ASSIGN_SENSOR: "binary_sensor.test_occupancy", CONF_ASSIGN_ROLE: role},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ASSIGN_LIGHTS: ["light.closet"]}
    )
    assert result["reason"] == "assign_done"
    assert result["description_placeholders"]["assigned"] == "1"


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["create", "options"])
@pytest.mark.parametrize(
    ("standby", "modes", "error"),
    [
        ({CONF_STANDBY_COLOR_TEMP: 3000}, ["brightness"], "color_temp_unsupported"),
        ({CONF_STANDBY_RGB_COLOR: [255, 0, 0]}, ["brightness"], "color_unsupported"),
        ({CONF_STANDBY_RGB_COLOR: [255, 0, 0]}, ["color_temp"], "color_unsupported"),
        ({CONF_STANDBY_COLOR_TEMP: 3000}, ["color_temp"], None),
        ({CONF_STANDBY_RGB_COLOR: [255, 0, 0]}, ["rgb"], None),
    ],
    ids=[
        "color_temp_on_dimmer",
        "rgb_on_dimmer",
        "rgb_on_tunable",
        "color_temp",
        "rgb",
    ],
)
async def test_standby_color_needs_a_light_that_can_show_it(
    hass: HomeAssistant, flow: str, standby: dict, modes: list[str], error: str | None
) -> None:
    """A standby color that no chosen light can show is rejected, as other colors
    are."""
    hass.states.async_set("light.porch_real", "off", {"supported_color_modes": modes})
    if flow == "create":
        manager = hass.config_entries.flow
        result = await _reach_scheduled_light_inside(hass)
    else:
        await _setup_night_schedule(hass)
        entry = _scheduled_light_entry("Porch", "porch")
        await setup_entries(hass, entry)
        manager = hass.config_entries.options
        result = await manager.async_init(entry.entry_id)
        result = await manager.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Porch",
                CONF_LIGHTS: ["light.porch_real"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
            },
        )
        result = await manager.async_configure(
            result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
        )
    assert result["step_id"] == "scheduled_light_inside"

    result = await manager.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 30,
            SECTION_STANDBY: {CONF_STANDBY_BRIGHTNESS: 1, **standby},
        },
    )
    if error:
        assert result["step_id"] == "scheduled_light_inside"
        assert result["errors"] == {"base": error}
    else:
        assert result["type"] == FlowResultType.CREATE_ENTRY


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("schedule", "mode", "choice", "saved"),
    [
        (False, None, MATCH_SCHEDULE_AFTER_RESTART_INSIDE, False),
        (True, SCHEDULE_MODE_GATE_TURN_OFF, MATCH_SCHEDULE_AFTER_RESTART_INSIDE, False),
        (True, SCHEDULE_MODE_FOLLOW, MATCH_SCHEDULE_AFTER_RESTART_INSIDE, True),
        (False, None, MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND, True),
    ],
)
async def test_light_flow_match_schedule_after_restart_needs_follow(
    hass: HomeAssistant,
    schedule_entry: MockConfigEntry,
    schedule: bool,
    mode: str | None,
    choice: str,
    saved: bool,
) -> None:
    """Only a Follow light can match its schedule after a restart; As found saves."""
    await setup_entries(hass, schedule_entry)
    sensors = {CONF_MATCH_SCHEDULE_AFTER_RESTART: choice}
    if schedule:
        sensors[CONF_SCHEDULE_SENSOR] = "binary_sensor.test_schedule"
        sensors[CONF_SCHEDULE_MODE] = mode
    result = await _reach_light_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            **EMPTY_LIGHT_CREATE_SECTIONS,
            SECTION_SENSORS: sensors,
        },
    )
    if saved:
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_MATCH_SCHEDULE_AFTER_RESTART] == choice
    else:
        assert result["type"] == FlowResultType.FORM
        assert result["errors"] == {"base": "match_schedule_after_restart_needs_follow"}


@pytest.mark.asyncio
async def test_light_options_reject_match_schedule_after_restart_in_gate_mode(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Switching a Follow light to a Gate mode must also drop its match choice."""
    light = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: "Hall Light",
            CONF_LIGHTS: ["light.hall"],
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_schedule",
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_FOLLOW,
            CONF_MATCH_SCHEDULE_AFTER_RESTART: MATCH_SCHEDULE_AFTER_RESTART_INSIDE,
        },
    )
    await setup_entries(hass, schedule_entry, light)
    result = await hass.config_entries.options.async_init(light.entry_id)

    def _submit(choice: str):
        return hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                **EMPTY_LIGHT_SECTIONS,
                CONF_NAME: "Hall Light",
                CONF_LIGHTS: ["light.hall"],
                CONF_TURN_OFF_TIMEOUT: 60,
                SECTION_SENSORS: {
                    CONF_SCHEDULE_SENSOR: "binary_sensor.test_schedule",
                    CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_TURN_OFF,
                    CONF_MATCH_SCHEDULE_AFTER_RESTART: choice,
                },
            },
        )

    result = await _submit(MATCH_SCHEDULE_AFTER_RESTART_INSIDE)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "match_schedule_after_restart_needs_follow"}

    result = await _submit(MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cfg = entry_settings(light)
    assert cfg[CONF_SCHEDULE_MODE] == SCHEDULE_MODE_GATE_TURN_OFF
    assert (
        cfg[CONF_MATCH_SCHEDULE_AFTER_RESTART] == MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND
    )


@pytest.mark.asyncio
async def test_discover_light_defaults_reject_match_schedule_without_follow(
    hass: HomeAssistant,
) -> None:
    """The discovery defaults form rejects a match choice with no Follow schedule."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
    )
    assert result["step_id"] == "discover_light_defaults"

    def _submit(choice: str):
        return hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                **EMPTY_LIGHT_SECTIONS,
                SECTION_SENSORS: {CONF_MATCH_SCHEDULE_AFTER_RESTART: choice},
            },
        )

    result = await _submit(MATCH_SCHEDULE_AFTER_RESTART_INSIDE)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "discover_light_defaults"
    assert result["errors"] == {"base": "match_schedule_after_restart_needs_follow"}

    result = await _submit(MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND)
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()
    created = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_LIGHTS) == ["light.desk"]
    ]
    assert len(created) == 1
    assert (
        created[0].data[CONF_MATCH_SCHEDULE_AFTER_RESTART]
        == MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND
    )


@pytest.mark.asyncio
async def test_convert_to_scheduled_strips_the_match_choice(
    hass: HomeAssistant,
) -> None:
    """The match choice that every light form saves stays out of both settings sets."""
    source = _light_entry(
        "Kitchen",
        "kitchen",
        schedule_sensor="binary_sensor.night",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        match_schedule_after_restart=MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    )
    hass.states.async_set("binary_sensor.night", "off")
    await setup_entries(hass, source)

    await _convert(hass, "convert_to_scheduled", "light.kitchen")
    cfg = entry_settings(source)
    assert cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert CONF_MATCH_SCHEDULE_AFTER_RESTART not in cfg
    assert CONF_MATCH_SCHEDULE_AFTER_RESTART not in cfg[CONF_INSIDE_SCHEDULE_SETTINGS]
    assert CONF_MATCH_SCHEDULE_AFTER_RESTART not in cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS]


# ---------------------------------------------------------------------------
# Turn-on and turn-off triggers
# ---------------------------------------------------------------------------

# As the frontend's trigger editor submits them, and as the selector stores them.
_SUBMITTED_ON = [
    {"trigger": "state", "entity_id": ["lock.back_door"], "to": "unlocked"}
]
_SUBMITTED_OFF = [{"trigger": "state", "entity_id": ["lock.back_door"], "to": "locked"}]
_STORED_ON = [{"platform": "state", "entity_id": ["lock.back_door"], "to": "unlocked"}]
_STORED_OFF = [{"platform": "state", "entity_id": ["lock.back_door"], "to": "locked"}]
_TRIGGER_FIELDS = {
    CONF_TURN_ON_TRIGGERS: _SUBMITTED_ON,
    CONF_TURN_OFF_TRIGGERS: _SUBMITTED_OFF,
}
# The selector takes it, but the state trigger needs an entity.
_REJECTED_TRIGGER = {"trigger": "state", "to": "locked"}


@pytest.fixture
async def trigger_platforms(hass: HomeAssistant) -> None:
    """Load the integration that provides the state trigger, as a real start does."""
    assert await async_setup_component(hass, "homeassistant", {})


def _suggested_triggers(result: dict) -> dict:
    """The triggers a light form prefills, by field."""
    sensors = _suggested_values(result["data_schema"])[SECTION_SENSORS]
    return {
        key: sensors[key]
        for key in (CONF_TURN_ON_TRIGGERS, CONF_TURN_OFF_TRIGGERS)
        if key in sensors
    }


@pytest.mark.asyncio
@pytest.mark.usefixtures("trigger_platforms")
async def test_light_triggers_round_trip_through_create_and_options(
    hass: HomeAssistant,
) -> None:
    """Both fields sit in Sensors & triggers after the keep-on entities, are
    stored as Home Assistant stores an automation's, prefill the options form,
    and can be changed and cleared there."""
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
    )
    sensors = next(
        value.schema.schema
        for marker, value in result["data_schema"].schema.items()
        if str(marker) == SECTION_SENSORS
    )
    assert [str(marker) for marker in sensors][-3:] == [
        CONF_KEEP_ON_ENTITIES,
        CONF_TURN_ON_TRIGGERS,
        CONF_TURN_OFF_TRIGGERS,
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_CREATE_SECTIONS,
            CONF_NAME: "Porch",
            CONF_LIGHTS: ["light.porch_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: _TRIGGER_FIELDS,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TURN_ON_TRIGGERS] == _STORED_ON
    assert result["data"][CONF_TURN_OFF_TRIGGERS] == _STORED_OFF
    entry = result["result"]
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert _suggested_triggers(result) == {
        CONF_TURN_ON_TRIGGERS: _STORED_ON,
        CONF_TURN_OFF_TRIGGERS: _STORED_OFF,
    }
    # Saved as prefilled, the turn-off trigger stays; the turn-on one is cleared.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_NAME: "Porch",
            CONF_LIGHTS: ["light.porch_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_TURN_OFF_TRIGGERS: _STORED_OFF},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cfg = entry_settings(entry)
    assert cfg[CONF_TURN_OFF_TRIGGERS] == _STORED_OFF
    assert CONF_TURN_ON_TRIGGERS not in cfg


@pytest.mark.asyncio
@pytest.mark.usefixtures("trigger_platforms")
async def test_scheduled_light_stores_triggers_for_each_settings_set(
    hass: HomeAssistant,
) -> None:
    """Each settings set has its own triggers, and its options form prefills them."""
    await _setup_night_schedule(hass)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            SECTION_ADVANCED: {},
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_TURN_ON_TRIGGERS: _SUBMITTED_ON},
        },
    )
    assert result["step_id"] == "scheduled_light_inside"
    # The inside form starts from the outside settings, triggers included.
    assert _suggested_triggers(result) == {CONF_TURN_ON_TRIGGERS: _STORED_ON}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_TURN_OFF_TRIGGERS: _SUBMITTED_OFF},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    outside = result["data"][CONF_OUTSIDE_SCHEDULE_SETTINGS]
    inside = result["data"][CONF_INSIDE_SCHEDULE_SETTINGS]
    assert outside[CONF_TURN_ON_TRIGGERS] == _STORED_ON
    assert CONF_TURN_OFF_TRIGGERS not in outside
    assert inside[CONF_TURN_OFF_TRIGGERS] == _STORED_OFF
    assert CONF_TURN_ON_TRIGGERS not in inside
    entry = result["result"]
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hallway",
            CONF_LIGHTS: ["light.hallway_real"],
            CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
            CONF_SCHEDULE_END_ACTION: SCHEDULE_END_ACTION_KEEP,
        },
    )
    assert result["step_id"] == "scheduled_light_outside"
    assert _suggested_triggers(result) == {CONF_TURN_ON_TRIGGERS: _STORED_ON}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_TURN_ON_TRIGGERS: _STORED_ON},
        },
    )
    assert result["step_id"] == "scheduled_light_inside"
    assert _suggested_triggers(result) == {CONF_TURN_OFF_TRIGGERS: _STORED_OFF}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: {CONF_TURN_OFF_TRIGGERS: _STORED_OFF},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    cfg = entry_settings(entry)
    assert cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_TURN_ON_TRIGGERS] == _STORED_ON
    assert cfg[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TRIGGERS] == _STORED_OFF


@pytest.mark.asyncio
@pytest.mark.usefixtures("trigger_platforms")
async def test_discovered_lights_each_get_the_triggers(hass: HomeAssistant) -> None:
    """The shared settings form of a discovery stores them on every pick."""
    hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
    hass.states.async_set("light.shelf", "off", {"friendly_name": "Shelf Lamp"})
    result = await _reach_discovery_select(hass, "discover_light")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk", "light.shelf"]}
    )
    assert result["step_id"] == "discover_light_defaults"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_TURN_OFF_TIMEOUT: 300,
            SECTION_SENSORS: _TRIGGER_FIELDS,
        },
    )
    assert result["type"] == FlowResultType.ABORT
    await hass.async_block_till_done()

    created = [
        entry_settings(e)
        for e in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(e).get(CONF_ENTITY_TYPE) == ENTITY_TYPE_LIGHT
    ]
    assert len(created) == 2
    for cfg in created:
        assert cfg[CONF_TURN_ON_TRIGGERS] == _STORED_ON
        assert cfg[CONF_TURN_OFF_TRIGGERS] == _STORED_OFF


@pytest.mark.asyncio
@pytest.mark.usefixtures("trigger_platforms")
@pytest.mark.parametrize(
    ("key", "error"),
    [
        (CONF_TURN_ON_TRIGGERS, "turn_on_trigger_invalid"),
        (CONF_TURN_OFF_TRIGGERS, "turn_off_trigger_invalid"),
    ],
)
@pytest.mark.parametrize(
    "form",
    ["create", "options", "discover", "scheduled_outside", "scheduled_inside"],
)
async def test_light_forms_reject_a_trigger_home_assistant_rejects(
    hass: HomeAssistant, form: str, key: str, error: str
) -> None:
    """Each of the five light forms names the trigger's position and Home
    Assistant's reason, and keeps what was entered."""
    triggers = [_SUBMITTED_OFF[0], _REJECTED_TRIGGER]
    sections = {**EMPTY_LIGHT_SECTIONS, SECTION_SENSORS: {key: triggers}}
    flows = hass.config_entries.flow
    if form == "create":
        result = await _start_create(hass)
        result = await flows.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT}
        )
        submission = {
            **sections,
            SECTION_ADVANCED: {},
            CONF_NAME: "Porch",
            CONF_LIGHTS: ["light.porch_real"],
            CONF_TURN_OFF_TIMEOUT: 300,
        }
    elif form == "options":
        hall = _light_entry("Hall", "hall")
        await setup_entries(hass, hall)
        flows = hass.config_entries.options
        result = await flows.async_init(hall.entry_id)
        submission = {
            **sections,
            CONF_NAME: "Hall",
            CONF_LIGHTS: ["light.hall_real"],
            CONF_TURN_OFF_TIMEOUT: 60,
        }
    elif form == "discover":
        hass.states.async_set("light.desk", "off", {"friendly_name": "Desk Lamp"})
        result = await _reach_discovery_select(hass, "discover_light")
        result = await flows.async_configure(
            result["flow_id"], {CONF_SELECTED_ENTITIES: ["light.desk"]}
        )
        submission = {**sections, CONF_TURN_OFF_TIMEOUT: 300}
    else:
        await _setup_night_schedule(hass)
        result = await _start_create(hass)
        result = await flows.async_configure(
            result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT}
        )
        result = await flows.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Hallway",
                CONF_LIGHTS: ["light.hallway_real"],
                CONF_SCHEDULE_SENSOR: "binary_sensor.night_schedule",
                SECTION_ADVANCED: {},
            },
        )
        submission = {**sections, CONF_TURN_OFF_TIMEOUT: 300}
        if form == "scheduled_inside":
            result = await flows.async_configure(
                result["flow_id"], {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
            )
            submission[SECTION_STANDBY] = {}
    step_id = result["step_id"]

    result = await flows.async_configure(result["flow_id"], submission)

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == step_id
    assert result["errors"] == {"base": error}
    assert result["description_placeholders"]["position"] == "2"
    assert "entity_id" in result["description_placeholders"]["reason"]
    kept = _suggested_values(result["data_schema"])[SECTION_SENSORS][key]
    assert [trigger.get("to") for trigger in kept] == ["locked", "locked"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("trigger_platforms")
async def test_convert_to_scheduled_keeps_turn_on_triggers_inside_only(
    hass: HomeAssistant,
) -> None:
    """Outside its gate-mode window a turn-on trigger was blocked, so the outside
    settings start without it, as without the sensors; the turn-off triggers,
    which acted there too, stay in both."""
    source = _light_entry(
        "Kitchen",
        "kitchen",
        schedule_sensor="binary_sensor.night",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        **{CONF_TURN_ON_TRIGGERS: _STORED_ON, CONF_TURN_OFF_TRIGGERS: _STORED_OFF},
    )
    hass.states.async_set("binary_sensor.night", "off")
    await setup_entries(hass, source)

    await _convert(hass, "convert_to_scheduled", "light.kitchen")
    cfg = entry_settings(source)
    inside = cfg[CONF_INSIDE_SCHEDULE_SETTINGS]
    outside = cfg[CONF_OUTSIDE_SCHEDULE_SETTINGS]
    assert inside[CONF_TURN_ON_TRIGGERS] == _STORED_ON
    assert inside[CONF_TURN_OFF_TRIGGERS] == _STORED_OFF
    assert CONF_TURN_ON_TRIGGERS not in outside
    assert outside[CONF_TURN_OFF_TRIGGERS] == _STORED_OFF


@pytest.mark.parametrize("name", ["strings.json", "translations/en.json"])
def test_scheduled_light_help_names_no_schedule_gate(name: str) -> None:
    """A Virtual Scheduled Light's schedule picks its settings and gates nothing."""
    texts = json.loads((Path(molight.__file__).parent / name).read_text("utf-8"))
    for flow in ("config", "options"):
        steps = {
            step: json.dumps(text)
            for step, text in texts[flow]["step"].items()
            if step.startswith("scheduled_light")
        }
        assert {"scheduled_light_outside", "scheduled_light_inside"} <= set(steps)
        assert [step for step, text in steps.items() if "gate-mode" in text] == []
