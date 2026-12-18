"""turned_on_by and turned_off_by on the write that turns the light on or off.

An automation triggered by the light turning on or off reads the new state of
that change, so the reason has to be there and not only on a later write.
Each test records every write whose on/off differs from the one before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.setup import async_setup_component

from custom_components.molight.const import (
    ILLUMINANCE_MODE_CONTROL,
    REASON_BRIGHT,
    REASON_DOOR,
    REASON_FALSE_DETECTION,
    REASON_GONE,
    REASON_ILLUMINANCE,
    REASON_OCCUPANCY,
    REASON_PHYSICAL,
    REASON_RESUME,
    REASON_SCHEDULE_END,
    REASON_SCHEDULE_START,
    REASON_TIMER,
    REASON_TURN_OFF_TRIGGER,
    REASON_TURN_ON_TRIGGER,
    REASON_VIRTUAL,
    REASON_WRAPPED,
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_MODE_FOLLOW,
    STATE_IDLE,
)
from tests.conftest import make_light_entry, remove_unregistered, setup_entries
from tests.events import tick
from tests.real_entities import InstantLight, RealLight, add_real
from tests.test_light_nested import INNER, INNER_OCC, OUTER, _nested
from tests.test_light_turned_off_by import ALL_OFF, BUTTON, _light_up
from tests.test_light_turned_on_by import (
    DOOR,
    ILLUM,
    MARKER,
    OCC,
    REAL,
    SCHED,
    SCHEDULED,
    SETTINGS_SCHEDULE,
    THEME,
    TRIGGER,
    VIRTUAL,
    _call,
    _porch,
    _set,
    _setup,
)

if TYPE_CHECKING:
    from homeassistant.core import Event, EventStateChangedData, HomeAssistant

pytestmark = pytest.mark.usefixtures("virtual_light_behavior_variant")
regular_only = pytest.mark.regular_virtual_light_only

ON_BY = "turned_on_by"
OFF_BY = "turned_off_by"


@pytest.fixture(autouse=True)
def _theme(hass: HomeAssistant) -> None:
    hass.states.async_set(THEME, "Normal")


def _changes(
    hass: HomeAssistant, attribute: str, entity_id: str = VIRTUAL
) -> list[tuple[str, str | None]]:
    """Record on/off and the attribute of each write that changes on/off."""
    seen = []

    @callback
    def _on_change(event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and old.state != new.state:
            seen.append((new.state, new.attributes.get(attribute)))

    async_track_state_change_event(hass, entity_id, _on_change)
    return seen


def _off_writes(hass: HomeAssistant) -> list[str]:
    """Record the molight_state of each write that shows the light off."""
    seen = []

    @callback
    def _on_write(event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if new is not None and new.state == "off":
            seen.append(new.attributes["molight_state"])

    async_track_state_change_event(hass, VIRTUAL, _on_write)
    return seen


# ---------------------------------------------------------------------------
# turned_off_by
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason",
    [
        REASON_VIRTUAL,
        REASON_PHYSICAL,
        REASON_TIMER,
        REASON_BRIGHT,
        REASON_TURN_OFF_TRIGGER,
        REASON_GONE,
    ],
)
async def test_turn_off_names_its_reason(
    hass: HomeAssistant, freezer, reason: str
) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    await _setup(
        hass,
        make_light_entry(
            illuminance=ILLUM,
            illuminance_mode=ILLUMINANCE_MODE_CONTROL,
            turn_off_triggers=[ALL_OFF],
        ),
        binary_sensor__illum="off",
        input_boolean__all_off="off",
    )
    await _light_up(hass)
    seen = _changes(hass, OFF_BY)

    if reason == REASON_VIRTUAL:
        await _call(hass, "turn_off", VIRTUAL)
    elif reason == REASON_PHYSICAL:
        await _set(hass, REAL, "off")
    elif reason == REASON_TIMER:
        await tick(hass, freezer, 61)
    elif reason == REASON_BRIGHT:
        await _set(hass, ILLUM, "on")
    elif reason == REASON_TURN_OFF_TRIGGER:
        await _set(hass, BUTTON, "on")
    else:
        await remove_unregistered(hass, REAL)
    assert seen == [("off", reason)]


@pytest.mark.parametrize(
    "reason", [REASON_TIMER, REASON_VIRTUAL, REASON_BRIGHT, REASON_TURN_OFF_TRIGGER]
)
async def test_off_of_a_light_that_replies_at_once_is_written_idle(
    hass: HomeAssistant, freezer, reason: str
) -> None:
    """The real light replies inside the off call, before the light goes idle."""
    assert await async_setup_component(hass, "homeassistant", {})
    await add_real(hass, InstantLight("real_1"))
    hass.states.async_set(ILLUM, "off")
    hass.states.async_set(BUTTON, "off")
    await setup_entries(
        hass,
        make_light_entry(
            illuminance=ILLUM,
            illuminance_mode=ILLUMINANCE_MODE_CONTROL,
            turn_off_triggers=[ALL_OFF],
        ),
    )
    await _call(hass, "turn_on", VIRTUAL)
    seen = _changes(hass, OFF_BY)
    off_writes = _off_writes(hass)

    if reason == REASON_TIMER:
        await tick(hass, freezer, 61)
    elif reason == REASON_VIRTUAL:
        await _call(hass, "turn_off", VIRTUAL)
    elif reason == REASON_BRIGHT:
        await _set(hass, ILLUM, "on")
    else:
        await _set(hass, BUTTON, "on")
    assert hass.states.get(REAL).state == "off"
    assert seen == [("off", reason)]
    assert off_writes
    assert set(off_writes) == {STATE_IDLE}


async def test_false_detection_off_names_its_reason(
    hass: HomeAssistant, freezer
) -> None:
    await _setup(
        hass,
        make_light_entry(occupancy=OCC, false_off_delay=5),
        binary_sensor__occ="off",
    )
    await _set(hass, OCC, "on")
    seen = _changes(hass, OFF_BY)
    await _set(hass, OCC, "off", last_clear_false_detection=True)
    await tick(hass, freezer, 6)
    assert seen == [("off", REASON_FALSE_DETECTION)]


@regular_only
async def test_follow_window_end_names_schedule_end(hass: HomeAssistant) -> None:
    """The case first seen on a real install, for lights on a Follow schedule."""
    await _setup(
        hass,
        make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW),
        binary_sensor__sched="off",
    )
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    seen = _changes(hass, OFF_BY)
    await _set(hass, SCHED, "off")
    assert seen == [("off", REASON_SCHEDULE_END)]


@regular_only
async def test_wrapped_light_turning_itself_off_names_wrapped(
    hass: HomeAssistant, freezer
) -> None:
    hass.states.async_set(INNER_OCC, "off")
    inner = make_light_entry(
        name="Inner", lights=[REAL], timeout=30, occupancy=INNER_OCC
    )
    await _nested(hass, "regular", inner=inner)
    await _set(hass, INNER_OCC, "on")
    await _set(hass, INNER_OCC, "off")
    seen_inner = _changes(hass, OFF_BY, INNER)
    seen_outer = _changes(hass, OFF_BY, OUTER)
    await tick(hass, freezer, 31)
    assert seen_inner == [("off", REASON_TIMER)]
    assert seen_outer == [("off", REASON_WRAPPED)]


@regular_only
@pytest.mark.parametrize("how", [REASON_VIRTUAL, REASON_PHYSICAL, REASON_SCHEDULE_END])
async def test_light_at_standby_that_is_turned_off_names_its_reason(
    hass: HomeAssistant, how: str
) -> None:
    await add_real(hass, RealLight("real_1"))
    hass.states.async_set(OCC, "off")
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await setup_entries(hass, _porch(schedule_end_action=SCHEDULE_END_ACTION_TURN_OFF))
    await _set(hass, SETTINGS_SCHEDULE, "on")
    seen = _changes(hass, OFF_BY, SCHEDULED)

    if how == REASON_VIRTUAL:
        await _call(hass, "turn_off", SCHEDULED)
    elif how == REASON_PHYSICAL:
        await _call(hass, "turn_off", REAL)
    else:
        await _set(hass, SETTINGS_SCHEDULE, "off")
    assert seen == [("off", how)]


# ---------------------------------------------------------------------------
# turned_on_by, the same check for the turn-on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason",
    [
        REASON_VIRTUAL,
        REASON_PHYSICAL,
        REASON_OCCUPANCY,
        REASON_DOOR,
        REASON_TURN_ON_TRIGGER,
    ],
)
async def test_turn_on_names_its_reason(hass: HomeAssistant, reason: str) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    await _setup(
        hass,
        make_light_entry(occupancy=OCC, door=DOOR, turn_on_triggers=[TRIGGER]),
        binary_sensor__occ="off",
        binary_sensor__door="off",
        lock__back_door="locked",
    )
    seen = _changes(hass, ON_BY)

    if reason == REASON_VIRTUAL:
        await _call(hass, "turn_on", VIRTUAL)
    elif reason == REASON_PHYSICAL:
        await _set(hass, REAL, "on", brightness=120)
    elif reason == REASON_OCCUPANCY:
        await _set(hass, OCC, "on")
    elif reason == REASON_DOOR:
        await _set(hass, DOOR, "on")
    else:
        await _set(hass, "lock.back_door", "unlocked")
    assert seen == [("on", reason)]


async def test_going_dark_names_illuminance_and_resume(
    hass: HomeAssistant, freezer
) -> None:
    await _setup(
        hass,
        make_light_entry(
            occupancy=OCC, illuminance=ILLUM, illuminance_mode=ILLUMINANCE_MODE_CONTROL
        ),
        binary_sensor__occ="off",
        binary_sensor__illum="on",
    )
    seen = _changes(hass, ON_BY)
    await _set(hass, OCC, "on")
    await _set(hass, ILLUM, "off")
    await _set(hass, OCC, "off")
    await tick(hass, freezer, 20)
    await _set(hass, ILLUM, "on")
    await tick(hass, freezer, 10)
    await _set(hass, ILLUM, "off")
    assert seen[0::2] == [("on", REASON_ILLUMINANCE), ("on", REASON_RESUME)]


@regular_only
async def test_follow_window_start_names_schedule_start(hass: HomeAssistant) -> None:
    await _setup(
        hass,
        make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW),
        binary_sensor__sched="off",
    )
    seen = _changes(hass, ON_BY)
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    assert seen == [("on", REASON_SCHEDULE_START)]


@regular_only
async def test_wrapped_light_lighting_itself_names_wrapped(hass: HomeAssistant) -> None:
    hass.states.async_set(INNER_OCC, "off")
    inner = make_light_entry(
        name="Inner", lights=[REAL], timeout=60, occupancy=INNER_OCC
    )
    await _nested(hass, "regular", inner=inner)
    seen_inner = _changes(hass, ON_BY, INNER)
    seen_outer = _changes(hass, ON_BY, OUTER)
    await _set(hass, INNER_OCC, "on")
    assert seen_inner == [("on", REASON_OCCUPANCY)]
    assert seen_outer == [("on", REASON_WRAPPED)]
