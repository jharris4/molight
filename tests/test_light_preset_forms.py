"""The forms of Virtual Light Presets: making one, editing it, offering it on a light.

`Form` submits what a form shows plus the changes a test names, as the frontend
does, and checks that everything shown has a text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.data_entry_flow import FlowResultType, InvalidData, section
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import molight
from custom_components.molight.const import (
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_AUTO_ON_COLOR_TEMP,
    CONF_AUTO_ON_RGB_COLOR,
    CONF_AUTO_ON_TRANSITION,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_BRIGHTNESS,
    CONF_EFFECT_DURATION,
    CONF_EFFECT_TRANSITION,
    CONF_ENTITY_ID,
    CONF_ENTITY_TYPE,
    CONF_FALSE_OFF_DELAY,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_MAINTAIN_SENSORS,
    CONF_MATCH_SCHEDULE_AFTER_RESTART,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_PRESET_TYPE,
    CONF_SCHEDULE_END_ACTION,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_SENSOR,
    CONF_SELECTED_ENTITIES,
    CONF_SETTINGS_PRESET,
    CONF_SETTINGS_PRESETS,
    CONF_STANDBY_BRIGHTNESS,
    CONF_STANDBY_COLOR_TEMP,
    CONF_START_FROM_LIGHT,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    CONF_TURN_ON_TRIGGERS,
    CONF_WARN_DURATION,
    DOMAIN,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_LIGHT_PRESET,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE,
    OPTION_OWN_SETTINGS,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_MODE_GATE_KEEP,
)
from custom_components.molight.helpers import entry_settings
from tests.conftest import settle
from tests.real_entities import RealLight, RealSelect, add_real, change_entity_id
from tests.test_config_flow import (
    _form_values,
    _reach_discovery_select,
    _start_create,
)
from tests.test_light_preset import (
    LIGHT,
    PICKER,
    REAL,
    TIMER,
    _by_schedule,
    _finishes_in,
    _light,
    _pick,
    _preset,
    _start,
    _turn,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

KINDS = (ENTITY_TYPE_LIGHT, ENTITY_TYPE_SCHEDULED_LIGHT)
both_kinds = pytest.mark.parametrize("kind", KINDS)
both_flows = pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
SCHEDULE = "binary_sensor.test_schedule"
OCCUPANCY = "binary_sensor.test_occupancy"
WLED = "select.wled"
SETS = (CONF_OUTSIDE_SCHEDULE_SETTINGS, CONF_INSIDE_SCHEDULE_SETTINGS)
FIRST_STEP = {
    ENTITY_TYPE_LIGHT: "preset_light",
    ENTITY_TYPE_SCHEDULED_LIGHT: "preset_scheduled_light",
}
TEXTS = json.loads((Path(molight.__file__).parent / "strings.json").read_text("utf-8"))


class Form:
    """One open flow, at the form it shows now."""

    def __init__(self, hass: HomeAssistant, flow: str, result: dict) -> None:
        self.hass = hass
        self._flow = flow
        self._manager = (
            hass.config_entries.flow
            if flow == "config"
            else hass.config_entries.options
        )
        self._show(result)

    def _show(self, result: dict) -> None:
        self.result = result
        if result["type"] is FlowResultType.FORM:
            self._check_texts()

    def _check_texts(self) -> None:
        """Every field and error has a text, whose placeholders are all given."""
        texts = TEXTS[self._flow]
        step = texts["step"][self.step]
        shown = [step["title"], step["description"]]
        for marker, value in self.result["data_schema"].schema.items():
            if not isinstance(value, section):
                shown.append(step["data"][str(marker)])
                shown.append(step.get("data_description", {}).get(str(marker), ""))
                continue
            part = step["sections"][str(marker)]
            shown += [part["name"], part["description"]]
            for field in value.schema.schema:
                shown.append(part["data"][str(field)])
                shown.append(part.get("data_description", {}).get(str(field), ""))
        shown += [texts["error"][error] for error in (self.errors or {}).values()]
        given = self.result["description_placeholders"] or {}
        assert set(re.findall(r"\{(\w+)\}", " ".join(shown))) <= set(given)

    @property
    def step(self) -> str:
        return self.result["step_id"]

    @property
    def errors(self) -> dict[str, str] | None:
        return self.result.get("errors")

    @property
    def placeholders(self) -> dict[str, str]:
        return self.result["description_placeholders"]

    @property
    def fields(self) -> dict[str, Any]:
        """The selector of every field, also of those in sections."""
        fields: dict[str, Any] = {}
        for marker, value in self.result["data_schema"].schema.items():
            fields[str(marker)] = value
            if isinstance(value, section):
                fields |= {str(k): v for k, v in value.schema.schema.items()}
        return fields

    @property
    def values(self) -> dict[str, Any]:
        """What the form shows, without its sections."""
        values: dict[str, Any] = {}
        for key, value in _form_values(self.result["data_schema"]).items():
            values |= value if isinstance(value, dict) else {key: value}
        return values

    async def submit(self, **changes: Any) -> Form:
        """Submit the form as shown, with some fields changed, or cleared with None."""
        schema = self.result["data_schema"].schema
        values = _form_values(self.result["data_schema"])
        for key, value in changes.items():
            holder = values
            for marker, part in schema.items():
                if isinstance(part, section) and key in part.schema.schema:
                    holder = values[str(marker)]
            holder[key] = value
        for holder in (values, *[v for v in values.values() if isinstance(v, dict)]):
            for key in [k for k, v in holder.items() if v is None]:
                del holder[key]
        self._show(await self._manager.async_configure(self.result["flow_id"], values))
        await settle(self.hass)
        return self

    @property
    def saved(self) -> bool:
        return self.result["type"] is FlowResultType.CREATE_ENTRY


async def _new(
    hass: HomeAssistant,
    kind: str,
    *,
    preset: bool = True,
    start_from: str | None = None,
) -> Form:
    """Open the first form of a new preset, or of a new light."""
    form = Form(hass, "config", await _start_create(hass))
    if not preset:
        return await form.submit(**{CONF_ENTITY_TYPE: kind})
    await form.submit(**{CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET})
    assert form.step == "light_preset"
    await form.submit(**{CONF_PRESET_TYPE: kind})
    if form.step == "preset_start":
        await form.submit(**{CONF_START_FROM_LIGHT: start_from})
    return form


async def _configure(hass: HomeAssistant, entry: MockConfigEntry) -> Form:
    return Form(
        hass, "options", await hass.config_entries.options.async_init(entry.entry_id)
    )


async def _open_preset(
    hass: HomeAssistant, kind: str, *, editing: bool, name: str = "Tree"
) -> Form:
    """Open the first form of a new preset, or of a stored one."""
    if not editing:
        return await _new(hass, kind)
    preset = _preset(name, kind, **_settings(kind))
    await _add(hass, preset)
    return await _configure(hass, preset)


async def _add(hass: HomeAssistant, *entries: MockConfigEntry) -> None:
    for entry in entries:
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)


def _settings(kind: str, **changes: Any) -> dict[str, Any]:
    """Return valid settings for a light or preset, changed in its last settings set."""
    if kind == ENTITY_TYPE_LIGHT:
        return {**TIMER, **changes}
    return _by_schedule(
        SCHEDULE,
        outside={CONF_TURN_OFF_TIMEOUT: 900},
        inside={CONF_TURN_OFF_TIMEOUT: 1800, **changes},
    )


async def _to_settings(form: Form, kind: str, **first: Any) -> Form:
    """Go on to the form with the last settings set."""
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        await form.submit(**{CONF_SCHEDULE_SENSOR: SCHEDULE, **first})
        assert not form.errors, form.errors
        await form.submit()
        assert form.step == "preset_inside"
    return form


async def _finish(form: Form, kind: str, name: str = "Tree", **settings: Any) -> Form:
    """Submit a preset's forms, the last settings with changes."""
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        await _to_settings(form, kind, **{CONF_NAME: name})
        return await form.submit(**settings)
    return await form.submit(**{CONF_NAME: name, **settings})


async def _save_light(form: Form, **first: Any) -> Form:
    """Submit a light's forms, the first with changes."""
    await form.submit(**first)
    while form.result["type"] is FlowResultType.FORM and not form.errors:
        await form.submit()
    return form


def _entry(hass: HomeAssistant, name: str) -> ConfigEntry:
    (entry,) = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry_settings(entry)[CONF_NAME] == name
    ]
    return entry


def _last_set(kind: str, settings: dict[str, Any]) -> dict[str, Any]:
    if kind == ENTITY_TYPE_LIGHT:
        return settings
    return settings[CONF_INSIDE_SCHEDULE_SETTINGS]


@pytest.fixture(autouse=True)
async def _sensors(
    hass: HomeAssistant,
    schedule_entry: MockConfigEntry,
    occupancy_entry: MockConfigEntry,
) -> None:
    await _add(hass, schedule_entry, occupancy_entry)


# ----------------------------------------------------------------------
# Making a preset
# ----------------------------------------------------------------------


async def test_a_new_regular_preset_is_stored(hass: HomeAssistant) -> None:
    """With no light to start from, its only form follows the question of its kind."""
    form = Form(hass, "config", await _start_create(hass))
    await form.submit(**{CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET})
    assert form.step == "light_preset"
    await form.submit(**{CONF_PRESET_TYPE: ENTITY_TYPE_LIGHT})
    assert form.step == "preset_light"
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 300
    assert not {CONF_LIGHTS, CONF_ENTITY_ID, CONF_SETTINGS_PRESETS} & set(form.fields)

    await form.submit(**{CONF_NAME: " Tree ", CONF_TURN_OFF_TIMEOUT: 120})

    assert form.saved
    entry = form.result["result"]
    assert entry.title == "Tree"
    assert entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET
    assert entry.data[CONF_PRESET_TYPE] == ENTITY_TYPE_LIGHT
    assert entry.data[CONF_NAME] == "Tree"
    assert entry.data[CONF_TURN_OFF_TIMEOUT] == 120
    assert CONF_LIGHTS not in entry.data


async def test_a_new_scheduled_preset_has_three_forms(hass: HomeAssistant) -> None:
    """The inside settings start as a copy of the outside ones, as a light's do."""
    form = await _new(hass, ENTITY_TYPE_SCHEDULED_LIGHT)
    assert form.step == "preset_scheduled_light"
    assert set(form.fields) == {
        CONF_NAME,
        CONF_SCHEDULE_SENSOR,
        CONF_SCHEDULE_END_ACTION,
    }
    await form.submit(**{CONF_NAME: "Tree", CONF_SCHEDULE_SENSOR: SCHEDULE})
    assert form.step == "preset_outside"
    assert CONF_STANDBY_BRIGHTNESS not in form.fields
    await form.submit(**{CONF_TURN_OFF_TIMEOUT: 77})
    assert form.step == "preset_inside"
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 77
    await form.submit(**{CONF_TURN_OFF_TIMEOUT: None, CONF_STANDBY_BRIGHTNESS: 5})

    assert form.saved
    data = form.result["result"].data
    assert data[CONF_PRESET_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert data[CONF_SCHEDULE_SENSOR] == SCHEDULE
    assert CONF_TURN_OFF_TIMEOUT not in data
    assert data[CONF_OUTSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] == 77
    assert data[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_TURN_OFF_TIMEOUT] is None
    assert data[CONF_INSIDE_SCHEDULE_SETTINGS][CONF_STANDBY_BRIGHTNESS] == 5


@both_kinds
@both_flows
async def test_a_preset_with_a_turn_on_selection_gets_its_step(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    hass.states.async_set(WLED, "Warm", {"options": ["Warm", "Chase"]})
    hass.states.async_set("input_select.mood", "Calm", {"options": ["Calm"]})
    form = await _open_preset(hass, kind, editing=editing)
    await _finish(form, kind, **{CONF_TURN_ON_SELECTION_ENTITIES: [WLED]})
    assert form.step.endswith("light_selection")
    await form.submit(
        **{
            CONF_TURN_ON_SELECTION_OPTION: "Chase",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: "input_select.mood",
        }
    )
    assert form.errors == {
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
            "turn_on_selection_source_no_matching_options"
        )
    }
    await form.submit(**{CONF_TURN_ON_SELECTION_SOURCE_ENTITY: None})

    assert form.saved
    settings = _last_set(kind, entry_settings(_entry(hass, "Tree")))
    assert settings[CONF_TURN_ON_SELECTION_OPTION] == "Chase"

    # Configure shows the option again, and clearing the entities drops it.
    form = await _configure(hass, _entry(hass, "Tree"))
    await _finish(form, kind)
    assert form.values[CONF_TURN_ON_SELECTION_OPTION] == "Chase"
    await form.submit()
    form = await _configure(hass, _entry(hass, "Tree"))
    await _finish(form, kind, **{CONF_TURN_ON_SELECTION_ENTITIES: None})
    assert form.saved
    settings = _last_set(kind, entry_settings(_entry(hass, "Tree")))
    assert CONF_TURN_ON_SELECTION_OPTION not in settings


# ----------------------------------------------------------------------
# Start from the settings of
# ----------------------------------------------------------------------


@both_kinds
async def test_only_lights_of_the_chosen_kind_are_offered(
    hass: HomeAssistant, kind: str
) -> None:
    await _start(
        hass,
        _light(name="Regular"),
        _light(
            name="By Schedule",
            lights=["light.real_2"],
            kind=ENTITY_TYPE_SCHEDULED_LIGHT,
            **_by_schedule(SCHEDULE),
        ),
    )
    form = Form(hass, "config", await _start_create(hass))
    await form.submit(**{CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET})
    await form.submit(**{CONF_PRESET_TYPE: kind})

    assert form.step == "preset_start"
    assert form.fields[CONF_START_FROM_LIGHT].config["include_entities"] == [
        "light.regular" if kind == ENTITY_TYPE_LIGHT else "light.by_schedule"
    ]
    # It is optional: left blank, the forms start from the defaults.
    await form.submit()
    assert form.step == FIRST_STEP[kind]
    assert CONF_NAME not in form.values


LOOK = {
    CONF_AUTO_ON_BRIGHTNESS: 40,
    CONF_AUTO_ON_COLOR_TEMP: 2700,
    CONF_TURN_ON_SELECTION_ENTITIES: [WLED],
    CONF_TURN_ON_SELECTION_OPTION: "Chase",
}


async def test_the_settings_of_a_regular_light_are_copied(hass: HomeAssistant) -> None:
    """Its own ones, also while it uses a preset, and without its look."""
    other = _preset("Other", **{CONF_TURN_OFF_TIMEOUT: 999})
    light = _light(
        other,
        chosen=other,
        **{
            **LOOK,
            CONF_ENTITY_ID: "hall",
            CONF_TURN_OFF_TIMEOUT: 123,
            CONF_SCHEDULE_SENSOR: SCHEDULE,
            CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_KEEP,
            CONF_DOOR_SENSOR: "binary_sensor.door",
            CONF_AUTO_ON_TRANSITION: 2,
        },
    )
    await _start(hass, other, light)

    form = await _new(hass, ENTITY_TYPE_LIGHT, start_from=LIGHT)
    assert CONF_NAME not in form.values
    await form.submit(**{CONF_NAME: "Tree"})

    assert form.saved
    data = form.result["result"].data
    assert data[CONF_TURN_OFF_TIMEOUT] == 123
    assert data[CONF_SCHEDULE_SENSOR] == SCHEDULE
    assert data[CONF_SCHEDULE_MODE] == SCHEDULE_MODE_GATE_KEEP
    assert data[CONF_DOOR_SENSOR] == "binary_sensor.door"
    assert data[CONF_AUTO_ON_TRANSITION] == 2
    left_out = {
        *LOOK,
        CONF_LIGHTS,
        CONF_ENTITY_ID,
        CONF_SETTINGS_PRESET,
        CONF_SETTINGS_PRESETS,
    }
    assert not left_out & set(data)
    # A copy, not a link: the light keeps what it had.
    assert entry_settings(light)[CONF_AUTO_ON_BRIGHTNESS] == 40


async def test_the_settings_of_a_scheduled_light_are_copied(
    hass: HomeAssistant,
) -> None:
    """Both settings sets, the schedule, and what happens at its end."""
    await _start(
        hass,
        _light(
            kind=ENTITY_TYPE_SCHEDULED_LIGHT,
            **_by_schedule(
                SCHEDULE,
                end=SCHEDULE_END_ACTION_SWITCH,
                outside={**LOOK, CONF_TURN_OFF_TIMEOUT: 111},
                inside={
                    CONF_AUTO_ON_RGB_COLOR: [255, 0, 0],
                    CONF_TURN_OFF_TIMEOUT: None,
                    CONF_STANDBY_BRIGHTNESS: 5,
                },
            ),
        ),
    )

    form = await _new(hass, ENTITY_TYPE_SCHEDULED_LIGHT, start_from=LIGHT)
    assert form.values[CONF_SCHEDULE_SENSOR] == SCHEDULE
    await _finish(form, ENTITY_TYPE_SCHEDULED_LIGHT)

    assert form.saved
    data = form.result["result"].data
    assert data[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_SWITCH
    outside, inside = (data[settings_set] for settings_set in SETS)
    assert outside[CONF_TURN_OFF_TIMEOUT] == 111
    assert inside[CONF_TURN_OFF_TIMEOUT] is None
    assert inside[CONF_STANDBY_BRIGHTNESS] == 5
    for settings in (outside, inside):
        assert not {*LOOK, CONF_AUTO_ON_RGB_COLOR} & set(settings)


@both_kinds
async def test_a_timeout_that_a_light_never_stored_is_copied_as_its_default(
    hass: HomeAssistant, kind: str
) -> None:
    """A blank field would mean no timer instead."""
    light = _light(
        kind=kind,
        **_by_schedule(SCHEDULE) if kind == ENTITY_TYPE_SCHEDULED_LIGHT else {},
    )
    data = {**light.data}
    if kind == ENTITY_TYPE_LIGHT:
        del data[CONF_TURN_OFF_TIMEOUT]
        data[CONF_FALSE_OFF_DELAY] = 7
    else:
        data[CONF_INSIDE_SCHEDULE_SETTINGS] = {CONF_FALSE_OFF_DELAY: 7}
    light = MockConfigEntry(domain=DOMAIN, title="Hall", data=data, version=2)
    await _start(hass, light)

    form = await _to_settings(
        await _new(hass, kind, start_from=LIGHT), kind, **{CONF_NAME: "Tree"}
    )

    assert form.values[CONF_FALSE_OFF_DELAY] == 7
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 300


async def test_a_light_to_start_from_that_changed_while_the_page_was_open(
    hass: HomeAssistant,
) -> None:
    """A new entity ID is followed; a deleted light is an error."""
    hall, porch = _light(), _light(name="Porch", lights=["light.real_2"])
    await _start(hass, hall, porch)
    form = Form(hass, "config", await _start_create(hass))
    await form.submit(**{CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET})
    await form.submit()
    await hass.config_entries.async_remove(hall.entry_id)
    await change_entity_id(hass, "light.porch", "light.veranda")

    await form.submit(**{CONF_START_FROM_LIGHT: LIGHT})
    assert form.step == "preset_start"
    assert form.errors == {CONF_START_FROM_LIGHT: "reference_removed"}
    assert form.fields[CONF_START_FROM_LIGHT].config["include_entities"] == [
        "light.veranda"
    ]

    await form.submit(**{CONF_START_FROM_LIGHT: "light.veranda"})
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 60


async def test_a_new_entity_id_is_followed_on_the_start_page(
    hass: HomeAssistant,
) -> None:
    await _start(hass, _light())
    form = Form(hass, "config", await _start_create(hass))
    await form.submit(**{CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET})
    await form.submit()
    await change_entity_id(hass, LIGHT, "light.corridor")

    await form.submit(**{CONF_START_FROM_LIGHT: LIGHT})

    assert form.values[CONF_TURN_OFF_TIMEOUT] == 60


@both_kinds
async def test_a_copied_older_schedule_choice_can_be_kept(
    hass: HomeAssistant, kind: str
) -> None:
    """Schedule pickers once offered every MoLight binary sensor."""
    await _start(
        hass,
        _light(kind=kind, **{**_settings(kind), CONF_SCHEDULE_SENSOR: OCCUPANCY}),
    )

    form = await _new(hass, kind, start_from=LIGHT)
    if kind == ENTITY_TYPE_LIGHT:
        await form.submit(**{CONF_NAME: "Tree"})
    else:
        await form.submit(**{CONF_NAME: "Tree"})
        await form.submit()
        await form.submit()

    assert form.saved
    assert form.result["result"].data[CONF_SCHEDULE_SENSOR] == OCCUPANCY


# ----------------------------------------------------------------------
# Editing a preset
# ----------------------------------------------------------------------


@both_kinds
async def test_an_edited_preset_keeps_its_kind(hass: HomeAssistant, kind: str) -> None:
    """Configure opens with its settings, also after a save, and the light follows."""
    preset = _preset("Tree", kind, **_settings(kind, **{CONF_AUTO_ON_BRIGHTNESS: 40}))
    light = _light(preset, chosen=preset)
    offering = _light(preset, name="Porch", lights=["light.real_2"])
    await _start(hass, preset, light, offering, lit=True)
    before = hass.states.get("light.porch")

    for seconds in (120, 90):
        form = await _configure(hass, preset)
        assert form.step == FIRST_STEP[kind]
        assert form.values[CONF_NAME] == "Tree"
        await _to_settings(form, kind)
        assert form.values[CONF_AUTO_ON_BRIGHTNESS] == 40
        await form.submit(**{CONF_TURN_OFF_TIMEOUT: seconds})
        assert form.saved
        # The fixture's schedule is on at the tests' noon.
        assert _finishes_in(hass) == seconds

    assert not {CONF_ENTITY_TYPE, CONF_PRESET_TYPE, CONF_LIGHTS} & set(preset.options)
    assert preset.data[CONF_PRESET_TYPE] == kind
    assert hass.states.get("light.porch") is before


@both_kinds
async def test_a_renamed_preset_renames_its_entry_and_option(
    hass: HomeAssistant, kind: str
) -> None:
    preset = _preset("Tree", kind, **_settings(kind))
    await _start(hass, preset, _light(preset, chosen=preset))

    form = await _finish(await _configure(hass, preset), kind, "Holidays")

    assert form.saved
    assert preset.title == "Holidays"
    assert hass.states.get(PICKER).state == "Holidays"


# ----------------------------------------------------------------------
# The checks in a preset's own forms
# ----------------------------------------------------------------------

REJECTED = [
    (
        {CONF_OCCUPANCY_SENSOR: OCCUPANCY, CONF_TURN_OFF_TIMEOUT: 29},
        {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"},
        {CONF_TURN_OFF_TIMEOUT: 30},
    ),
    (
        {CONF_MAINTAIN_OCCUPANCY_SENSOR: OCCUPANCY, CONF_TURN_OFF_TIMEOUT: 29},
        {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"},
        {CONF_TURN_OFF_TIMEOUT: None},
    ),
    (
        {CONF_TURN_OFF_TIMEOUT: None, CONF_WARN_DURATION: 5},
        {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_blank_warning"},
        {CONF_WARN_DURATION: 0},
    ),
    (
        {CONF_EFFECT_DURATION: 3, CONF_EFFECT_TRANSITION: 4},
        {"base": "effect_transition_too_long"},
        {CONF_EFFECT_TRANSITION: 3},
    ),
    (
        {CONF_AUTO_ON_COLOR_TEMP: 2700, CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]},
        {"base": "auto_on_color_conflict"},
        {CONF_AUTO_ON_RGB_COLOR: None, "auto_on_color_mode": "color_temp"},
    ),
    (
        {CONF_EFFECT_BRIGHTNESS: 10},
        {"base": "effect_brightness_requires_duration"},
        {CONF_EFFECT_DURATION: 1},
    ),
    (
        {CONF_KEEP_ON_ENTITIES: ["light.real_1", "alert.x"]},
        None,
        {},
    ),
    (
        {CONF_TURN_ON_TRIGGERS: [{"trigger": "state", "to": "on"}]},
        {"base": "turn_on_trigger_invalid"},
        {
            CONF_TURN_ON_TRIGGERS: [
                {"trigger": "state", "entity_id": "input_boolean.x", "to": "on"}
            ]
        },
    ),
]


@both_kinds
@both_flows
@pytest.mark.parametrize(("settings", "errors", "correction"), REJECTED)
async def test_a_presets_settings_are_checked_like_a_lights(
    hass: HomeAssistant,
    kind: str,
    editing: bool,
    settings: dict,
    errors: dict | None,
    correction: dict,
) -> None:
    form = await _open_preset(hass, kind, editing=editing)
    await _finish(form, kind, **settings)
    if errors:
        assert form.errors == errors
        await form.submit(**correction)
    assert form.saved, form.errors


@both_flows
@pytest.mark.parametrize("settings_set", SETS)
async def test_each_settings_set_of_a_preset_is_checked(
    hass: HomeAssistant, editing: bool, settings_set: str
) -> None:
    form = await _open_preset(hass, ENTITY_TYPE_SCHEDULED_LIGHT, editing=editing)
    await form.submit(**{CONF_NAME: "Tree", CONF_SCHEDULE_SENSOR: SCHEDULE})
    if settings_set == CONF_INSIDE_SCHEDULE_SETTINGS:
        await form.submit()
    step = form.step
    await form.submit(**{CONF_OCCUPANCY_SENSOR: OCCUPANCY, CONF_TURN_OFF_TIMEOUT: 29})
    assert form.step == step
    assert form.errors == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}


async def test_a_preset_checks_its_standby(hass: HomeAssistant) -> None:
    form = await _new(hass, ENTITY_TYPE_SCHEDULED_LIGHT)
    await _finish(form, ENTITY_TYPE_SCHEDULED_LIGHT, **{CONF_STANDBY_COLOR_TEMP: 2700})
    assert form.errors == {"base": "standby_color_requires_brightness"}
    await form.submit(**{CONF_STANDBY_BRIGHTNESS: 5})
    assert form.saved


@both_flows
async def test_matching_the_schedule_needs_follow_in_a_preset_too(
    hass: HomeAssistant, editing: bool
) -> None:
    form = await _open_preset(hass, ENTITY_TYPE_LIGHT, editing=editing)
    match = {CONF_MATCH_SCHEDULE_AFTER_RESTART: MATCH_SCHEDULE_AFTER_RESTART_INSIDE}
    await form.submit(**{CONF_NAME: "Tree", **match})
    assert form.errors == {"base": "match_schedule_after_restart_needs_follow"}
    await form.submit(**{CONF_SCHEDULE_SENSOR: SCHEDULE})
    assert form.saved


@both_kinds
@both_flows
async def test_a_presets_schedule_has_to_be_a_schedule(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    """The picker hides other sensors; one that stops being a schedule is caught."""
    form = await _open_preset(hass, kind, editing=editing)
    # Not yet a MoLight sensor when the form opened, so the picker let it through.
    sensor = "binary_sensor.later"
    await _add(
        hass,
        MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
                CONF_NAME: "Later",
                CONF_TRIGGER_SENSORS: [OCCUPANCY],
            },
        ),
    )
    await form.submit(**{CONF_NAME: "Tree", CONF_SCHEDULE_SENSOR: sensor})
    field = "base" if kind == ENTITY_TYPE_LIGHT else CONF_SCHEDULE_SENSOR
    assert form.errors == {field: "schedule_sensor_not_schedule"}


@both_kinds
@both_flows
async def test_a_preset_accepts_what_a_light_cannot_show(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    """An on/off light that offers it simply comes on."""
    plain = {"supported_color_modes": ["onoff"], "supported_features": 0}
    hass.states.async_set("light.plain", "off", plain)
    shown = {
        CONF_AUTO_ON_BRIGHTNESS: 40,
        CONF_AUTO_ON_RGB_COLOR: [255, 0, 0],
        CONF_AUTO_ON_TRANSITION: 2,
    }
    form = await _finish(await _open_preset(hass, kind, editing=editing), kind, **shown)
    assert form.saved, form.errors

    light = _light(lights=["light.plain"])
    await _add(hass, light)
    offered = {CONF_SETTINGS_PRESETS: [_entry(hass, "Tree").entry_id]}
    form = await _save_light(await _configure(hass, light), **offered)
    assert form.saved, form.errors


# ----------------------------------------------------------------------
# Names
# ----------------------------------------------------------------------


@both_kinds
@both_flows
@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("  ", "name_required"),
        ("Porch", "preset_name_taken"),
        (" pORCH ", "preset_name_taken"),
        ("own_settings", "preset_name_reserved"),
        ("Own settings", "preset_name_reserved"),
        ("OWN SETTINGS", "preset_name_reserved"),
        ("Porch 2", None),
        ("Own settings 2", None),
        # A light's name is no preset's, nor is the title Home Assistant shows.
        ("Hall", None),
        ("Renamed Title", None),
    ],
)
async def test_a_presets_name_is_its_own(
    hass: HomeAssistant, kind: str, editing: bool, name: str, error: str | None
) -> None:
    porch = _preset("Porch", **TIMER)
    await _start(hass, porch, _light())
    hass.config_entries.async_update_entry(porch, title="Renamed Title")
    form = await _open_preset(hass, kind, editing=editing)

    if error is None:
        assert (await _finish(form, kind, name)).saved
        return
    # Told at the first form, before a turn-on selection step.
    hass.states.async_set(WLED, "Warm", {"options": ["Warm", "Chase"]})
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        changes = {CONF_SCHEDULE_SENSOR: SCHEDULE}
    else:
        changes = {CONF_TURN_ON_SELECTION_ENTITIES: [WLED]}
    await form.submit(**{CONF_NAME: name, **changes})
    assert form.step == FIRST_STEP[kind]
    assert form.errors == {CONF_NAME: error}


@both_kinds
async def test_a_preset_keeps_its_own_name_or_changes_its_capitals(
    hass: HomeAssistant, kind: str
) -> None:
    preset = _preset("Tree", kind, **_settings(kind))
    await _add(hass, preset)
    for name in ("Tree", "TREE"):
        assert (await _finish(await _configure(hass, preset), kind, name)).saved
        assert entry_settings(preset)[CONF_NAME] == name


@both_kinds
@both_flows
async def test_a_name_taken_while_the_form_was_open(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    """The last save checks again, and the forms keep what was entered."""
    hass.states.async_set(WLED, "Warm", {"options": ["Warm", "Chase"]})
    form = await _open_preset(hass, kind, editing=editing, name="Old")
    await _finish(
        form,
        kind,
        **{CONF_TURN_OFF_TIMEOUT: 77, CONF_TURN_ON_SELECTION_ENTITIES: [WLED]},
    )
    await _add(hass, _preset("tree", **TIMER))

    await form.submit(**{CONF_TURN_ON_SELECTION_OPTION: "Chase"})

    assert form.step == FIRST_STEP[kind]
    assert form.errors == {CONF_NAME: "preset_name_taken"}
    assert form.values[CONF_NAME] == "Tree"
    await _to_settings(form, kind, **{CONF_NAME: "Tree 2"})
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 77
    await form.submit(**{} if CONF_NAME not in form.fields else {CONF_NAME: "Tree 2"})
    assert form.values[CONF_TURN_ON_SELECTION_OPTION] == "Chase"
    await form.submit()
    assert form.saved


async def test_an_error_keeps_the_light_that_the_settings_started_from(
    hass: HomeAssistant,
) -> None:
    """The forms after the corrected one still start from that light."""
    inside = {CONF_TURN_OFF_TIMEOUT: 222}
    await _start(
        hass,
        _preset("Porch", **TIMER),
        _light(
            kind=ENTITY_TYPE_SCHEDULED_LIGHT,
            **_by_schedule(SCHEDULE, end=SCHEDULE_END_ACTION_SWITCH, inside=inside),
        ),
    )
    form = await _new(hass, ENTITY_TYPE_SCHEDULED_LIGHT, start_from=LIGHT)

    await form.submit(**{CONF_NAME: "Porch"})
    assert form.errors == {CONF_NAME: "preset_name_taken"}
    assert form.values[CONF_SCHEDULE_END_ACTION] == SCHEDULE_END_ACTION_SWITCH
    await form.submit(**{CONF_NAME: "Tree"})
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 900
    await form.submit(**{CONF_TURN_OFF_TIMEOUT: 901})
    assert form.values[CONF_TURN_OFF_TIMEOUT] == 222


# ----------------------------------------------------------------------
# What changes while a preset's forms are open
# ----------------------------------------------------------------------


async def _raise_occupancy_timeout(
    hass: HomeAssistant, entry: MockConfigEntry, seconds: int
) -> Form:
    return await (await _configure(hass, entry)).submit(
        **{CONF_OCCUPANCY_TIMEOUT: seconds}
    )


@both_flows
@pytest.mark.parametrize("settings_set", [None, *SETS])
async def test_a_sensor_changed_while_the_forms_were_open(
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    editing: bool,
    settings_set: str | None,
) -> None:
    """The last save checks every settings set again, and shows the one that fails."""
    hass.states.async_set(WLED, "Warm", {"options": ["Warm", "Chase"]})
    kind = ENTITY_TYPE_LIGHT if settings_set is None else ENTITY_TYPE_SCHEDULED_LIGHT
    sensor = {CONF_OCCUPANCY_SENSOR: OCCUPANCY, CONF_TURN_OFF_TIMEOUT: 60}
    selection = {CONF_TURN_ON_SELECTION_ENTITIES: [WLED]}
    clear = {CONF_OCCUPANCY_SENSOR: None}
    form = await _open_preset(hass, kind, editing=editing)
    if settings_set is None:
        step = "preset_light"
        await form.submit(**{CONF_NAME: "Tree", **sensor, **selection})
    else:
        in_outside = settings_set == CONF_OUTSIDE_SCHEDULE_SETTINGS
        step = "preset_outside" if in_outside else "preset_inside"
        await form.submit(**{CONF_NAME: "Tree", CONF_SCHEDULE_SENSOR: SCHEDULE})
        await form.submit(**(sensor if in_outside else clear))
        await form.submit(**(clear if in_outside else sensor), **selection)
    assert form.step.endswith("light_selection")

    assert (await _raise_occupancy_timeout(hass, occupancy_entry, 61)).saved
    await form.submit(**{CONF_TURN_ON_SELECTION_OPTION: "Chase"})
    assert form.step == step
    assert form.errors == {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}

    if settings_set != CONF_OUTSIDE_SCHEDULE_SETTINGS:
        await form.submit(**{CONF_TURN_OFF_TIMEOUT: 61})
        await hass.config_entries.async_remove(occupancy_entry.entry_id)
        await settle(hass)
        await form.submit()
        assert form.step == step
        assert form.errors == {"base": "reference_removed"}
        await form.submit(**clear)
        await form.submit()
        assert form.saved


async def test_a_schedule_deleted_while_the_forms_were_open(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    form = await _new(hass, ENTITY_TYPE_SCHEDULED_LIGHT)
    await _to_settings(form, ENTITY_TYPE_SCHEDULED_LIGHT, **{CONF_NAME: "Tree"})
    await hass.config_entries.async_remove(schedule_entry.entry_id)
    await settle(hass)

    await form.submit()

    assert form.step == "preset_scheduled_light"
    assert form.errors == {"base": "reference_removed"}


# ----------------------------------------------------------------------
# The occupancy timeout of a sensor that a preset has
# ----------------------------------------------------------------------


@pytest.mark.parametrize("settings_set", [None, *SETS])
@pytest.mark.parametrize("key", [CONF_OCCUPANCY_SENSOR, CONF_MAINTAIN_OCCUPANCY_SENSOR])
@pytest.mark.parametrize("disabled", [False, True])
async def test_raising_an_occupancy_timeout_looks_at_presets(
    hass: HomeAssistant,
    occupancy_entry: MockConfigEntry,
    settings_set: str | None,
    key: str,
    disabled: bool,
) -> None:
    """Also at one that no light offers, and at each of its settings sets."""
    settings = {key: OCCUPANCY, CONF_TURN_OFF_TIMEOUT: 90}
    preset = (
        _preset(**settings)
        if settings_set is None
        else _preset(
            kind=ENTITY_TYPE_SCHEDULED_LIGHT,
            **{**_by_schedule(SCHEDULE), settings_set: settings},
        )
    )
    await _add(hass, preset)
    if disabled:
        await hass.config_entries.async_set_disabled_by(
            preset.entry_id, ConfigEntryDisabler.USER
        )

    form = await _raise_occupancy_timeout(hass, occupancy_entry, 91)
    assert form.errors == {CONF_OCCUPANCY_TIMEOUT: "occupancy_timeout_too_long"}
    assert (await form.submit(**{CONF_OCCUPANCY_TIMEOUT: 90})).saved


async def test_a_combined_sensor_looks_at_presets(hass: HomeAssistant) -> None:
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Both",
            CONF_TRIGGER_SENSORS: [],
            CONF_MAINTAIN_SENSORS: [],
        },
    )
    preset = _preset(
        **{CONF_OCCUPANCY_SENSOR: "binary_sensor.both", CONF_TURN_OFF_TIMEOUT: 29}
    )
    await _add(hass, combined, preset)

    form = await _configure(hass, combined)
    await form.submit(**{CONF_TRIGGER_SENSORS: [OCCUPANCY]})

    assert form.errors == {"base": "combined_occupancy_timeout_too_long"}


# ----------------------------------------------------------------------
# The light's field
# ----------------------------------------------------------------------


async def _open_light(
    hass: HomeAssistant, kind: str, *presets: MockConfigEntry, editing: bool
) -> tuple[Form, dict[str, Any]]:
    """Open the first form of a new light or a stored one, and what it needs."""
    await _start(hass, *presets)
    if editing:
        light = _light(kind=kind, **_settings(kind))
        await _add(hass, light)
        return await _configure(hass, light), {}
    needs = {CONF_NAME: "Hall", CONF_LIGHTS: [REAL]}
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        needs[CONF_SCHEDULE_SENSOR] = SCHEDULE
    return await _new(hass, kind, preset=False), needs


@both_kinds
@both_flows
async def test_a_light_offers_the_presets_its_form_lists(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    tree, porch = _preset("tree", **TIMER), _preset("Porch", **TIMER)
    form, needs = await _open_light(hass, kind, tree, porch, editing=editing)
    field = form.fields[CONF_SETTINGS_PRESETS].config
    assert field["multiple"]
    assert field["options"] == [
        {"value": porch.entry_id, "label": "Porch"},
        {"value": tree.entry_id, "label": "tree"},
    ]
    assert CONF_SETTINGS_PRESETS not in form.values

    await _save_light(form, **needs, **{CONF_SETTINGS_PRESETS: [tree.entry_id]})

    assert form.saved, form.errors
    light = _entry(hass, "Hall")
    settings = entry_settings(light)
    assert settings[CONF_SETTINGS_PRESETS] == [tree.entry_id]
    assert CONF_SETTINGS_PRESET not in settings
    for settings_set in SETS:
        assert CONF_SETTINGS_PRESETS not in settings.get(settings_set, {})
    assert hass.states.get(PICKER).attributes["options"] == [
        OPTION_OWN_SETTINGS,
        "tree",
    ]
    form = await _configure(hass, light)
    assert form.values[CONF_SETTINGS_PRESETS] == [tree.entry_id]


@both_kinds
@both_flows
@pytest.mark.parametrize("blank", [None, []])
async def test_a_light_whose_field_is_blank_is_stored_as_before(
    hass: HomeAssistant, kind: str, editing: bool, blank: list | None
) -> None:
    form, needs = await _open_light(
        hass, kind, _preset("Tree", **TIMER), editing=editing
    )
    await _save_light(form, **needs, **{CONF_SETTINGS_PRESETS: blank})

    assert form.saved
    entry = _entry(hass, "Hall")
    for stored in (entry.data, entry.options):
        assert not [key for key in stored if "preset" in key]
    assert hass.states.get(PICKER) is None


@both_kinds
async def test_an_emptied_list_takes_the_presets_off_the_light(
    hass: HomeAssistant, kind: str
) -> None:
    """Also the chosen one, so the light goes back to its own settings."""
    tree = _preset("Tree", **{CONF_TURN_OFF_TIMEOUT: 999})
    light = _light(tree, chosen=tree, kind=kind, **_settings(kind))
    await _start(hass, tree, light, lit=True)
    assert _finishes_in(hass) == 999

    form = await _save_light(
        await _configure(hass, light), **{CONF_SETTINGS_PRESETS: []}
    )

    assert form.saved
    assert not {CONF_SETTINGS_PRESET, CONF_SETTINGS_PRESETS} & set(light.options)
    assert hass.states.get(PICKER) is None
    assert _finishes_in(hass) == _last_set(kind, _settings(kind))[CONF_TURN_OFF_TIMEOUT]


@both_kinds
@pytest.mark.parametrize("keep", ["Tree", "Porch"])
async def test_the_chosen_preset_goes_when_the_new_list_no_longer_has_it(
    hass: HomeAssistant, kind: str, keep: str
) -> None:
    presets = {name: _preset(name, **TIMER) for name in ("Tree", "Porch")}
    light = _light(
        *presets.values(), chosen=presets["Tree"], kind=kind, **_settings(kind)
    )
    await _start(hass, *presets.values(), light)

    await _save_light(
        await _configure(hass, light),
        **{CONF_SETTINGS_PRESETS: [presets[keep].entry_id]},
    )

    state = hass.states.get(PICKER)
    assert state.attributes["options"] == [OPTION_OWN_SETTINGS, keep]
    assert state.state == ("Tree" if keep == "Tree" else OPTION_OWN_SETTINGS)


@both_kinds
async def test_a_preset_picked_while_the_form_was_open_stays_chosen(
    hass: HomeAssistant, kind: str
) -> None:
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    light = _light(tree, porch, chosen=tree, kind=kind, **_settings(kind))
    await _start(hass, tree, porch, light)
    form = await _configure(hass, light)

    await _pick(hass, "Porch")
    await _save_light(form)

    assert hass.states.get(PICKER).state == "Porch"


@both_kinds
@both_flows
async def test_a_preset_deleted_while_the_form_was_open_does_not_come_back(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    """Neither when the form is shown again nor when it is saved."""
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    form, needs = await _open_light(hass, kind, tree, porch, editing=editing)
    both = {CONF_SETTINGS_PRESETS: [tree.entry_id, porch.entry_id]}
    await hass.config_entries.async_remove(tree.entry_id)
    await settle(hass)

    await form.submit(**needs, **both, **{CONF_LIGHTS: []} if editing else {})
    if editing:
        assert form.errors == {CONF_LIGHTS: "lights_required"}
        assert form.values[CONF_SETTINGS_PRESETS] == [porch.entry_id]
        await form.submit(**{CONF_LIGHTS: [REAL]})
    while form.result["type"] is FlowResultType.FORM:
        await form.submit()

    assert form.saved
    assert entry_settings(_entry(hass, "Hall"))[CONF_SETTINGS_PRESETS] == [
        porch.entry_id
    ]


@pytest.mark.parametrize("kind", KINDS)
async def test_a_new_lights_form_shown_again_drops_a_deleted_preset(
    hass: HomeAssistant, kind: str
) -> None:
    tree = _preset("Tree", **TIMER)
    form, needs = await _open_light(hass, kind, tree, editing=False)
    await hass.config_entries.async_remove(tree.entry_id)
    await settle(hass)

    await form.submit(
        **{**needs, CONF_NAME: " ", CONF_SETTINGS_PRESETS: [tree.entry_id]}
    )

    assert form.errors == {CONF_NAME: "name_required"}
    assert CONF_SETTINGS_PRESETS not in form.values


async def test_a_preset_deleted_while_the_entity_id_question_was_open(
    hass: HomeAssistant,
) -> None:
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    hass.states.async_set(LIGHT, "off")
    form, needs = await _open_light(hass, ENTITY_TYPE_LIGHT, tree, porch, editing=False)
    await form.submit(
        **needs, **{CONF_SETTINGS_PRESETS: [tree.entry_id, porch.entry_id]}
    )
    assert form.result["step_id"] == "confirm_entity_id"
    await hass.config_entries.async_remove(tree.entry_id)
    await settle(hass)

    result = await hass.config_entries.flow.async_configure(
        form.result["flow_id"], {"next_step_id": "entity_id_proceed"}
    )

    assert result["data"][CONF_SETTINGS_PRESETS] == [porch.entry_id]


# ----------------------------------------------------------------------
# The chosen preset on the light's form
# ----------------------------------------------------------------------


@both_kinds
async def test_the_lights_form_names_the_chosen_preset(
    hass: HomeAssistant, kind: str
) -> None:
    """It shows the light's own settings, and saving it stores nothing of the notice."""
    tree = _preset("Tree", **{CONF_TURN_OFF_TIMEOUT: 999})
    light = _light(tree, kind=kind, **_settings(kind))
    await _start(hass, tree, light)

    form = await _configure(hass, light)
    assert "preset_in_use" not in form.fields

    await _pick(hass, "Tree")
    form = await _configure(hass, light)
    assert next(iter(form.fields)) == "preset_in_use"
    assert form.placeholders["chosen_preset"] == "Tree"
    texts = TEXTS["options"]["step"][form.step]["sections"]["preset_in_use"]
    assert "{chosen_preset}" in texts["name"]
    assert "light's own settings" in texts["description"]
    if kind == ENTITY_TYPE_LIGHT:
        assert form.values[CONF_TURN_OFF_TIMEOUT] == 300

    # An error leaves the notice there.
    await form.submit(**{CONF_LIGHTS: []})
    assert form.errors == {CONF_LIGHTS: "lights_required"}
    assert "preset_in_use" in form.fields
    await _save_light(form, **{CONF_LIGHTS: [REAL]})
    assert form.saved
    assert "preset_in_use" not in json.dumps(dict(light.options))
    assert hass.states.get(PICKER).state == "Tree"


# ----------------------------------------------------------------------
# Keep-on entities, across entries
# ----------------------------------------------------------------------

AUTO_OFF = "switch.hall_auto_off"


@both_kinds
@pytest.mark.parametrize(
    ("keep_on", "rejected"),
    [(LIGHT, True), (AUTO_OFF, True), (REAL, True), ("light.other", False)],
)
async def test_a_saved_preset_is_checked_against_every_light_that_offers_it(
    hass: HomeAssistant, kind: str, keep_on: str, rejected: bool
) -> None:
    """Whether it is the chosen one or not. The message names the light."""
    preset = _preset("Tree", kind, **_settings(kind))
    await _start(
        hass, preset, _light(preset), _light(name="Porch", lights=["light.real_2"])
    )

    form = await _finish(
        await _configure(hass, preset), kind, **{CONF_KEEP_ON_ENTITIES: [keep_on]}
    )

    if not rejected:
        assert form.saved
        return
    assert form.errors == {"base": "keep_on_entity_light"}
    assert form.placeholders["light"] == "Hall"
    # A light that does not offer the preset may be named.
    assert (await form.submit(**{CONF_KEEP_ON_ENTITIES: ["light.porch"]})).saved


@both_kinds
@both_flows
async def test_a_keep_on_entity_that_is_never_on(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    """The picker hides these, so only an entity ID changed meanwhile gets one in."""
    form = await _open_preset(hass, kind, editing=editing)
    sensor = RealSelect("mode")
    await add_real(hass, sensor)
    settings = {CONF_KEEP_ON_ENTITIES: ["select.mode"]}
    await _to_settings(form, kind, **{CONF_NAME: "Tree"})
    if kind == ENTITY_TYPE_LIGHT:
        settings[CONF_NAME] = "Tree"

    await form.submit(**settings)

    assert form.errors == {"base": "keep_on_entity_never_on"}


@both_kinds
@both_flows
@pytest.mark.parametrize("preset_kind", KINDS)
async def test_a_light_cannot_offer_a_preset_that_it_keeps_on(
    hass: HomeAssistant, kind: str, editing: bool, preset_kind: str
) -> None:
    """The message names the preset, and another preset can still be offered."""
    tree = _preset(
        "Tree", preset_kind, **_settings(preset_kind, **{CONF_KEEP_ON_ENTITIES: [REAL]})
    )
    porch = _preset("Porch", **{CONF_KEEP_ON_ENTITIES: ["light.real_2"], **TIMER})
    form, needs = await _open_light(hass, kind, tree, porch, editing=editing)
    first = form.step

    await form.submit(
        **needs, **{CONF_SETTINGS_PRESETS: [porch.entry_id, tree.entry_id]}
    )

    assert form.step == first
    assert form.errors == {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}
    assert form.placeholders["preset"] == "Tree"
    await _save_light(form, **{CONF_SETTINGS_PRESETS: [porch.entry_id]})
    assert form.saved


async def test_a_new_light_cannot_offer_a_preset_that_names_it(
    hass: HomeAssistant,
) -> None:
    """By the entity ID that it is about to get."""
    tree = _preset("Tree", **{CONF_KEEP_ON_ENTITIES: [LIGHT], **TIMER})
    form, needs = await _open_light(hass, ENTITY_TYPE_LIGHT, tree, editing=False)
    await form.submit(**needs, **{CONF_SETTINGS_PRESETS: [tree.entry_id]})
    assert form.errors == {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}


@both_kinds
async def test_a_light_that_gets_other_lights_is_checked_again(
    hass: HomeAssistant, kind: str
) -> None:
    tree = _preset("Tree", **{CONF_KEEP_ON_ENTITIES: ["light.real_2"], **TIMER})
    light = _light(tree, kind=kind, **_settings(kind))
    await _start(hass, tree, light)

    form = await _configure(hass, light)
    await form.submit(**{CONF_LIGHTS: [REAL, "light.real_2"]})
    assert form.errors == {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}
    assert form.placeholders["preset"] == "Tree"
    await _save_light(form, **{CONF_LIGHTS: [REAL, "light.real_3"]})
    assert form.saved


@both_kinds
@both_flows
async def test_a_preset_edited_while_a_lights_form_was_open(
    hass: HomeAssistant, kind: str, editing: bool
) -> None:
    """The light's last save checks the presets again, and shows its first form."""
    hass.states.async_set(WLED, "Warm", {"options": ["Warm", "Chase"]})
    tree = _preset("Tree", **TIMER)
    form, needs = await _open_light(hass, kind, tree, editing=editing)
    first = form.step
    selection = {CONF_TURN_ON_SELECTION_ENTITIES: [WLED]}
    changes = {**needs, CONF_SETTINGS_PRESETS: [tree.entry_id]}
    if kind == ENTITY_TYPE_LIGHT:
        await form.submit(**changes, **selection)
    else:
        await form.submit(**changes)
        await form.submit()
        await form.submit(**selection)
    assert form.step.endswith("light_selection")
    edit = await _configure(hass, tree)
    assert (await edit.submit(**{CONF_KEEP_ON_ENTITIES: [REAL]})).saved

    await form.submit(**{CONF_TURN_ON_SELECTION_OPTION: "Chase"})

    assert form.step == first
    assert form.errors == {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}
    assert form.placeholders["preset"] == "Tree"


@both_flows
async def test_a_preset_edited_while_the_wrapped_lights_were_shown(
    hass: HomeAssistant, editing: bool
) -> None:
    tree = _preset("Tree", **TIMER)
    inner = _light(name="Inner", lights=["light.real_2"])
    form, needs = await _open_light(
        hass, ENTITY_TYPE_LIGHT, tree, inner, editing=editing
    )
    needs[CONF_LIGHTS] = ["light.inner"]
    await form.submit(**needs, **{CONF_SETTINGS_PRESETS: [tree.entry_id]})
    assert form.step == "confirm_wrapped_lights"
    edit = await _configure(hass, tree)
    assert (await edit.submit(**{CONF_KEEP_ON_ENTITIES: ["light.real_2"]})).saved

    await form.submit()

    assert form.step == "light"
    assert form.errors == {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}


@both_kinds
async def test_a_preset_edited_while_the_entity_id_question_was_open(
    hass: HomeAssistant, kind: str
) -> None:
    tree = _preset("Tree", **TIMER)
    hass.states.async_set(LIGHT, "off")
    form, needs = await _open_light(hass, kind, tree, editing=False)
    first = form.step
    await form.submit(**needs, **{CONF_SETTINGS_PRESETS: [tree.entry_id]})
    while form.result["type"] is FlowResultType.FORM:
        await form.submit()
    assert form.result["step_id"] == "confirm_entity_id"
    edit = await _configure(hass, tree)
    assert (await edit.submit(**{CONF_KEEP_ON_ENTITIES: [REAL]})).saved

    result = await hass.config_entries.flow.async_configure(
        form.result["flow_id"], {"next_step_id": "entity_id_proceed"}
    )

    form = Form(hass, "config", result)
    assert form.step == first
    assert form.errors == {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}


@pytest.mark.parametrize("settings_set", [None, *SETS])
async def test_a_light_that_starts_offering_a_preset_while_its_forms_are_open(
    hass: HomeAssistant, settings_set: str | None
) -> None:
    """The preset's last save looks at the lights again, for each settings set."""
    hass.states.async_set(WLED, "Warm", {"options": ["Warm", "Chase"]})
    kind = ENTITY_TYPE_LIGHT if settings_set is None else ENTITY_TYPE_SCHEDULED_LIGHT
    preset, light = _preset("Tree", kind, **_settings(kind)), _light()
    await _start(hass, preset, light)
    form = await _configure(hass, preset)
    keep = {CONF_KEEP_ON_ENTITIES: [REAL]}
    selection = {CONF_TURN_ON_SELECTION_ENTITIES: [WLED]}
    if settings_set is None:
        await form.submit(**keep, **selection)
    else:
        outside = settings_set == CONF_OUTSIDE_SCHEDULE_SETTINGS
        await form.submit()
        await form.submit(**(keep if outside else {}))
        await form.submit(**({} if outside else keep), **selection)
    offered = {CONF_SETTINGS_PRESETS: [preset.entry_id]}
    assert (await _save_light(await _configure(hass, light), **offered)).saved

    await form.submit(**{CONF_TURN_ON_SELECTION_OPTION: "Chase"})

    assert (
        form.step
        == {
            None: "preset_light",
            CONF_OUTSIDE_SCHEDULE_SETTINGS: "preset_outside",
            CONF_INSIDE_SCHEDULE_SETTINGS: "preset_inside",
        }[settings_set]
    )
    assert form.errors == {"base": "keep_on_entity_light"}
    assert form.placeholders["light"] == "Hall"


# ----------------------------------------------------------------------
# The whole way through
# ----------------------------------------------------------------------


@both_kinds
async def test_from_a_new_preset_to_a_light_without_one(
    hass: HomeAssistant, kind: str
) -> None:
    """Make it, offer it, pick it, edit it, rename it, and take it off again."""
    await _start(hass, _light())

    form = await _finish(
        await _new(hass, kind, start_from=None),
        kind,
        "Decorative",
        **{CONF_TURN_OFF_TIMEOUT: 500},
    )
    preset = form.result["result"]
    light = _entry(hass, "Hall")
    assert hass.states.get(PICKER) is None

    offered = {CONF_SETTINGS_PRESETS: [preset.entry_id]}
    assert (await _save_light(await _configure(hass, light), **offered)).saved
    state = hass.states.get(PICKER)
    assert state.state == OPTION_OWN_SETTINGS
    assert state.attributes["options"] == [OPTION_OWN_SETTINGS, "Decorative"]

    await _turn(hass, "turn_on")
    assert _finishes_in(hass) == 60
    await _pick(hass, "Decorative")
    assert _finishes_in(hass) == 500

    form = await _finish(
        await _configure(hass, preset),
        kind,
        "Decorative",
        **{CONF_TURN_OFF_TIMEOUT: 400},
    )
    assert form.saved
    assert _finishes_in(hass) == 400

    assert (await _finish(await _configure(hass, preset), kind, "Holidays")).saved
    state = hass.states.get(PICKER)
    assert state.state == "Holidays"
    assert state.attributes["options"] == [OPTION_OWN_SETTINGS, "Holidays"]

    cleared = {CONF_SETTINGS_PRESETS: []}
    assert (await _save_light(await _configure(hass, light), **cleared)).saved
    assert hass.states.get(PICKER) is None
    assert hass.states.get(LIGHT).state == "on"
    assert _finishes_in(hass) == 60


# ----------------------------------------------------------------------
# The pickers in the turn-on selection
# ----------------------------------------------------------------------

PORCH_PICKER = "select.porch_settings_preset"


async def _two_pickers(hass: HomeAssistant, kind: str) -> MockConfigEntry:
    """Set up two lights with a picker each, and a select that is not MoLight's."""
    wled = RealSelect("wled", "Warm")
    wled._attr_options = ["Warm", "Decorative"]
    await add_real(hass, RealLight("real_2"), RealLight("real_3"))
    await add_real(hass, wled)
    preset = _preset()
    hall = _light(preset, kind=kind, **_settings(kind))
    await _start(
        hass, preset, hall, _light(preset, name="Porch", lights=["light.real_2"])
    )
    assert hass.states.get(PICKER)
    assert hass.states.get(PORCH_PICKER)
    return hall


async def _select_wled(form: Form, **first: Any) -> None:
    """Choose a real select, after the pickers were refused, and a picker as source."""
    field = form.fields[CONF_TURN_ON_SELECTION_ENTITIES]
    assert field.config["exclude_entities"] == [PICKER, PORCH_PICKER]
    for picker in (PICKER, PORCH_PICKER):
        with pytest.raises(InvalidData):
            await form.submit(**first, **{CONF_TURN_ON_SELECTION_ENTITIES: [picker]})
    await form.submit(**first, **{CONF_TURN_ON_SELECTION_ENTITIES: [WLED]})
    assert form.step.endswith("light_selection"), form.errors
    source = form.fields[CONF_TURN_ON_SELECTION_SOURCE_ENTITY]
    assert source.config["exclude_entities"] == [WLED]
    await form.submit(
        **{
            CONF_TURN_ON_SELECTION_OPTION: "Warm",
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: PICKER,
        }
    )
    assert not form.errors


@both_kinds
@both_flows
@pytest.mark.parametrize("preset", [False, True], ids=["light", "preset"])
async def test_the_turn_on_selection_entities_leave_out_the_pickers(
    hass: HomeAssistant, kind: str, editing: bool, preset: bool
) -> None:
    """One set during the turn-on reloads the light; as a source it is only read."""
    hall = await _two_pickers(hass, kind)
    if preset:
        form = await _open_preset(hass, kind, editing=editing)
        name, needs = "Tree", {CONF_NAME: "Tree"}
    elif editing:
        form, name, needs = await _configure(hass, hall), "Hall", {}
    else:
        form = await _new(hass, kind, preset=False)
        name = "Den"
        needs = {CONF_NAME: name, CONF_LIGHTS: ["light.real_3"]}
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        await form.submit(**needs, **{CONF_SCHEDULE_SENSOR: SCHEDULE})
        await _select_wled(form)
        needs = {}
    await _select_wled(form, **needs)

    assert form.saved
    settings = entry_settings(_entry(hass, name))
    sets = [settings] if kind == ENTITY_TYPE_LIGHT else [settings[s] for s in SETS]
    for stored in sets:
        assert stored[CONF_TURN_ON_SELECTION_ENTITIES] == [WLED]
        assert stored[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == PICKER


@both_kinds
@pytest.mark.parametrize("preset", [False, True], ids=["light", "preset"])
@pytest.mark.parametrize("gone", ["light", "picker"])
async def test_a_form_opened_after_a_picker_was_deleted_can_be_saved(
    hass: HomeAssistant, kind: str, preset: bool, gone: str
) -> None:
    """Its option source entity was the picker."""
    hall = await _two_pickers(hass, kind)
    selection = {
        CONF_TURN_ON_SELECTION_ENTITIES: [WLED],
        CONF_TURN_ON_SELECTION_OPTION: "Warm",
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: PICKER,
    }
    settings = _settings(kind)
    if kind == ENTITY_TYPE_LIGHT:
        settings |= selection
    else:
        settings |= {s: {**settings[s], **selection} for s in SETS}
    reader = (
        _preset("Tree", kind, **settings)
        if preset
        else _light(kind=kind, name="Den", lights=["light.real_3"], **settings)
    )
    await _add(hass, reader)
    if gone == "light":
        await hass.config_entries.async_remove(hall.entry_id)
    else:
        hass.config_entries.async_update_entry(
            hall, options={**hall.data, CONF_SETTINGS_PRESETS: []}
        )
    await settle(hass)
    assert hass.states.get(PICKER) is None

    form = await _save_light(await _configure(hass, reader))

    assert form.saved, form.result


async def test_discovered_lights_leave_out_the_pickers(hass: HomeAssistant) -> None:
    await _two_pickers(hass, ENTITY_TYPE_LIGHT)
    form = Form(hass, "config", await _reach_discovery_select(hass, "discover_light"))
    await form.submit(**{CONF_SELECTED_ENTITIES: ["light.real_3"]})
    assert form.step == "discover_light_defaults"
    await _select_wled(form)

    assert form.result["type"] is FlowResultType.ABORT
    (found,) = [
        settings
        for entry in hass.config_entries.async_entries(DOMAIN)
        if (settings := entry_settings(entry)).get(CONF_LIGHTS) == ["light.real_3"]
    ]
    assert found[CONF_TURN_ON_SELECTION_ENTITIES] == [WLED]
    assert found[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] == PICKER


# ----------------------------------------------------------------------
# The texts
# ----------------------------------------------------------------------


def test_the_texts_of_the_preset_forms() -> None:
    """A blank look is the light's own, and a new name is a new option."""
    for flow in ("config", "options"):
        steps = TEXTS[flow]["step"]
        for step in ("preset_light", "preset_scheduled_light"):
            assert "blank to use the light's own" in steps[step]["description"]
            assert "automation" in steps[step]["data_description"]["name"]
        for step in ("preset_light", "preset_outside", "preset_inside"):
            behavior = steps[step]["sections"]["behavior"]
            assert "blank to use the light's own" in behavior["description"]
            texts = json.dumps(steps[step])
            assert "lights' default" not in texts
            assert "this virtual light" not in texts.lower()
        for step in ("preset_light", "preset_outside", "preset_inside"):
            light_step = {
                "preset_light": "light",
                "preset_outside": "scheduled_light_outside",
                "preset_inside": "scheduled_light_inside",
            }[step]
            for name, part in steps[step]["sections"].items():
                assert part["data"] == steps[light_step]["sections"][name]["data"]


def test_both_text_files_are_the_same() -> None:
    folder = Path(molight.__file__).parent
    assert json.loads((folder / "translations/en.json").read_text("utf-8")) == TEXTS
