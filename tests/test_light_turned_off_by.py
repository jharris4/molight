"""The turned_off_by attribute: why the light last turned off.

It is the reason of the last turned_off event that did not stop at standby,
and null while the light is on or at standby. Every test reads the published
state, so a missing write fails it.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from homeassistant.core import State, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import mock_restore_cache

from custom_components.molight.const import (
    ILLUMINANCE_MODE_CONTROL,
    MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE,
    REASON_BRIGHT,
    REASON_FALSE_DETECTION,
    REASON_GONE,
    REASON_PHYSICAL,
    REASON_REJECTED,
    REASON_SCHEDULE_END,
    REASON_STARTUP,
    REASON_TIMER,
    REASON_TURN_OFF_TRIGGER,
    REASON_VIRTUAL,
    REASON_WRAPPED,
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_MODE_FOLLOW,
    STATE_ACTIVE,
    STATE_EFFECT,
    STATE_IDLE,
    STATE_OCCUPIED,
    STATE_STANDBY,
    STATE_WARN,
)
from tests.conftest import (
    finish_startup,
    make_light_entry,
    remove_unregistered,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import tick
from tests.real_entities import RealLight, add_real
from tests.test_light_nested import INNER, INNER_OCC, OUTER, _nested
from tests.test_light_selection import (
    _drain,
    _run_script,
    _selection_entry,
    _SlowSelect,
    _stop_script,
)
from tests.test_light_turned_on_by import (
    AMBIENT,
    ILLUM,
    MARKER,
    OCC,
    REAL,
    SCHED,
    SCHEDULED,
    SELECTION,
    SETTINGS_SCHEDULE,
    THEME,
    VIRTUAL,
    _call,
    _down,
    _porch,
    _set,
    _setup,
)
from tests.test_light_unavailable import _OFFLINE, _MemberLight

if TYPE_CHECKING:
    from homeassistant.core import Event, EventStateChangedData, HomeAssistant

pytestmark = pytest.mark.usefixtures("virtual_light_behavior_variant")
regular_only = pytest.mark.regular_virtual_light_only

BUTTON = "input_boolean.all_off"
ALL_OFF = {"platform": "state", "entity_id": [BUTTON], "to": "on"}


@pytest.fixture(autouse=True)
def _theme(hass: HomeAssistant) -> None:
    hass.states.async_set(THEME, "Normal")


def _read(state: State) -> tuple[str, str, str | None]:
    attributes = state.attributes
    return state.state, attributes["molight_state"], attributes["turned_off_by"]


def _shown(
    hass: HomeAssistant, entity_id: str = VIRTUAL
) -> tuple[str, str, str | None]:
    """The light's on/off, its machine state and the published turned_off_by."""
    return _read(hass.states.get(entity_id))


def _record(
    hass: HomeAssistant, entity_id: str = VIRTUAL
) -> list[tuple[str, str, str | None]]:
    """Record every state the light publishes from now on, as _shown reads it."""
    seen = []

    @callback
    def _on_change(event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        if new_state is not None and new_state.state in ("on", "off"):
            seen.append(_read(new_state))

    async_track_state_change_event(hass, entity_id, _on_change)
    return seen


async def _light_up(hass: HomeAssistant) -> None:
    """Turn the light on through its entity, with its real light following."""
    await _call(hass, "turn_on", VIRTUAL, brightness=200)
    await _set(hass, REAL, "on", brightness=200)


async def _off_by_timer(hass: HomeAssistant, freezer, **kwargs):
    """Set a light up and let its timer turn it off."""
    entry = make_light_entry(**kwargs)
    await _setup(hass, entry)
    await _light_up(hass)
    await tick(hass, freezer, 61)
    await _set(hass, REAL, "off")
    assert _shown(hass) == ("off", STATE_IDLE, REASON_TIMER)
    return entry


# ---------------------------------------------------------------------------
# Each reason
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
async def test_names_what_turned_the_light_off(
    hass: HomeAssistant, freezer, reason: str
) -> None:
    """Null on a new light and while it is on, and the reason after the off."""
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
    assert _shown(hass) == ("off", STATE_IDLE, None)
    await _light_up(hass)
    assert _shown(hass) == ("on", STATE_ACTIVE, None)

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
    assert _shown(hass) == ("off", STATE_IDLE, reason)


async def test_false_detection_off_delay_names_false_detection(
    hass: HomeAssistant, freezer
) -> None:
    await _setup(
        hass,
        make_light_entry(occupancy=OCC, false_off_delay=5),
        binary_sensor__occ="off",
    )
    await _set(hass, OCC, "on")
    assert _shown(hass) == ("on", STATE_OCCUPIED, None)
    await _set(hass, OCC, "off", last_clear_false_detection=True)
    await tick(hass, freezer, 6)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_FALSE_DETECTION)


@regular_only
async def test_follow_window_end_names_schedule_end(hass: HomeAssistant) -> None:
    await _setup(
        hass,
        make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW),
        binary_sensor__sched="off",
    )
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    assert _shown(hass)[0::2] == ("on", None)
    await _set(hass, SCHED, "off")
    assert _shown(hass) == ("off", STATE_IDLE, REASON_SCHEDULE_END)


@regular_only
async def test_wrapped_light_turning_itself_off_names_wrapped(
    hass: HomeAssistant, freezer
) -> None:
    """The outer light says wrapped, the wrapped light its own reason."""
    hass.states.async_set(INNER_OCC, "off")
    inner = make_light_entry(
        name="Inner", lights=[REAL], timeout=30, occupancy=INNER_OCC
    )
    await _nested(hass, "regular", inner=inner)
    await _set(hass, INNER_OCC, "on")
    await _set(hass, INNER_OCC, "off")
    assert _shown(hass, OUTER)[0::2] == ("on", None)

    await tick(hass, freezer, 31)
    assert _shown(hass, INNER) == ("off", STATE_IDLE, REASON_TIMER)
    assert _shown(hass, OUTER) == ("off", STATE_IDLE, REASON_WRAPPED)


@pytest.mark.allow_warning_log
async def test_rejected_turn_on_names_rejected(hass: HomeAssistant) -> None:
    await _setup(hass, make_light_entry())
    _MemberLight(hass, "turn_on", error=_OFFLINE)
    await _call(hass, "turn_on", VIRTUAL)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_REJECTED)


# ---------------------------------------------------------------------------
# From one off to the next
# ---------------------------------------------------------------------------


async def test_a_later_off_never_shows_the_earlier_reason(
    hass: HomeAssistant, freezer
) -> None:
    """A manual off reports off before its on-period ends, with no reason yet."""
    await _off_by_timer(hass, freezer)
    seen = _record(hass)
    await _light_up(hass)
    await _call(hass, "turn_off", VIRTUAL)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_VIRTUAL)
    assert {reason for _, _, reason in seen} == {None, REASON_VIRTUAL}
    assert ("off", STATE_ACTIVE, None) in seen


async def test_an_off_of_a_light_that_is_off_keeps_the_reason(
    hass: HomeAssistant, freezer
) -> None:
    """No on-period ended, so no turned_off was sent."""
    await _off_by_timer(hass, freezer)
    await _call(hass, "turn_off", VIRTUAL)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_TIMER)


async def test_null_through_the_off_warning(hass: HomeAssistant, freezer) -> None:
    """A stage that blinks the lights off has not turned the light off."""
    await add_real(hass, RealLight("real_1"))
    await setup_entries(
        hass,
        make_light_entry(
            effect_duration=10, effect_brightness=0, warn_duration=10, warn_brightness=9
        ),
    )
    for service in ("turn_on", "turn_off", "turn_on"):
        await _call(hass, service, VIRTUAL)

    await tick(hass, freezer, 61)
    assert _shown(hass) == ("on", STATE_EFFECT, None)
    await tick(hass, freezer, 10)
    assert _shown(hass) == ("on", STATE_WARN, None)
    await tick(hass, freezer, 10)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_TIMER)


@pytest.mark.allow_warning_log
async def test_on_period_that_no_turned_on_began(hass: HomeAssistant, freezer) -> None:
    """A real light left on after a failed off brings the light back on, which
    hides the reason, and its own end names a new one."""
    await _setup(
        hass,
        make_light_entry(occupancy=OCC, auto_on_brightness=40),
        binary_sensor__occ="off",
    )
    _MemberLight(hass, "turn_on", lit=(REAL,))
    await _set(hass, OCC, "on")
    await _set(hass, OCC, "off")
    seen = _record(hass)
    _MemberLight(hass, "turn_off", error=_OFFLINE)
    await tick(hass, freezer, 61)
    assert ("off", STATE_IDLE, REASON_TIMER) in seen
    assert _shown(hass) == ("on", STATE_ACTIVE, None)

    await _set(hass, REAL, "off")
    assert _shown(hass) == ("off", STATE_IDLE, REASON_PHYSICAL)


# ---------------------------------------------------------------------------
# Standby
# ---------------------------------------------------------------------------


@regular_only
@pytest.mark.parametrize("how", [REASON_VIRTUAL, REASON_PHYSICAL, REASON_SCHEDULE_END])
async def test_light_at_standby_that_is_turned_off(
    hass: HomeAssistant, freezer, how: str
) -> None:
    """Null at standby, also after a drop there; the off that ends it counts."""
    await add_real(hass, RealLight("real_1"))
    hass.states.async_set(OCC, "off")
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await setup_entries(hass, _porch(schedule_end_action=SCHEDULE_END_ACTION_TURN_OFF))
    await _call(hass, "turn_on", SCHEDULED)
    await tick(hass, freezer, 31)
    assert _shown(hass, SCHEDULED) == ("off", STATE_IDLE, REASON_TIMER)

    await _set(hass, SETTINGS_SCHEDULE, "on")
    assert _shown(hass, SCHEDULED) == ("on", STATE_STANDBY, None)
    await _set(hass, OCC, "on")
    await _set(hass, OCC, "off")
    await tick(hass, freezer, 31)
    assert _shown(hass, SCHEDULED) == ("on", STATE_STANDBY, None)

    if how == REASON_VIRTUAL:
        await _call(hass, "turn_off", SCHEDULED)
    elif how == REASON_PHYSICAL:
        await _call(hass, "turn_off", REAL)
    else:
        await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _shown(hass, SCHEDULED) == ("off", STATE_IDLE, how)


# ---------------------------------------------------------------------------
# A turn-on waiting for its selection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["cancelled", "turned_off"])
async def test_turn_on_that_ends_while_it_waits_shows_the_earlier_reason_again(
    hass: HomeAssistant, freezer, how: str
) -> None:
    """The light never came on, so that is still why it is off."""
    select = _SlowSelect(hass)
    select.release.set()
    hass.states.async_set(AMBIENT, "off")
    await setup_entries(hass, _selection_entry(timeout=60))
    await _call(hass, "turn_on", SELECTION)
    await tick(hass, freezer, 61)
    assert _shown(hass, SELECTION) == ("off", STATE_IDLE, REASON_TIMER)

    select.started.clear()
    select.release.clear()
    await _run_script(hass, 200)
    await asyncio.wait_for(select.started.wait(), 2)
    assert _shown(hass, SELECTION) == ("on", STATE_IDLE, None)

    if how == "cancelled":
        await _stop_script(hass)
    else:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": SELECTION}, blocking=True
        )
        await _drain(hass)
    assert _shown(hass, SELECTION) == ("off", STATE_IDLE, REASON_TIMER)
    select.release.set()
    await settle(hass)
    assert _shown(hass, SELECTION) == ("off", STATE_IDLE, REASON_TIMER)


# ---------------------------------------------------------------------------
# Restart and reload
# ---------------------------------------------------------------------------


async def test_restart_with_the_light_still_off_keeps_the_reason(
    hass: HomeAssistant, freezer
) -> None:
    """Also before Home Assistant has started, and at the next restart."""
    entry = await _off_by_timer(hass, freezer)
    for _ in range(2):
        await restart_entries(hass, entry, started=False)
        assert _shown(hass) == ("off", STATE_IDLE, REASON_TIMER)
        await finish_startup(hass)
        assert _shown(hass) == ("off", STATE_IDLE, REASON_TIMER)


async def test_reload_with_the_light_off_keeps_the_reason(
    hass: HomeAssistant, freezer
) -> None:
    entry = await _off_by_timer(hass, freezer)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_TIMER)


async def test_restart_with_the_light_on_and_then_one_that_finds_it_off(
    hass: HomeAssistant, freezer
) -> None:
    entry = await _off_by_timer(hass, freezer)
    await _light_up(hass)
    await restart_entries(hass, entry)
    assert _shown(hass) == ("on", STATE_ACTIVE, None)

    await _down(hass, entry)
    await _set(hass, REAL, "off")
    await restart_entries(hass, entry)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_STARTUP)


async def test_restart_finding_a_light_on_that_was_off(
    hass: HomeAssistant, freezer
) -> None:
    entry = await _off_by_timer(hass, freezer)
    await _down(hass, entry)
    await _set(hass, REAL, "on", brightness=120)
    await restart_entries(hass, entry)
    assert _shown(hass) == ("on", STATE_ACTIVE, None)
    await _set(hass, REAL, "off")
    assert _shown(hass) == ("off", STATE_IDLE, REASON_PHYSICAL)


@pytest.mark.parametrize("was_on", [True, False])
async def test_real_light_unreadable_at_a_restart_that_then_reports_off(
    hass: HomeAssistant, freezer, was_on: bool
) -> None:
    """A light that was on has no reason until the report proves it off."""
    entry = await _off_by_timer(hass, freezer)
    if was_on:
        await _light_up(hass)
    await _down(hass, entry)
    await _set(hass, REAL, "unavailable", restored=True)
    await restart_entries(hass, entry)
    assert _shown(hass) == ("off", STATE_IDLE, None if was_on else REASON_TIMER)

    await _set(hass, REAL, "off")
    assert _shown(hass) == (
        "off",
        STATE_IDLE,
        REASON_STARTUP if was_on else REASON_TIMER,
    )


@regular_only
@pytest.mark.parametrize(
    ("match", "saved", "reason"),
    [
        (None, {"schedule_window_start": MARKER}, REASON_SCHEDULE_END),
        (MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE, {}, REASON_STARTUP),
    ],
)
async def test_follow_mode_light_that_a_restart_turns_off(
    hass: HomeAssistant, match: str | None, saved: dict, reason: str
) -> None:
    """For a window that ended while Home Assistant was down, and to match the
    schedule: neither off goes through the usual end of an on-period."""
    mock_restore_cache(hass, [State(VIRTUAL, "on", saved)])
    hass.states.async_set(REAL, "on", {"brightness": 200})
    hass.states.async_set(SCHED, "off")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_FOLLOW,
            match_schedule_after_restart=match,
        ),
    )
    await settle(hass)
    assert _shown(hass) == ("off", STATE_IDLE, reason)


@pytest.mark.parametrize("saved", [{}, {"turned_off_by": 3}])
async def test_light_off_with_no_reason_saved_shows_null_until_the_next_off(
    hass: HomeAssistant, saved: dict
) -> None:
    """The first restart after the upgrade has nothing to restore."""
    hass.states.async_set(REAL, "off")
    mock_restore_cache(hass, [State(VIRTUAL, "off", saved)])
    await setup_entries(hass, make_light_entry())
    await settle(hass)
    assert _shown(hass) == ("off", STATE_IDLE, None)

    await _light_up(hass)
    await _call(hass, "turn_off", VIRTUAL)
    assert _shown(hass) == ("off", STATE_IDLE, REASON_VIRTUAL)
