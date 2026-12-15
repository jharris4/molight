"""The schedule_next_change attribute: the next_change of the light's schedule.

It is a copy, so it goes stale unless the light writes its state after every
report of the schedule, also one that changes nothing else about the light.
Every test reads the published state, so a missing write fails it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_OPERATOR,
    CONF_SCHEDULE_SOURCE,
    CONF_TIME_WINDOWS,
    CONF_TURN_OFF_TIMEOUT,
    DOMAIN,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_SCHEDULE,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_TURN_OFF,
    SCHEDULE_OPERATOR_ANY,
    STATE_ACTIVE,
    STATE_IDLE,
    STATE_SCHEDULED,
)
from tests.conftest import (
    finish_startup,
    make_light_entry,
    make_scheduled_light_entry,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import record_events
from tests.real_entities import RealLight, add_real, change_entity_id

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant

pytestmark = [pytest.mark.usefixtures("freezer"), pytest.mark.asyncio]

VIRTUAL = "light.matrix_light"
OUTER = "light.outer"
SCHED = "binary_sensor.sched"
OCC = "binary_sensor.occ"
ILLUM = "binary_sensor.illum"
KEEP_ON = "input_boolean.keep_on"
DAY = "binary_sensor.day"

START = "2026-07-02T16:42:00+00:00"
END = "2026-07-02T23:00:00+00:00"
NEXT_START = "2026-07-03T16:43:00+00:00"
MOVED = "2026-07-02T19:30:00+00:00"

GATES = [
    SCHEDULE_MODE_GATE_TURN_OFF,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_KEEP,
]
SCHEDULED_LIGHT = "scheduled_light"
every_kind = pytest.mark.parametrize(
    "kind", [SCHEDULE_MODE_FOLLOW, *GATES, "scheduled_light"]
)
every_gate = pytest.mark.parametrize("kind", [*GATES, "scheduled_light"])


def _light(
    kind: str,
    *,
    schedule: str = SCHED,
    occupancy: str | None = None,
    illuminance: str | None = None,
    **kwargs: Any,
) -> MockConfigEntry:
    """Build a Virtual Scheduled Light, or a Virtual Light in a schedule mode."""
    if kind == SCHEDULED_LIGHT:
        settings = {CONF_TURN_OFF_TIMEOUT: 600}
        if occupancy:
            settings[CONF_OCCUPANCY_SENSOR] = occupancy
        if illuminance:
            settings[CONF_ILLUMINANCE_SENSOR] = illuminance
        return make_scheduled_light_entry(
            name="Matrix Light", schedule=schedule, outside=settings, inside=settings
        )
    return make_light_entry(
        timeout=600,
        schedule=schedule,
        schedule_mode=kind,
        occupancy=occupancy,
        illuminance=illuminance,
        **kwargs,
    )


def _day(
    name: str = "Day", start: str = "08:00", end: str = "22:00"
) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: name,
            CONF_TIME_WINDOWS: [{"start": {"time": start}, "end": {"time": end}}],
        },
    )


def _next(hass: HomeAssistant, entity_id: str = VIRTUAL) -> str | None:
    return hass.states.get(entity_id).attributes["schedule_next_change"]


def _seen(hass: HomeAssistant) -> tuple[str, str, str | None]:
    state = hass.states.get(VIRTUAL)
    return state.state, state.attributes["molight_state"], _next(hass)


async def _report(
    hass: HomeAssistant, state: str, next_change: str | None, marker: str = START
) -> None:
    """Report the schedule, as its entity would."""
    attributes = {"next_change": next_change, "next_transition": "deprecated"}
    if state == "on":
        attributes["current_window_start"] = marker
    hass.states.async_set(SCHED, state, attributes)
    await settle(hass)


async def _set(hass: HomeAssistant, entity_id: str, state: str) -> None:
    hass.states.async_set(entity_id, state)
    await settle(hass)


async def _turn(hass: HomeAssistant, service: str, entity_id: str = VIRTUAL) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": entity_id}, blocking=True
    )
    await settle(hass)


async def _move_to(hass: HomeAssistant, freezer, when: str) -> None:
    instant = datetime.fromisoformat(when)
    freezer.move_to(instant)
    async_fire_time_changed(hass, instant)
    await settle(hass)


def _record_published(hass: HomeAssistant, entity_id: str) -> list[tuple]:
    """Collect what a light publishes from now on."""
    published: list[tuple] = []

    @callback
    def _record(event: Event) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] == entity_id and new.state in ("on", "off"):
            published.append(
                (
                    new.state,
                    new.attributes["molight_state"],
                    new.attributes["schedule_next_change"],
                )
            )

    hass.bus.async_listen(EVENT_STATE_CHANGED, _record)
    return published


async def test_follow_mode_before_during_and_after_a_window(
    hass: HomeAssistant,
) -> None:
    """Each boundary brings the next one, never ahead of what it did."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
    await setup_entries(hass, _light(SCHEDULE_MODE_FOLLOW))
    assert _seen(hass) == ("off", STATE_IDLE, START)

    published = _record_published(hass, VIRTUAL)
    await _report(hass, "on", END)
    assert _seen(hass) == ("on", STATE_SCHEDULED, END)
    assert ("off", STATE_IDLE, END) not in published

    published.clear()
    await _report(hass, "off", NEXT_START)
    assert _seen(hass) == ("off", STATE_IDLE, NEXT_START)
    assert all(state == "off" for state, _, _ in published)


async def test_follow_mode_turned_off_manually_inside_the_window(
    hass: HomeAssistant,
) -> None:
    """Off and idle either way: schedule_window_start tells the two offs apart."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "on", END)
    await setup_entries(hass, _light(SCHEDULE_MODE_FOLLOW))
    await settle(hass)
    assert _seen(hass) == ("on", STATE_SCHEDULED, END)

    await _turn(hass, "turn_off")
    assert _seen(hass) == ("off", STATE_IDLE, END)
    assert hass.states.get(VIRTUAL).attributes["schedule_window_start"] == START

    await _report(hass, "off", NEXT_START)
    assert _seen(hass) == ("off", STATE_IDLE, NEXT_START)
    assert hass.states.get(VIRTUAL).attributes["schedule_window_start"] is None


@every_kind
@pytest.mark.parametrize("lit", [True, False], ids=["lit", "unlit"])
@pytest.mark.parametrize("schedule", ["on", "off"])
async def test_next_change_moves_while_the_schedule_keeps_its_state(
    hass: HomeAssistant, kind: str, schedule: str, lit: bool
) -> None:
    """An attribute-only report moves it, and nothing else about the light."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, schedule, END)
    await setup_entries(hass, _light(kind))
    await _turn(hass, "turn_on" if lit else "turn_off")
    before = hass.states.get(VIRTUAL)
    assert before.state == ("on" if lit else "off")
    events = record_events(hass, "event.matrix_light_events")

    await _report(hass, schedule, MOVED)
    after = hass.states.get(VIRTUAL)
    assert after.attributes == {**before.attributes, "schedule_next_change": MOVED}
    assert after.state == before.state
    assert events == []


async def test_follow_window_ends_while_auto_off_is_held(hass: HomeAssistant) -> None:
    """The light stays on past the end, with the next start to report."""
    await add_real(hass, RealLight("real_1"))
    await _set(hass, KEEP_ON, "on")
    await _report(hass, "on", END)
    await setup_entries(hass, _light(SCHEDULE_MODE_FOLLOW, keep_on_entities=[KEEP_ON]))
    await settle(hass)
    assert _seen(hass) == ("on", STATE_SCHEDULED, END)

    await _report(hass, "off", NEXT_START)
    assert _seen(hass) == ("on", STATE_SCHEDULED, NEXT_START)

    await _set(hass, KEEP_ON, "off")
    assert _seen(hass) == ("off", STATE_IDLE, NEXT_START)


@every_kind
@pytest.mark.parametrize("outage", ["unavailable", "unknown"])
@pytest.mark.parametrize("lit", [True, False], ids=["lit", "unlit"])
@pytest.mark.parametrize("schedule", ["on", "off"])
async def test_schedule_goes_unavailable_and_comes_back(
    hass: HomeAssistant, kind: str, outage: str, schedule: str, lit: bool
) -> None:
    """Null through the outage, whatever the state still carries, then back."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, schedule, END)
    await setup_entries(hass, _light(kind))
    await _turn(hass, "turn_on" if lit else "turn_off")
    before = hass.states.get(VIRTUAL).state

    await _report(hass, outage, END)
    assert _next(hass) is None
    await _report(hass, schedule, END)
    assert _next(hass) == END
    assert hass.states.get(VIRTUAL).state == before


@every_gate
async def test_boundaries_of_an_off_light(hass: HomeAssistant, kind: str) -> None:
    """A window that starts with nobody there, and ends on the off light."""
    await add_real(hass, RealLight("real_1"))
    await _set(hass, OCC, "off")
    await _report(hass, "off", START)
    await setup_entries(hass, _light(kind, occupancy=OCC))
    assert _seen(hass) == ("off", STATE_IDLE, START)

    await _report(hass, "on", END)
    assert _seen(hass) == ("off", STATE_IDLE, END)
    await _report(hass, "off", NEXT_START)
    assert _seen(hass) == ("off", STATE_IDLE, NEXT_START)


@every_gate
async def test_window_starts_while_it_is_bright(hass: HomeAssistant, kind: str) -> None:
    """Somebody is there, but the bright room keeps the light off."""
    await add_real(hass, RealLight("real_1"))
    await _set(hass, OCC, "on")
    await _set(hass, ILLUM, "on")
    await _report(hass, "off", START)
    await setup_entries(hass, _light(kind, occupancy=OCC, illuminance=ILLUM))

    await _report(hass, "on", END)
    assert _seen(hass) == ("off", STATE_IDLE, END)


@every_gate
async def test_boundaries_of_a_lit_light(hass: HomeAssistant, kind: str) -> None:
    """A light on its timer reports both boundaries, whatever the end does to it."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
    await setup_entries(hass, _light(kind))
    await _turn(hass, "turn_on")
    assert _seen(hass) == ("on", STATE_ACTIVE, START)

    await _report(hass, "on", END)
    assert _seen(hass) == ("on", STATE_ACTIVE, END)
    await _report(hass, "off", NEXT_START)
    ended = kind == SCHEDULE_MODE_GATE_TURN_OFF
    assert hass.states.get(VIRTUAL).state == ("off" if ended else "on")
    assert _next(hass) == NEXT_START


@every_kind
@pytest.mark.parametrize("how", ["deleted", "entity disabled", "entry disabled"])
async def test_schedule_deleted_or_disabled(
    hass: HomeAssistant, freezer, kind: str, how: str
) -> None:
    """Null once the schedule is gone, with no wait for its grace to come back."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-07-02 05:00:00+00:00")
    await add_real(hass, RealLight("real_1"))
    day = _day()
    await setup_entries(hass, day, _light(kind, schedule=DAY))
    assert _next(hass) == "2026-07-02T08:00:00+00:00"

    registry = er.async_get(hass)
    if how == "deleted":
        registry.async_remove(DAY)
    elif how == "entity disabled":
        registry.async_update_entity(DAY, disabled_by=er.RegistryEntryDisabler.USER)
    else:
        await hass.config_entries.async_set_disabled_by(
            day.entry_id, ConfigEntryDisabler.USER
        )
    await settle(hass)
    assert _next(hass) is None


@every_kind
async def test_schedule_gets_a_new_entity_id(
    hass: HomeAssistant, freezer, kind: str
) -> None:
    """The light reads the schedule under its new entity ID, and goes on doing so."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-07-02 05:00:00+00:00")
    await add_real(hass, RealLight("real_1"))
    await setup_entries(hass, _day(), _light(kind, schedule=DAY))

    await change_entity_id(hass, DAY, "binary_sensor.daytime")
    assert hass.states.get(VIRTUAL).attributes["schedule_sensor"] == (
        "binary_sensor.daytime"
    )
    assert _next(hass) == "2026-07-02T08:00:00+00:00"
    await _move_to(hass, freezer, "2026-07-02 08:00:01+00:00")
    assert _next(hass) == "2026-07-02T22:00:00+00:00"


@every_kind
async def test_schedule_first_reports_after_startup(
    hass: HomeAssistant, kind: str
) -> None:
    """Null at first, and not the value from before the restart."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
    light = _light(kind)
    await setup_entries(hass, light)
    assert _next(hass) == START

    hass.states.async_remove(SCHED)
    await restart_entries(hass, light)
    assert _next(hass) is None
    await _report(hass, "off", NEXT_START)
    assert _next(hass) == NEXT_START


@every_kind
async def test_schedule_first_reports_during_startup(
    hass: HomeAssistant, kind: str
) -> None:
    """A schedule that loads after the light is read once Home Assistant started."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
    light = _light(kind)
    await setup_entries(hass, light)

    hass.states.async_remove(SCHED)
    await restart_entries(hass, light, started=False)
    assert _next(hass) is None
    await _report(hass, "off", NEXT_START)
    await finish_startup(hass)
    assert _next(hass) == NEXT_START


@pytest.mark.parametrize(
    ("at", "state", "before", "after"),
    [
        ("05:00", "off", "08:00:00+00:00", "08:00:00-04:00"),
        ("13:00", "on", "22:00:00+00:00", "22:00:00-04:00"),
    ],
    ids=["off", "on"],
)
@every_kind
async def test_combined_schedule_after_a_time_zone_change(
    hass: HomeAssistant,
    freezer,
    kind: str,
    at: str,
    state: str,
    before: str,
    after: str,
) -> None:
    """The combined schedule stays on, or off, while its next change moves."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(f"2026-07-02 {at}:00+00:00")
    await add_real(hass, RealLight("real_1"))
    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE,
            CONF_NAME: "Lit",
            CONF_SCHEDULE_INPUTS: [DAY],
            CONF_SCHEDULE_OPERATOR: SCHEDULE_OPERATOR_ANY,
        },
    )
    await setup_entries(
        hass, _day(), combined, _light(kind, schedule="binary_sensor.lit")
    )
    await settle(hass)
    assert hass.states.get("binary_sensor.lit").state == state
    assert _next(hass) == f"2026-07-02T{before}"

    await hass.config.async_update(time_zone="America/Toronto")
    await settle(hass)
    assert hass.states.get("binary_sensor.lit").state == state
    assert _next(hass) == f"2026-07-02T{after}"


async def test_null_without_a_schedule(hass: HomeAssistant) -> None:
    """Always present, also on a light that has no schedule."""
    await add_real(hass, RealLight("real_1"))
    await setup_entries(hass, make_light_entry())
    assert _next(hass) is None


@every_kind
async def test_null_for_a_binary_sensor_schedule(
    hass: HomeAssistant, kind: str
) -> None:
    """A schedule that mirrors a binary sensor cannot say when it changes."""
    await add_real(hass, RealLight("real_1"))
    await _set(hass, "binary_sensor.guests", "off")
    guests = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Guests Here",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: "binary_sensor.guests",
        },
    )
    await setup_entries(
        hass, guests, _light(kind, schedule="binary_sensor.guests_here")
    )
    assert _next(hass) is None
    await _set(hass, "binary_sensor.guests", "on")
    assert hass.states.get("binary_sensor.guests_here").state == "on"
    assert _next(hass) is None


@pytest.mark.parametrize("lit", [True, False], ids=["lit", "unlit"])
@pytest.mark.parametrize("outer_kind", ["regular", "scheduled_light"])
@every_kind
async def test_wrapped_by_another_virtual_light(
    hass: HomeAssistant, freezer, kind: str, outer_kind: str, lit: bool
) -> None:
    """The write is no physical change, restarts no timer and sends no event."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "on", END)
    if outer_kind == "regular":
        outer = make_light_entry(name="Outer", lights=[VIRTUAL], timeout=60)
    else:
        outer = make_scheduled_light_entry(name="Outer", lights=[VIRTUAL])
    await setup_entries(hass, _light(kind), outer)
    await _turn(hass, "turn_on" if lit else "turn_off", OUTER)
    # Past the time in which the write could pass for the outer command's echo.
    freezer.tick(timedelta(seconds=40))
    async_fire_time_changed(hass)
    await settle(hass)

    before = hass.states.get(OUTER)
    assert before.state == ("on" if lit else "off")
    assert (before.attributes["finishes_at"] is not None) is lit
    events = [
        record_events(hass, "event.matrix_light_events"),
        record_events(hass, "event.outer_events"),
    ]
    inner = _record_published(hass, VIRTUAL)
    await _report(hass, "on", MOVED)
    assert len(inner) == 1
    assert inner[0][2] == MOVED
    assert hass.states.get(OUTER) is before
    assert events == [[], []]

    if lit:
        freezer.tick(timedelta(seconds=21))
        async_fire_time_changed(hass)
        await settle(hass)
        assert hass.states.get(OUTER).state == "off"


async def test_wrapped_write_right_after_the_outer_command(
    hass: HomeAssistant,
) -> None:
    """Nor is it one while the outer light still waits for the echo."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "on", END)
    await setup_entries(
        hass,
        _light(SCHEDULE_MODE_GATE_KEEP),
        make_light_entry(name="Outer", lights=[VIRTUAL], timeout=60),
    )
    for service in ("turn_on", "turn_off"):
        await _turn(hass, service, OUTER)
        before = hass.states.get(OUTER)
        for next_change in (MOVED, END):
            await _report(hass, "on", next_change)
            assert _next(hass) == next_change
            assert hass.states.get(OUTER) is before
