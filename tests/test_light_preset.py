"""Virtual Light Presets: a light that switches between complete settings.

A preset entry has settings and no entities. A light that offers presets gets a
"<name> Settings Preset" picker, and runs on the settings of the one chosen there,
with its own name, lights and, where the preset leaves it blank, look.

These tests add the entries directly. tests/test_light_preset_forms.py has the forms.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components import molight
from custom_components.molight import light as light_platform
from custom_components.molight.const import (
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_AUTO_ON_COLOR_TEMP,
    CONF_AUTO_ON_RGB_COLOR,
    CONF_DOOR_MODE,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_BRIGHTNESS,
    CONF_EFFECT_DURATION,
    CONF_ENTITY_ID,
    CONF_ENTITY_TYPE,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MATCH_SCHEDULE_AFTER_RESTART,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_PRESET_TYPE,
    CONF_SCHEDULE_END_ACTION,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_SENSOR,
    CONF_SETTINGS_PRESET,
    CONF_SETTINGS_PRESETS,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_OFF_TRIGGERS,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    CONF_TURN_ON_TRIGGERS,
    CONF_WARN_BRIGHTNESS,
    CONF_WARN_DURATION,
    CONFIG_ENTRY_MINOR_VERSION,
    CONFIG_ENTRY_VERSION,
    DEVICE_MODELS,
    DOMAIN,
    DOOR_MODE_OPEN_CLOSE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_LIGHT_PRESET,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE,
    MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE,
    OPTION_OWN_SETTINGS,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
)
from custom_components.molight.helpers import entry_settings
from tests.conftest import (
    molight_issues,
    record_service_calls,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import record_events
from tests.real_entities import RealLight, RealSelect, add_real
from tests.test_config_flow import (
    EMPTY_INSIDE_LIGHT_SECTIONS,
    EMPTY_LIGHT_SECTIONS,
    _convert,
    _reach_assign_kind,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

LIGHT = "light.hall"
PICKER = "select.hall_settings_preset"
REAL = "light.real_1"
DECO = "binary_sensor.deco_schedule"
NIGHT = "binary_sensor.night_schedule"
MOTION = "binary_sensor.hall_motion"
WINDOW = {"current_window_start": "2026-01-14T18:00:00+00:00"}
VERSION = {"version": CONFIG_ENTRY_VERSION, "minor_version": CONFIG_ENTRY_MINOR_VERSION}

TIMER = {CONF_TURN_OFF_TIMEOUT: 300}


def _preset(
    name: str = "Decorative", kind: str = ENTITY_TYPE_LIGHT, **settings: Any
) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=name,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET,
            CONF_PRESET_TYPE: kind,
            CONF_NAME: name,
            **settings,
        },
        **VERSION,
    )


def _light(
    *presets: MockConfigEntry,
    kind: str = ENTITY_TYPE_LIGHT,
    name: str = "Hall",
    lights: list[str] | None = None,
    chosen: MockConfigEntry | None = None,
    **settings: Any,
) -> MockConfigEntry:
    data = {
        CONF_ENTITY_TYPE: kind,
        CONF_NAME: name,
        CONF_LIGHTS: lights or [REAL],
        **({CONF_TURN_OFF_TIMEOUT: 60} if kind == ENTITY_TYPE_LIGHT else {}),
        **settings,
    }
    if presets:
        data[CONF_SETTINGS_PRESETS] = [preset.entry_id for preset in presets]
    if chosen is not None:
        data[CONF_SETTINGS_PRESET] = chosen.entry_id
    return MockConfigEntry(domain=DOMAIN, title=name, data=data, **VERSION)


def _follow(
    schedule: str = DECO, *, match: str = MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND, **more
) -> dict[str, Any]:
    return {
        CONF_TURN_OFF_TIMEOUT: None,
        CONF_SCHEDULE_SENSOR: schedule,
        CONF_SCHEDULE_MODE: SCHEDULE_MODE_FOLLOW,
        CONF_MATCH_SCHEDULE_AFTER_RESTART: match,
        **more,
    }


def _by_schedule(
    schedule: str = NIGHT,
    *,
    outside: dict | None = None,
    inside: dict | None = None,
    end: str = SCHEDULE_END_ACTION_KEEP,
) -> dict[str, Any]:
    """Return the settings of a Virtual Scheduled Light."""
    return {
        CONF_SCHEDULE_SENSOR: schedule,
        CONF_SCHEDULE_END_ACTION: end,
        CONF_OUTSIDE_SCHEDULE_SETTINGS: outside or {CONF_TURN_OFF_TIMEOUT: 900},
        CONF_INSIDE_SCHEDULE_SETTINGS: inside or {CONF_TURN_OFF_TIMEOUT: 1800},
    }


def _schedule(hass: HomeAssistant, entity_id: str, *, on: bool) -> None:
    hass.states.async_set(entity_id, "on" if on else "off", WINDOW if on else {})


async def _start(
    hass: HomeAssistant, *entries: MockConfigEntry, lit: bool = False
) -> None:
    """Set entries up around one real light, with both schedules off unless set."""
    for schedule in (DECO, NIGHT):
        if hass.states.get(schedule) is None:
            _schedule(hass, schedule, on=False)
    await add_real(hass, RealLight("real_1", on=lit))
    await setup_entries(hass, *entries)
    await settle(hass)


async def _pick(hass: HomeAssistant, option: str, picker: str = PICKER) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": picker, "option": option},
        blocking=True,
    )
    await settle(hass)


async def _turn(hass: HomeAssistant, service: str, entity_id: str = LIGHT) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": entity_id}, blocking=True
    )
    await settle(hass)


async def _pass(hass: HomeAssistant, freezer: FrozenDateTimeFactory, s: float) -> None:
    freezer.tick(timedelta(seconds=s))
    async_fire_time_changed(hass, dt_util.utcnow())
    await settle(hass)


async def _edit(hass: HomeAssistant, entry: MockConfigEntry, **changes: Any) -> None:
    """Store an entry's settings with some changed, as a saved form does."""
    settings = dict(entry.options or entry.data)
    for key in (CONF_ENTITY_TYPE, CONF_PRESET_TYPE):
        settings.pop(key, None)
    hass.config_entries.async_update_entry(entry, options={**settings, **changes})
    await settle(hass)


def _state(hass: HomeAssistant, entity_id: str = LIGHT) -> tuple[str, str]:
    """Return the light's on/off and machine state."""
    state = hass.states.get(entity_id)
    return state.state, state.attributes["molight_state"]


def _finishes_in(hass: HomeAssistant, entity_id: str = LIGHT) -> int | None:
    """Return the seconds left on the light's timer, None for no timer."""
    finishes_at = hass.states.get(entity_id).attributes["finishes_at"]
    if finishes_at is None:
        return None
    left = dt_util.parse_datetime(finishes_at) - dt_util.utcnow()
    return round(left.total_seconds())


def _device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return device


def _entity_ids(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    return {
        reg_entry.entity_id
        for reg_entry in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
    }


# ----------------------------------------------------------------------
# The picker
# ----------------------------------------------------------------------


async def test_a_light_that_offers_presets_gets_a_picker(hass: HomeAssistant) -> None:
    """It lists the light's own settings first, then each preset by name."""
    tree, porch = _preset("Tree"), _preset("Porch")
    light = _light(porch, tree)
    await _start(hass, tree, porch, light)

    state = hass.states.get(PICKER)
    assert state.state == OPTION_OWN_SETTINGS
    assert state.attributes["options"] == [OPTION_OWN_SETTINGS, "Porch", "Tree"]
    assert state.name == "Hall Settings Preset"
    reg_entry = er.async_get(hass).async_get(PICKER)
    assert reg_entry.entity_category is EntityCategory.CONFIG
    assert reg_entry.device_id == er.async_get(hass).async_get(LIGHT).device_id


async def test_the_own_settings_option_has_a_translated_name(
    hass: HomeAssistant,
) -> None:
    preset = _preset()
    await _start(hass, preset, _light(preset))
    key = er.async_get(hass).async_get(PICKER).translation_key

    names = await async_get_translations(hass, "en", "entity", [DOMAIN])

    prefix = f"component.{DOMAIN}.entity.select.{key}.state"
    assert names[f"{prefix}.{OPTION_OWN_SETTINGS}"] == "Own settings"


@pytest.mark.parametrize("offered", [None, "deleted", "another light"])
async def test_a_light_without_presets_gets_no_picker(
    hass: HomeAssistant, offered: str | None
) -> None:
    """Nor does one whose list names no preset that exists."""
    other = _light(name="Porch", lights=["light.real_2"])
    light = {
        None: _light(),
        "deleted": _light(_preset()),
        "another light": _light(other, chosen=other),
    }[offered]
    await _start(hass, other, light)

    assert _entity_ids(hass, light) == {
        LIGHT,
        "switch.hall_auto_off",
        "event.hall_events",
    }
    await _turn(hass, "turn_on")
    assert _finishes_in(hass) == 60


async def test_the_light_names_the_preset_it_uses(hass: HomeAssistant) -> None:
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    light = _light(tree, porch)
    await _start(hass, tree, porch, light)
    assert hass.states.get(LIGHT).attributes["settings_preset"] is None

    await _pick(hass, "Tree")
    assert hass.states.get(LIGHT).attributes["settings_preset"] == "Tree"

    await _pick(hass, OPTION_OWN_SETTINGS)
    assert hass.states.get(LIGHT).attributes["settings_preset"] is None


async def test_a_preset_has_no_entities_and_no_device(hass: HomeAssistant) -> None:
    preset = _preset()
    await _start(hass, preset)

    assert preset.state is ConfigEntryState.LOADED
    assert _entity_ids(hass, preset) == set()
    assert dr.async_entries_for_config_entry(dr.async_get(hass), preset.entry_id) == []


async def test_picking_the_chosen_option_again_writes_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A write would reload the light, which restarts its timer."""
    preset = _preset(**TIMER)
    light = _light(preset)
    await _start(hass, preset, light)
    await _turn(hass, "turn_on")
    await _pass(hass, freezer, 20)

    await _pick(hass, OPTION_OWN_SETTINGS)
    assert _finishes_in(hass) == 40
    assert dict(light.options) == {}

    await _pick(hass, "Decorative")
    assert _finishes_in(hass) == 300
    await _pass(hass, freezer, 20)
    await _pick(hass, "Decorative")
    assert _finishes_in(hass) == 280


async def test_a_pick_keeps_the_settings_of_a_light_never_saved(
    hass: HomeAssistant,
) -> None:
    """Options replace the data completely, so a pick stores every setting."""
    preset = _preset(**TIMER)
    light = _light(preset, **{CONF_AUTO_ON_BRIGHTNESS: 40, CONF_ENTITY_ID: "hall"})
    own = dict(light.data)
    await _start(hass, preset, light)

    await _pick(hass, "Decorative")
    stored = dict(light.options)
    assert stored.pop(CONF_SETTINGS_PRESET) == preset.entry_id
    # Only the data has these two.
    assert stored == {
        key: value
        for key, value in own.items()
        if key not in (CONF_ENTITY_TYPE, CONF_ENTITY_ID)
    }
    assert dict(light.data) == own

    await _pick(hass, OPTION_OWN_SETTINGS)
    assert dict(light.options) == stored
    await _turn(hass, "turn_on")
    assert _finishes_in(hass) == 60


async def test_select_option_returns_once_the_light_has_reloaded(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An automation's next step finds the light on its new settings.

    With mock entities a reload ends at once, so the light is made slow to load.
    """
    preset = _preset(**TIMER)
    light = _light(preset)
    await _start(hass, preset, light)
    added = light_platform.VirtualLight.async_added_to_hass
    gate = asyncio.Event()

    async def _slow(self: Any) -> None:
        await gate.wait()
        await added(self)

    monkeypatch.setattr(light_platform.VirtualLight, "async_added_to_hass", _slow)
    pick = hass.async_create_task(
        hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": PICKER, "option": "Decorative"},
            blocking=True,
        )
    )
    for _ in range(50):
        await asyncio.sleep(0)
    assert light.options[CONF_SETTINGS_PRESET] == preset.entry_id
    assert not pick.done()

    gate.set()
    await pick
    assert light.state is ConfigEntryState.LOADED
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": LIGHT}, blocking=True
    )
    assert _finishes_in(hass) == 300


async def test_a_choice_stored_while_the_light_loads_takes_effect(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The light has read its settings by then, so it reloads once more."""
    preset = _preset(**TIMER)
    light = _light(preset)
    await _start(hass, preset, light)
    added = light_platform.VirtualLight.async_added_to_hass
    stored = []

    async def _while_loading(self: Any) -> None:
        if not stored:
            stored.append(True)
            hass.config_entries.async_update_entry(
                light,
                options={**light.data, CONF_SETTINGS_PRESET: preset.entry_id},
            )
        await added(self)

    monkeypatch.setattr(
        light_platform.VirtualLight, "async_added_to_hass", _while_loading
    )
    await hass.config_entries.async_reload(light.entry_id)
    await settle(hass)

    assert hass.states.get(PICKER).state == "Decorative"
    await _turn(hass, "turn_on")
    assert _finishes_in(hass) == 300


# ----------------------------------------------------------------------
# The picker's entity ID
# ----------------------------------------------------------------------


async def test_the_picker_follows_the_lights_entity_id_without_its_area(
    hass: HomeAssistant,
) -> None:
    """Its device has an area by the time that the light first offers a preset."""
    preset = _preset()
    light = _light()
    await _start(hass, preset, light)
    dr.async_get(hass).async_update_device(
        _device(hass, light).id,
        area_id=ar.async_get(hass).async_create("Front Yard").id,
    )
    er.async_get(hass).async_update_entity(LIGHT, new_entity_id="light.driveway")
    await settle(hass)

    await _edit(hass, light, **{CONF_SETTINGS_PRESETS: [preset.entry_id]})

    assert _entity_ids(hass, light) == {
        "light.driveway",
        "switch.hall_auto_off",
        "event.hall_events",
        "select.driveway_settings_preset",
    }


async def test_a_new_lights_picker_follows_it_past_a_taken_entity_id(
    hass: HomeAssistant,
) -> None:
    """The light is registered before its picker."""
    preset = _preset()
    hass.states.async_set("light.hall", "off")
    light = _light(preset)
    await _start(hass, preset, light)

    assert {"light.hall_2", "select.hall_2_settings_preset"} <= _entity_ids(hass, light)


@pytest.mark.parametrize(
    ("typed", "expected"),
    [({CONF_ENTITY_ID: "porch"}, "porch"), ({}, "hall")],
    ids=["typed", "derived"],
)
async def test_the_entity_id_of_a_light_first_loaded_at_startup(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    typed: dict[str, str],
    expected: str,
) -> None:
    """Both platforms then load together, so the light may not be registered yet."""
    add_light = light_platform.async_setup_entry

    async def _late(*args: Any) -> None:
        for _ in range(10):
            await asyncio.sleep(0)
        await add_light(*args)

    monkeypatch.setattr(light_platform, "async_setup_entry", _late)
    preset = _preset()
    light = _light(preset, **typed)
    await _start(hass, preset)
    light.add_to_hass(hass)
    await restart_entries(hass, light)

    assert {
        f"light.{expected}",
        f"select.{expected}_settings_preset",
    } <= _entity_ids(hass, light)


# ----------------------------------------------------------------------
# What the light does at a switch
# ----------------------------------------------------------------------


@pytest.mark.parametrize("lit", [False, True])
async def test_switching_to_an_open_follow_window(
    hass: HomeAssistant, lit: bool
) -> None:
    """The light comes on, or stays on, until the window ends."""
    _schedule(hass, DECO, on=True)
    preset = _preset(**_follow())
    await _start(hass, preset, _light(preset), lit=lit)

    await _pick(hass, "Decorative")
    assert _state(hass) == ("on", "scheduled")
    assert hass.states.get(REAL).state == "on"
    assert _finishes_in(hass) is None

    _schedule(hass, DECO, on=False)
    await settle(hass)
    assert _state(hass) == ("off", "idle")
    assert hass.states.get(REAL).state == "off"


@pytest.mark.parametrize(
    ("match", "seconds", "stays_on"),
    [
        (MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND, 300, True),
        (MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND, None, True),
        (MATCH_SCHEDULE_AFTER_RESTART_INSIDE, 300, True),
        (MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE, 300, False),
        (MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE, 300, False),
    ],
)
@pytest.mark.parametrize("lit", [False, True])
async def test_switching_to_a_closed_follow_window(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    lit: bool,
    match: str,
    seconds: int | None,
    stays_on: bool,
) -> None:
    """An off light stays off. A lit one only goes off if it matches outside."""
    preset = _preset(**_follow(match=match, **{CONF_TURN_OFF_TIMEOUT: seconds}))
    await _start(hass, preset, _light(preset), lit=lit)
    if lit:
        await _pass(hass, freezer, 20)

    await _pick(hass, "Decorative")

    expected = "on" if lit and stays_on else "off"
    assert hass.states.get(LIGHT).state == expected
    assert hass.states.get(REAL).state == expected
    assert _finishes_in(hass) == (seconds if expected == "on" else None)


@pytest.mark.parametrize("lit", [False, True])
async def test_switching_from_follow_to_a_timeout(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, lit: bool
) -> None:
    """The light stays as it is, with a fresh timer if it is on."""
    _schedule(hass, DECO, on=True)
    preset = _preset(**TIMER)
    await _start(hass, preset, _light(preset, **_follow()), lit=True)
    assert _state(hass) == ("on", "scheduled")
    if not lit:
        await _turn(hass, "turn_off")
    await _pass(hass, freezer, 20)

    await _pick(hass, "Decorative")

    assert _state(hass) == (("on", "active") if lit else ("off", "idle"))
    assert _finishes_in(hass) == (300 if lit else None)


async def test_switching_to_settings_whose_sensor_is_on(hass: HomeAssistant) -> None:
    """A sensor of the new settings lights the light, as after an edit."""
    hass.states.async_set(MOTION, "on")
    preset = _preset(**TIMER, **{CONF_OCCUPANCY_SENSOR: MOTION})
    await _start(hass, preset, _light(preset))

    await _pick(hass, "Decorative")

    assert _state(hass) == ("on", "occupied")
    assert hass.states.get(REAL).state == "on"


async def test_a_manual_off_does_not_survive_the_round_trip(
    hass: HomeAssistant,
) -> None:
    """Decorative, Own settings, Decorative brings the light back on."""
    _schedule(hass, DECO, on=True)
    preset = _preset(**_follow())
    await _start(hass, preset, _light(preset))
    await _pick(hass, "Decorative")
    await _turn(hass, "turn_off")
    assert hass.states.get(REAL).state == "off"

    await _pick(hass, OPTION_OWN_SETTINGS)
    assert _state(hass) == ("off", "idle")
    await _pick(hass, "Decorative")

    assert _state(hass) == ("on", "scheduled")
    assert hass.states.get(REAL).state == "on"


@pytest.mark.parametrize(
    ("schedule", "match", "comes_on"),
    [
        (DECO, MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND, False),
        (DECO, MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE, False),
        (DECO, MATCH_SCHEDULE_AFTER_RESTART_INSIDE, True),
        (DECO, MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE, True),
        # Another schedule, whose window started at the same moment.
        (NIGHT, MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND, True),
    ],
)
async def test_a_manual_off_and_the_schedule_the_light_already_follows(
    hass: HomeAssistant, schedule: str, match: str, comes_on: bool
) -> None:
    """The window is not new to the light, so it only comes on if told to match."""
    _schedule(hass, DECO, on=True)
    _schedule(hass, NIGHT, on=True)
    preset = _preset(**_follow(schedule, match=match))
    await _start(hass, preset, _light(preset, **_follow()), lit=True)
    await _turn(hass, "turn_off")

    await _pick(hass, "Decorative")

    assert hass.states.get(LIGHT).state == ("on" if comes_on else "off")
    assert hass.states.get(REAL).state == ("on" if comes_on else "off")


@pytest.mark.parametrize("own_schedule_on", [None, True, False])
@pytest.mark.parametrize("new_schedule_on", [True, False])
@pytest.mark.parametrize(
    "end",
    [
        SCHEDULE_END_ACTION_KEEP,
        SCHEDULE_END_ACTION_SWITCH,
        SCHEDULE_END_ACTION_TURN_OFF,
    ],
)
@pytest.mark.parametrize("lit", [False, True])
async def test_switching_to_a_scheduled_light_preset(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    own_schedule_on: bool | None,
    new_schedule_on: bool,
    end: str,
    lit: bool,
) -> None:
    """An off light stays off, and a lit one gets the timer of the settings in force.

    At schedule end is not applied, also from a schedule that is on to one that
    is off. None is a light without a schedule of its own.
    """
    _schedule(hass, NIGHT, on=bool(own_schedule_on))
    _schedule(hass, DECO, on=new_schedule_on)
    preset = _preset(kind=ENTITY_TYPE_SCHEDULED_LIGHT, **_by_schedule(DECO, end=end))
    light = (
        _light(preset)
        if own_schedule_on is None
        else _light(preset, kind=ENTITY_TYPE_SCHEDULED_LIGHT, **_by_schedule(end=end))
    )
    await _start(hass, preset, light, lit=lit)
    await _pass(hass, freezer, 20)

    await _pick(hass, "Decorative")

    assert _state(hass) == (("on", "active") if lit else ("off", "idle"))
    assert hass.states.get(REAL).state == ("on" if lit else "off")
    assert _finishes_in(hass) == ((1800 if new_schedule_on else 900) if lit else None)
    assert hass.states.get(LIGHT).attributes["active_settings"] == (
        "inside_schedule" if new_schedule_on else "outside_schedule"
    )


async def test_an_auto_off_hold_carries_over(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    preset = _preset(**TIMER)
    await _start(hass, preset, _light(preset), lit=True)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.hall_auto_off"}, blocking=True
    )

    await _pick(hass, "Decorative")
    await _pass(hass, freezer, 400)

    assert hass.states.get("switch.hall_auto_off").state == "off"
    assert hass.states.get(REAL).state == "on"


async def test_an_extended_timer_carries_over(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    preset = _preset(**TIMER)
    await _start(hass, preset, _light(preset), lit=True)
    await hass.services.async_call(
        DOMAIN,
        "extend_timer",
        {"entity_id": LIGHT, "duration": {"minutes": 30}},
        blocking=True,
    )
    assert _finishes_in(hass) == 1860

    await _pick(hass, "Decorative")

    assert _finishes_in(hass) == 1860


def _standby(percent: int) -> dict[str, Any]:
    return {CONF_TURN_OFF_TIMEOUT: 300, CONF_STANDBY_BRIGHTNESS: percent}


@pytest.mark.parametrize(
    ("kind", "settings", "switched", "later"),
    [
        (ENTITY_TYPE_LIGHT, TIMER, ("active", 26, 300), ("idle", None)),
        (
            ENTITY_TYPE_LIGHT,
            {CONF_TURN_OFF_TIMEOUT: None},
            ("active", 26, None),
            ("active", 26),
        ),
        (ENTITY_TYPE_LIGHT, _follow(), ("scheduled", 26, None), ("scheduled", 26)),
        (
            ENTITY_TYPE_LIGHT,
            _follow(
                "binary_sensor.closed",
                match=MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE,
            ),
            ("idle", None, None),
            ("idle", None),
        ),
        (
            ENTITY_TYPE_SCHEDULED_LIGHT,
            _by_schedule(NIGHT, inside=_standby(30)),
            ("standby", 76, None),
            ("standby", 76),
        ),
        (
            ENTITY_TYPE_SCHEDULED_LIGHT,
            _by_schedule(NIGHT, inside=TIMER),
            ("active", 26, 300),
            ("idle", None),
        ),
        (
            ENTITY_TYPE_SCHEDULED_LIGHT,
            _by_schedule(DECO, inside=_standby(30)),
            ("active", 26, 300),
            ("standby", 76),
        ),
    ],
    ids=[
        "timeout",
        "no timeout",
        "follow, open",
        "follow, closed, matched",
        "same schedule, standby",
        "same schedule, no standby",
        "another schedule, standby",
    ],
)
async def test_a_switch_at_standby(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    kind: str,
    settings: dict[str, Any],
    switched: tuple[str, int | None, int | None],
    later: tuple[str, int | None],
) -> None:
    """The light counts as on, at the brightness it has, as after an edit.

    Only a standby of the same schedule gives it another brightness at once.
    switched is the machine state, brightness and timer then; later is after 300 s.
    """
    _schedule(hass, NIGHT, on=True)
    _schedule(hass, DECO, on=True)
    _schedule(hass, "binary_sensor.closed", on=False)
    preset = _preset(kind=kind, **settings)
    light = _light(
        preset,
        kind=ENTITY_TYPE_SCHEDULED_LIGHT,
        **_by_schedule(inside=_standby(10)),
    )
    await _start(hass, preset, light)
    assert _state(hass) == ("on", "standby")
    assert hass.states.get(REAL).attributes["brightness"] == 26

    await _pick(hass, "Decorative")

    def _now() -> tuple[str, int | None]:
        return _state(hass)[1], hass.states.get(REAL).attributes.get("brightness")

    assert (*_now(), _finishes_in(hass)) == switched
    await _pass(hass, freezer, 301)
    assert _now() == later


@pytest.mark.parametrize("stage", ["effect", "blink", "warn"])
@pytest.mark.parametrize(
    ("kind", "settings", "lights_it", "dimmed"),
    [
        (ENTITY_TYPE_LIGHT, TIMER, False, ("active", 300)),
        (ENTITY_TYPE_LIGHT, {CONF_TURN_OFF_TIMEOUT: None}, False, ("active", None)),
        (ENTITY_TYPE_LIGHT, _follow(), True, ("scheduled", None)),
        (
            ENTITY_TYPE_LIGHT,
            _follow(NIGHT, match=MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE),
            False,
            ("idle", None),
        ),
        (
            ENTITY_TYPE_SCHEDULED_LIGHT,
            _by_schedule(DECO, inside=_standby(30)),
            True,
            ("active", 300),
        ),
    ],
    ids=["timeout", "no timeout", "follow, open", "follow, closed, matched", "standby"],
)
async def test_a_switch_during_the_off_warning(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    stage: str,
    kind: str,
    settings: dict[str, Any],
    lights_it: bool,
    dimmed: tuple[str, int | None],
) -> None:
    """A dimmed light gets its brightness back, then does as the new settings say.

    One blinked fully off counts as off: it only comes on if they light it.
    """
    _schedule(hass, DECO, on=True)
    real = "light.real_2"
    await add_real(hass, RealLight("real_2", on=True, brightness=200))
    preset = _preset(kind=kind, **settings)
    light = _light(
        preset,
        lights=[real],
        **{
            CONF_EFFECT_DURATION: 10,
            CONF_EFFECT_BRIGHTNESS: 0 if stage == "blink" else 5,
            CONF_WARN_DURATION: 30,
            CONF_WARN_BRIGHTNESS: 20,
        },
    )
    await _start(hass, preset, light)
    await _pass(hass, freezer, 61)
    if stage == "warn":
        await _pass(hass, freezer, 11)
    assert _state(hass) == ("on", "warn" if stage == "warn" else "effect")
    assert hass.states.get(real).state == ("off" if stage == "blink" else "on")
    calls = record_service_calls(hass)

    await _pick(hass, "Decorative")

    expected = hass.states.get(LIGHT).state
    assert hass.states.get(real).state == expected
    if stage == "blink":
        assert expected == ("on" if lights_it else "off")
        return
    assert (_state(hass)[1], _finishes_in(hass)) == dimmed
    restored = [
        c["service_data"].get("brightness") for c in calls if c["domain"] == "light"
    ]
    assert restored[0] == 200
    if expected == "on":
        assert hass.states.get(real).attributes["brightness"] == 200


# ----------------------------------------------------------------------
# The look
# ----------------------------------------------------------------------


class _ColorLight(RealLight):
    """A real light that shows colors and color temperatures."""

    _attr_supported_color_modes = {"color_temp", "rgb"}  # noqa: RUF012
    _attr_color_mode = "color_temp"
    _attr_color_temp_kelvin = 4000

    async def async_turn_on(self, **kwargs: Any) -> None:
        if "rgb_color" in kwargs:
            self._attr_color_mode = "rgb"
            self._attr_rgb_color = kwargs["rgb_color"]
        elif "color_temp_kelvin" in kwargs:
            self._attr_color_mode = "color_temp"
            self._attr_color_temp_kelvin = kwargs["color_temp_kelvin"]
        await super().async_turn_on(**kwargs)


def _look(percent: int, kelvin: int, option: str) -> dict[str, Any]:
    return {
        CONF_AUTO_ON_BRIGHTNESS: percent,
        CONF_AUTO_ON_COLOR_TEMP: kelvin,
        CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled"],
        CONF_TURN_ON_SELECTION_OPTION: option,
    }


DIM, BRIGHT = _look(20, 2700, "Cozy"), _look(80, 5000, "Bright")
BLANK = {
    CONF_AUTO_ON_BRIGHTNESS: None,
    CONF_TURN_ON_SELECTION_ENTITIES: [],
}


async def _look_shown(
    hass: HomeAssistant, preset: MockConfigEntry, light: MockConfigEntry
) -> dict[str, Any]:
    """Return the look that the real light gets at an automatic turn-on."""
    await add_real(hass, _ColorLight("color"), RealSelect("wled", "None yet"))
    hass.states.async_set(MOTION, "off")
    await setup_entries(hass, preset, light)
    await _pick(hass, "Decorative")
    calls = record_service_calls(hass)
    hass.states.async_set(MOTION, "on")
    await settle(hass)
    (sent,) = (
        call["service_data"]
        for call in calls
        if (call["domain"], call["service"]) == ("light", "turn_on")
    )
    selected = [
        call["service_data"]["option"] for call in calls if call["domain"] == "select"
    ]
    return {
        "brightness": sent.get("brightness"),
        "color": sent.get("color_temp_kelvin") or sent.get("rgb_color"),
        "selected": selected,
    }


SHOWN_DIM = {"brightness": 51, "color": 2700, "selected": ["Cozy"]}
SHOWN_BRIGHT = {"brightness": 204, "color": 5000, "selected": ["Bright"]}


@pytest.mark.parametrize("schedule_on", [False, True])
@pytest.mark.parametrize("own", [ENTITY_TYPE_LIGHT, ENTITY_TYPE_SCHEDULED_LIGHT])
@pytest.mark.parametrize("new", [ENTITY_TYPE_LIGHT, ENTITY_TYPE_SCHEDULED_LIGHT])
async def test_a_preset_without_a_look_keeps_the_lights(
    hass: HomeAssistant, own: str, new: str, schedule_on: bool
) -> None:
    """Between two scheduled kinds each settings set keeps its own look.

    A regular preset gets the inside-schedule look of a scheduled light, as a
    conversion keeps it.
    """
    _schedule(hass, NIGHT, on=schedule_on)
    motion = {CONF_TURN_OFF_TIMEOUT: 60, CONF_OCCUPANCY_SENSOR: MOTION, **BLANK}
    preset = (
        _preset(**motion)
        if new == ENTITY_TYPE_LIGHT
        else _preset(kind=new, **_by_schedule(outside=motion, inside=motion))
    )
    light = (
        _light(preset, lights=["light.color"], **BRIGHT)
        if own == ENTITY_TYPE_LIGHT
        else _light(
            preset,
            kind=own,
            lights=["light.color"],
            **_by_schedule(outside=DIM, inside=BRIGHT),
        )
    )
    outside = new == own == ENTITY_TYPE_SCHEDULED_LIGHT and not schedule_on

    shown = await _look_shown(hass, preset, light)

    assert shown == (SHOWN_DIM if outside else SHOWN_BRIGHT)


@pytest.mark.parametrize(
    ("look", "changed"),
    [
        ({CONF_AUTO_ON_BRIGHTNESS: 20}, {"brightness": 51}),
        ({CONF_AUTO_ON_COLOR_TEMP: 2700}, {"color": 2700}),
        # The preset's color replaces the light's, of the other kind.
        ({CONF_AUTO_ON_RGB_COLOR: [255, 0, 0]}, {"color": (255, 0, 0)}),
        (
            {
                CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled"],
                CONF_TURN_ON_SELECTION_OPTION: "Cozy",
            },
            {"selected": ["Cozy"]},
        ),
        (DIM, SHOWN_DIM),
    ],
    ids=["brightness", "color_temp", "rgb", "selection", "all"],
)
async def test_a_presets_own_look_wins_group_by_group(
    hass: HomeAssistant, look: dict[str, Any], changed: dict[str, Any]
) -> None:
    preset = _preset(**TIMER, **{CONF_OCCUPANCY_SENSOR: MOTION}, **look)
    light = _light(preset, lights=["light.color"], **BRIGHT)

    assert await _look_shown(hass, preset, light) == {**SHOWN_BRIGHT, **changed}


# ----------------------------------------------------------------------
# A picker as the option source entity of the turn-on selection
# ----------------------------------------------------------------------

YARD = "light.yard"
YARD_PICKER = "select.yard_settings_preset"


class _Strip(RealSelect):
    """A WLED strip's own select, with a preset named like one of MoLight's."""

    _attr_options = ["RWG Chase", "Decorative"]  # noqa: RUF012

    def __init__(self) -> None:
        super().__init__("wled", "None yet")

    def reset(self) -> None:
        self._attr_current_option = "None yet"
        self.async_write_ha_state()


def _reads(picker: str = PICKER) -> dict[str, Any]:
    """Return a turn-on selection that copies what is chosen in a picker."""
    return {
        CONF_TURN_ON_SELECTION_ENTITIES: ["select.wled"],
        CONF_TURN_ON_SELECTION_OPTION: "RWG Chase",
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY: picker,
    }


def _selected(hass: HomeAssistant, entity_id: str = LIGHT) -> tuple[str | None, ...]:
    """Return on/off, the strip's option, and the source it was applied from."""
    state = hass.states.get(entity_id)
    return (
        state.state,
        hass.states.get("select.wled").state,
        state.attributes["last_turn_on_selection_source"],
    )


# What turns the light on as it loads on the preset's settings.
LIT_BY = {
    "follow": (ENTITY_TYPE_LIGHT, _follow()),
    "occupancy": (ENTITY_TYPE_LIGHT, {**TIMER, CONF_OCCUPANCY_SENSOR: MOTION}),
    "door": (
        ENTITY_TYPE_LIGHT,
        {**TIMER, CONF_DOOR_SENSOR: MOTION, CONF_DOOR_MODE: DOOR_MODE_OPEN_CLOSE},
    ),
    "standby": (
        ENTITY_TYPE_SCHEDULED_LIGHT,
        _by_schedule(
            DECO, inside={CONF_TURN_OFF_TIMEOUT: 60, CONF_STANDBY_BRIGHTNESS: 20}
        ),
    ),
}


@pytest.mark.parametrize("lit_by", list(LIT_BY))
async def test_a_pick_that_turns_the_light_on_reads_the_lights_own_picker(
    hass: HomeAssistant, lit_by: str
) -> None:
    """The picker itself is unavailable while the light reloads on the preset."""
    kind, settings = LIT_BY[lit_by]
    _schedule(hass, DECO, on=True)
    hass.states.async_set(MOTION, "on")
    await add_real(hass, _Strip())
    preset = _preset(kind=kind, **settings)
    await _start(hass, preset, _light(preset, **_reads()))
    records = record_events(hass, "event.hall_events")

    await _pick(hass, "Decorative")

    assert _selected(hass) == ("on", "Decorative", PICKER)
    assert [r["selection"] for r in records if r["event_type"] == "turned_on"] == [
        "Decorative"
    ]


@pytest.mark.parametrize(
    "how", ["edited preset", "saved form", "reload", "enabled", "restart"]
)
async def test_a_load_that_turns_the_light_on_reads_the_lights_own_picker(
    hass: HomeAssistant, how: str
) -> None:
    strip = _Strip()
    await add_real(hass, strip)
    preset = _preset(**_follow(match=MATCH_SCHEDULE_AFTER_RESTART_INSIDE))
    light = _light(preset, **_reads())
    await _start(hass, preset, light)
    await _pick(hass, "Decorative")
    _schedule(hass, DECO, on=True)
    await settle(hass)
    await _turn(hass, "turn_off")
    strip.reset()

    if how == "edited preset":
        await _edit(hass, preset, **{CONF_AUTO_ON_BRIGHTNESS: 40})
    elif how == "saved form":
        await _edit(hass, light, **{CONF_TURN_OFF_TIMEOUT: 90})
    elif how == "reload":
        assert await hass.config_entries.async_reload(light.entry_id)
    elif how == "enabled":
        for disabled_by in (ConfigEntryDisabler.USER, None):
            await hass.config_entries.async_set_disabled_by(light.entry_id, disabled_by)
            await settle(hass)
    else:
        await restart_entries(hass, preset, light)
    await settle(hass)

    assert _selected(hass) == ("on", "Decorative", PICKER)


@pytest.mark.parametrize("how", ["picked one after the other", "edited preset"])
async def test_a_light_reads_the_picker_of_a_light_that_is_reloading(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """The yard's strip follows the hall's picker, and the hall is slow to load."""
    strip = _Strip()
    await add_real(hass, strip, RealLight("real_2"))
    preset = _preset(**_follow(match=MATCH_SCHEDULE_AFTER_RESTART_INSIDE))
    hall = _light(preset)
    yard = _light(preset, name="Yard", lights=["light.real_2"], **_reads())
    await _start(hass, preset, hall, yard)
    if how == "edited preset":
        await _pick(hass, "Decorative")
        await _pick(hass, "Decorative", YARD_PICKER)
    _schedule(hass, DECO, on=True)
    await settle(hass)
    if how == "edited preset":
        await _turn(hass, "turn_off", YARD)
        strip.reset()
    added = light_platform.VirtualLight.async_added_to_hass
    gate = asyncio.Event()

    async def _slow_hall(self: Any) -> None:
        if self.unique_id == hall.entry_id:
            await gate.wait()
        await added(self)

    monkeypatch.setattr(light_platform.VirtualLight, "async_added_to_hass", _slow_hall)
    if how == "edited preset":
        hass.config_entries.async_update_entry(
            preset, options={**preset.data, CONF_AUTO_ON_BRIGHTNESS: 40}
        )
    else:
        for picker in (PICKER, YARD_PICKER):
            await hass.services.async_call(
                "select", "select_option", {"entity_id": picker, "option": "Decorative"}
            )
    for _ in range(100):
        await asyncio.sleep(0)
    hall_state, selected = hall.state, _selected(hass, YARD)
    gate.set()
    await settle(hass)

    assert hall_state is ConfigEntryState.SETUP_IN_PROGRESS
    assert selected == ("on", "Decorative", PICKER)


def _source_entities(entry: MockConfigEntry) -> list[str | None]:
    """Return the option source entity of each settings set of an entry."""
    settings = entry_settings(entry)
    sets = [settings[s] for s in _SETS if s in settings] or [settings]
    return [s.get(CONF_TURN_ON_SELECTION_SOURCE_ENTITY) for s in sets]


_SETS = (CONF_OUTSIDE_SCHEDULE_SETTINGS, CONF_INSIDE_SCHEDULE_SETTINGS)
READERS = {
    "light": lambda: _light(name="Yard", lights=["light.real_2"], **TIMER, **_reads()),
    "scheduled light": lambda: _light(
        kind=ENTITY_TYPE_SCHEDULED_LIGHT,
        name="Yard",
        lights=["light.real_2"],
        **_by_schedule(outside={**TIMER, **_reads()}, inside={**TIMER, **_reads()}),
    ),
    "preset": lambda: _preset("Porch", **TIMER, **_reads()),
}


@pytest.mark.parametrize("picker_first", [False, True])
@pytest.mark.parametrize("reader", list(READERS))
async def test_a_deleted_lights_picker_is_no_longer_an_option_source(
    hass: HomeAssistant, reader: str, picker_first: bool
) -> None:
    """The light or preset that read it goes on with its fixed/fallback option."""
    await add_real(hass, _Strip(), RealLight("real_2"))
    preset, read_by = _preset(), READERS[reader]()
    hall = _light(preset)
    entries = [preset, hall, read_by]
    if reader == "preset":
        entries.append(
            _light(read_by, name="Yard", lights=["light.real_2"], chosen=read_by)
        )
    await _start(hass, *entries)
    assert set(_source_entities(read_by)) == {PICKER}
    if picker_first:
        await _edit(hass, hall, **{CONF_SETTINGS_PRESETS: []})
        assert hass.states.get(PICKER) is None

    await hass.config_entries.async_remove(hall.entry_id)
    await settle(hass)

    assert set(_source_entities(read_by)) == {None}
    await _turn(hass, "turn_on", YARD)
    assert _selected(hass, YARD) == ("on", "RWG Chase", "fixed")


async def test_a_picker_that_comes_back_is_an_option_source_again(
    hass: HomeAssistant,
) -> None:
    """Replacing a light's only preset deletes its picker for a moment."""
    await add_real(hass, _Strip(), RealLight("real_2"))
    preset = _preset()
    hall, yard = _light(preset), READERS["light"]()
    await _start(hass, preset, hall, yard)

    await _edit(hass, hall, **{CONF_SETTINGS_PRESETS: []})
    await _turn(hass, "turn_on", YARD)
    assert _selected(hass, YARD) == ("on", "RWG Chase", "fixed")
    await _turn(hass, "turn_off", YARD)
    await _edit(hass, hall, **{CONF_SETTINGS_PRESETS: [preset.entry_id]})
    await _pick(hass, "Decorative")
    await _turn(hass, "turn_on", YARD)

    assert _selected(hass, YARD) == ("on", "Decorative", PICKER)


# ----------------------------------------------------------------------
# Editing, renaming and deleting a preset
# ----------------------------------------------------------------------


async def test_an_edited_preset_reloads_only_the_lights_using_it(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Its type cannot be lost either: an edit's options do not hold it."""
    preset = _preset(**TIMER)
    using = _light(preset, chosen=preset)
    offering = _light(preset, name="Porch", lights=["light.real_2"])
    await add_real(hass, RealLight("real_2", on=True))
    await _start(hass, preset, using, offering, lit=True)
    await _pass(hass, freezer, 20)

    await _edit(hass, preset, **{CONF_TURN_OFF_TIMEOUT: 500})

    assert _finishes_in(hass) == 500
    assert _finishes_in(hass, "light.porch") == 40


async def test_a_renamed_preset_is_renamed_in_every_picker(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A light that only offers it keeps its timer."""
    preset = _preset(**TIMER)
    using = _light(preset, chosen=preset)
    offering = _light(preset, name="Porch", lights=["light.real_2"])
    await add_real(hass, RealLight("real_2", on=True))
    await _start(hass, preset, using, offering, lit=True)
    await _pass(hass, freezer, 20)

    await _edit(hass, preset, **{CONF_NAME: "Christmas"})

    for picker, chosen in (
        (PICKER, "Christmas"),
        ("select.porch_settings_preset", OPTION_OWN_SETTINGS),
    ):
        state = hass.states.get(picker)
        assert state.attributes["options"] == [OPTION_OWN_SETTINGS, "Christmas"]
        assert state.state == chosen
    assert _finishes_in(hass, "light.porch") == 40
    assert hass.states.get(LIGHT).name == "Hall"
    assert hass.states.get(LIGHT).attributes["settings_preset"] == "Christmas"
    assert hass.states.get("light.porch").attributes["settings_preset"] is None


async def test_a_deleted_preset_gives_its_lights_their_own_settings(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The picker goes with the last preset, and stays for the others."""
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    both = _light(tree, porch, chosen=tree)
    one = _light(tree, name="Yard", lights=["light.real_2"])
    await _start(hass, tree, porch, both, one, lit=True)
    assert _finishes_in(hass) == 300

    await hass.config_entries.async_remove(tree.entry_id)
    await settle(hass)

    assert _finishes_in(hass) == 60
    assert hass.states.get(LIGHT).attributes["settings_preset"] is None
    state = hass.states.get(PICKER)
    assert state.state == OPTION_OWN_SETTINGS
    assert state.attributes["options"] == [OPTION_OWN_SETTINGS, "Porch"]
    assert hass.states.get("select.yard_settings_preset") is None
    assert "select.yard_settings_preset" not in _entity_ids(hass, one)
    for light in (both, one):
        assert tree.entry_id not in light.options[CONF_SETTINGS_PRESETS]
        assert CONF_SETTINGS_PRESET not in light.options


async def test_a_preset_taken_off_the_list_is_no_longer_used(
    hass: HomeAssistant,
) -> None:
    preset = _preset(**TIMER)
    light = _light(preset, chosen=preset)
    await _start(hass, preset, light, lit=True)

    await _edit(hass, light, **{CONF_SETTINGS_PRESETS: []})

    assert _finishes_in(hass) == 60
    assert hass.states.get(LIGHT).attributes["settings_preset"] is None
    assert hass.states.get(PICKER) is None
    assert PICKER not in _entity_ids(hass, light)


async def test_a_preset_reloads_and_unloads_without_warnings(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """It has no platforms to unload, which is not the same as not knowing them."""
    preset = _preset()
    await _start(hass, preset, _light(preset))
    caplog.clear()

    assert await hass.config_entries.async_reload(preset.entry_id)
    assert await hass.config_entries.async_unload(preset.entry_id)
    await settle(hass)

    assert preset.state is ConfigEntryState.NOT_LOADED
    assert [r.message for r in caplog.records if r.levelname == "WARNING"] == []


@pytest.mark.parametrize("disabled", [False, True])
async def test_a_preset_follows_its_sensors(
    hass: HomeAssistant, disabled: bool
) -> None:
    """A new entity ID and a deleted sensor reach the light using the preset.

    A disabled preset stays in use, and cannot tell its lights itself.
    """
    hass.states.async_set("binary_sensor.pir", "off")
    sensor = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Hall Motion",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.pir",
        },
        **VERSION,
    )
    preset = _preset(**TIMER, **{CONF_OCCUPANCY_SENSOR: MOTION})
    await _start(hass, sensor, preset, _light(preset, chosen=preset))
    if disabled:
        await hass.config_entries.async_set_disabled_by(
            preset.entry_id, ConfigEntryDisabler.USER
        )
        await settle(hass)

    er.async_get(hass).async_update_entity(MOTION, new_entity_id="binary_sensor.new")
    await settle(hass)
    attributes = hass.states.get(LIGHT).attributes
    assert attributes["occupancy_sensor"] == "binary_sensor.new"

    await hass.config_entries.async_remove(sensor.entry_id)
    await settle(hass)
    assert hass.states.get(LIGHT).attributes["occupancy_sensor"] is None
    await _turn(hass, "turn_on")
    assert _finishes_in(hass) == 300


# ----------------------------------------------------------------------
# A restart
# ----------------------------------------------------------------------


@pytest.mark.parametrize("light_first", [True, False])
async def test_a_restart_keeps_the_chosen_preset(
    hass: HomeAssistant, light_first: bool
) -> None:
    """The light can load before its preset, which is read loaded or not."""
    _schedule(hass, DECO, on=True)
    preset = _preset(**_follow())
    light = _light(preset)
    await _start(hass, preset, light)
    await _pick(hass, "Decorative")

    await restart_entries(hass, *((light, preset) if light_first else (preset, light)))
    await settle(hass)

    assert hass.states.get(PICKER).state == "Decorative"
    assert _state(hass) == ("on", "scheduled")
    _schedule(hass, DECO, on=False)
    await settle(hass)
    assert hass.states.get(REAL).state == "off"


# ----------------------------------------------------------------------
# Forms, the conversion and the sensor assignment
# ----------------------------------------------------------------------


async def _open_form(hass: HomeAssistant, light: MockConfigEntry) -> str:
    result = await hass.config_entries.options.async_init(light.entry_id)
    return result["flow_id"]


async def _save_form(
    hass: HomeAssistant, flow_id: str, seconds: int, *presets: MockConfigEntry
) -> None:
    result = await hass.config_entries.options.async_configure(
        flow_id,
        {
            **EMPTY_LIGHT_SECTIONS,
            CONF_SETTINGS_PRESETS: [preset.entry_id for preset in presets],
            CONF_NAME: "Hall",
            CONF_LIGHTS: [REAL],
            CONF_TURN_OFF_TIMEOUT: seconds,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass)


async def test_a_saved_light_form_keeps_the_presets(hass: HomeAssistant) -> None:
    """The form edits the light's own settings, also while a preset is chosen."""
    preset = _preset(**TIMER)
    light = _light(preset)
    await _start(hass, preset, light, lit=True)

    await _save_form(hass, await _open_form(hass, light), 120, preset)
    assert _finishes_in(hass) == 120
    await _pick(hass, "Decorative")
    await _save_form(hass, await _open_form(hass, light), 90, preset)

    assert hass.states.get(PICKER).state == "Decorative"
    assert _finishes_in(hass) == 300
    await _pick(hass, OPTION_OWN_SETTINGS)
    assert _finishes_in(hass) == 90


async def test_a_saved_scheduled_light_form_keeps_the_presets(
    hass: HomeAssistant, schedule_entry: MockConfigEntry
) -> None:
    """Its last step saves the same way, and neither settings set gets the keys."""
    preset = _preset(**TIMER)
    light = _light(
        preset,
        kind=ENTITY_TYPE_SCHEDULED_LIGHT,
        **_by_schedule("binary_sensor.test_schedule"),
    )
    await _start(hass, schedule_entry, preset, light, lit=True)
    flow_id = await _open_form(hass, light)
    await _pick(hass, "Decorative")

    for step in (
        {
            CONF_NAME: "Hall",
            CONF_LIGHTS: [REAL],
            CONF_SCHEDULE_SENSOR: "binary_sensor.test_schedule",
            CONF_SETTINGS_PRESETS: [preset.entry_id],
        },
        {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 90},
        {**EMPTY_INSIDE_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 120},
    ):
        result = await hass.config_entries.options.async_configure(flow_id, step)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass)

    assert hass.states.get(PICKER).state == "Decorative"
    for settings_set in (CONF_OUTSIDE_SCHEDULE_SETTINGS, CONF_INSIDE_SCHEDULE_SETTINGS):
        assert CONF_SETTINGS_PRESETS not in light.options[settings_set]
    await _pick(hass, OPTION_OWN_SETTINGS)
    # The schedule is on at the tests' noon.
    assert _finishes_in(hass) == 120


async def test_a_form_left_open_saves_the_preset_chosen_since(
    hass: HomeAssistant,
) -> None:
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    light = _light(tree, porch, chosen=tree)
    await _start(hass, tree, porch, light)
    flow_id = await _open_form(hass, light)

    await _pick(hass, "Porch")
    await _save_form(hass, flow_id, 90, tree, porch)

    assert hass.states.get(PICKER).state == "Porch"


async def test_a_form_left_open_does_not_bring_a_deleted_preset_back(
    hass: HomeAssistant,
) -> None:
    tree, porch = _preset("Tree", **TIMER), _preset("Porch", **TIMER)
    light = _light(tree, porch, chosen=tree)
    await _start(hass, tree, porch, light)
    flow_id = await _open_form(hass, light)

    await hass.config_entries.async_remove(tree.entry_id)
    await settle(hass)
    await _save_form(hass, flow_id, 90, tree, porch)

    assert light.options[CONF_SETTINGS_PRESETS] == [porch.entry_id]
    assert CONF_SETTINGS_PRESET not in light.options


async def test_a_conversion_keeps_the_presets_and_the_lights_own_kind(
    hass: HomeAssistant,
) -> None:
    """It converts the light's own settings, and the preset stays in force.

    The light's device keeps the model of its own kind, not of the preset's.
    """

    preset = _preset(kind=ENTITY_TYPE_SCHEDULED_LIGHT, **_by_schedule(DECO))
    gate = {CONF_SCHEDULE_SENSOR: NIGHT, CONF_SCHEDULE_MODE: SCHEDULE_MODE_GATE_KEEP}
    light = _light(preset, chosen=preset, **gate)
    presets = {
        CONF_SETTINGS_PRESETS: [preset.entry_id],
        CONF_SETTINGS_PRESET: preset.entry_id,
    }
    await _start(hass, preset, light, lit=True)
    assert _device(hass, light).model == DEVICE_MODELS[ENTITY_TYPE_LIGHT]

    for direction, kind in (
        ("convert_to_scheduled", ENTITY_TYPE_SCHEDULED_LIGHT),
        ("convert_to_regular", ENTITY_TYPE_LIGHT),
    ):
        await _convert(hass, direction, LIGHT)
        await settle(hass)
        assert light.data[CONF_ENTITY_TYPE] == kind
        assert {key: light.data[key] for key in presets} == presets
        for settings_set in (
            CONF_OUTSIDE_SCHEDULE_SETTINGS,
            CONF_INSIDE_SCHEDULE_SETTINGS,
        ):
            assert not presets.keys() & light.data.get(settings_set, {}).keys()
        assert _device(hass, light).model == DEVICE_MODELS[kind]
        assert hass.states.get(PICKER).state == "Decorative"
        assert _finishes_in(hass) == 900


async def test_assigning_a_sensor_changes_the_lights_own_settings(
    hass: HomeAssistant,
) -> None:
    """Both preset keys stay, and the preset in force is left alone."""
    hass.states.async_set("binary_sensor.pir", "off")
    sensor = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Hall Motion",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.pir",
            "occupancy_timeout": 30,
        },
        **VERSION,
    )
    preset = _preset(**TIMER)
    light = _light(preset, chosen=preset)
    await _start(hass, sensor, preset, light)

    result = await _reach_assign_kind(hass, "assign_occupancy")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"assign_sensor": MOTION, "assign_role": "occupancy"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"assign_lights": [LIGHT]}
    )
    assert result["reason"] == "assign_done"
    await settle(hass)

    assert hass.states.get(PICKER).state == "Decorative"
    assert hass.states.get(LIGHT).attributes["occupancy_sensor"] is None
    await _pick(hass, OPTION_OWN_SETTINGS)
    assert hass.states.get(LIGHT).attributes["occupancy_sensor"] == MOTION


# ----------------------------------------------------------------------
# Repairs and diagnostics
# ----------------------------------------------------------------------

BROKEN_TRIGGER = [{"platform": "mqtt_missing", "topic": "x"}]
BROKEN = {
    "keep_on_always_on": (
        ENTITY_TYPE_LIGHT,
        {**TIMER, CONF_KEEP_ON_ENTITIES: [REAL]},
    ),
    "keep_on_never_on": (
        ENTITY_TYPE_LIGHT,
        {**TIMER, CONF_KEEP_ON_ENTITIES: ["media_player.tv"]},
    ),
    "scheduled_light_no_schedule": (
        ENTITY_TYPE_SCHEDULED_LIGHT,
        {**_by_schedule(), CONF_SCHEDULE_SENSOR: None},
    ),
    "turn_on_trigger_not_attached": (
        ENTITY_TYPE_LIGHT,
        {**TIMER, CONF_TURN_ON_TRIGGERS: BROKEN_TRIGGER},
    ),
    "turn_off_trigger_not_attached": (
        ENTITY_TYPE_LIGHT,
        {**TIMER, CONF_TURN_OFF_TRIGGERS: BROKEN_TRIGGER},
    ),
}


def _issue_keys(hass: HomeAssistant, entry: MockConfigEntry) -> list[str]:
    return [
        issue.translation_key
        for (domain, issue_id), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN and issue_id.startswith(entry.entry_id)
    ]


@pytest.mark.allow_warning_log
@pytest.mark.allow_error_log
@pytest.mark.parametrize("key", BROKEN)
async def test_an_issue_in_a_presets_settings_names_the_preset(
    hass: HomeAssistant, key: str
) -> None:
    """Its Configure is the one to open. It clears with the light's own settings."""
    kind, settings = BROKEN[key]
    preset = _preset(kind=kind, **settings)
    light = _light(preset)
    await _start(hass, preset, light)
    assert molight_issues(hass, light.entry_id) == {}

    await _pick(hass, "Decorative")
    assert _issue_keys(hass, light) == [f"{key}_preset"]
    ((_, placeholders),) = molight_issues(hass, light.entry_id).items()
    assert placeholders["preset"] == "Decorative"
    text = await async_get_translations(hass, "en", "issues", [DOMAIN])
    for part in ("title", "description"):
        template = text[f"component.{DOMAIN}.issues.{key}_preset.{part}"]
        assert "{" not in template.format(**placeholders)
    assert "{preset}" in template

    await _pick(hass, OPTION_OWN_SETTINGS)
    assert molight_issues(hass, light.entry_id) == {}


@pytest.mark.allow_warning_log
@pytest.mark.allow_error_log
@pytest.mark.parametrize("key", BROKEN)
async def test_an_issue_in_a_lights_own_settings_does_not(
    hass: HomeAssistant, key: str
) -> None:
    kind, settings = BROKEN[key]
    preset = _preset(**TIMER)
    light = _light(preset, kind=kind, **settings)
    await _start(hass, preset, light)

    assert _issue_keys(hass, light) == [key]


@pytest.mark.parametrize("name", ["strings.json", "translations/en.json"])
def test_every_preset_issue_keeps_the_title_of_its_own(name: str) -> None:
    path = Path(molight.__file__).parent / name
    issues = json.loads(path.read_text("utf-8"))["issues"]
    for key in BROKEN:
        assert issues[f"{key}_preset"]["title"] == issues[key]["title"]


@pytest.mark.real_clock  # the download's access log reads the real time zone
async def test_diagnostics_tell_which_preset_is_used(
    hass: HomeAssistant, hass_client
) -> None:
    """The settings in force are listed, and what they reference."""
    preset = _preset(**_follow())
    light = _light(preset, chosen=preset, **{CONF_OCCUPANCY_SENSOR: MOTION})
    await _start(hass, preset, light)

    diag = await get_diagnostics_for_config_entry(hass, hass_client, light)
    assert diag["settings_preset"]["title"] == "Decorative"
    assert diag["resolved_settings"] == {
        CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
        CONF_NAME: "Hall",
        CONF_LIGHTS: [REAL],
        **_follow(),
    }
    assert set(diag["references"]) == {REAL, MOTION, DECO}

    diag = await get_diagnostics_for_config_entry(hass, hass_client, preset)
    assert [offered["entry_id"] for offered in diag["offered_by"]] == [light.entry_id]
    assert diag["entities"] == []
    assert set(diag["references"]) == {DECO}


@pytest.mark.real_clock
async def test_diagnostics_of_a_light_on_its_own_settings(
    hass: HomeAssistant, hass_client
) -> None:
    preset = _preset()
    light = _light(preset)
    await _start(hass, preset, light)

    diag = await get_diagnostics_for_config_entry(hass, hass_client, light)

    assert not {"settings_preset", "resolved_settings", "offered_by"} & diag.keys()
