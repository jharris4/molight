"""The schedule_state attribute: the on or off of the light's schedule.

A copy, like schedule_next_change, and written by the same write. Every test
reads the published state, so a missing write fails it.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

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
    CONF_NAME,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_SOURCE,
    DOMAIN,
    ENTITY_TYPE_SCHEDULE,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
    STATE_IDLE,
    STATE_OCCUPIED,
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
from tests.test_light_schedule_next_change import (
    DAY,
    END,
    GATES,
    NEXT_START,
    OCC,
    OUTER,
    SCHED,
    START,
    VIRTUAL,
    _day,
    _light,
    _move_to,
    _report,
    _set,
    _turn,
    every_gate,
    every_kind,
)

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant

pytestmark = [pytest.mark.usefixtures("freezer"), pytest.mark.asyncio]


def _schedule(hass: HomeAssistant, entity_id: str = VIRTUAL) -> str | None:
    return hass.states.get(entity_id).attributes["schedule_state"]


def _seen(hass: HomeAssistant) -> tuple[str, str, str | None]:
    state = hass.states.get(VIRTUAL)
    return state.state, state.attributes["molight_state"], _schedule(hass)


async def test_follow_mode_tells_the_two_offs_apart(hass: HomeAssistant) -> None:
    """A light turned off by hand inside its window is idle too, with it on."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
    await setup_entries(hass, _light(SCHEDULE_MODE_FOLLOW))
    assert _seen(hass) == ("off", STATE_IDLE, "off")

    await _report(hass, "on", END)
    assert _seen(hass) == ("on", STATE_SCHEDULED, "on")
    await _turn(hass, "turn_off")
    assert _seen(hass) == ("off", STATE_IDLE, "on")

    await _report(hass, "off", NEXT_START)
    assert _seen(hass) == ("off", STATE_IDLE, "off")


@pytest.mark.parametrize("kind", GATES)
async def test_gate_shows_whether_occupancy_can_turn_the_light_on(
    hass: HomeAssistant, kind: str
) -> None:
    """The same visit is blocked while it is off, and lights the room while on."""
    await add_real(hass, RealLight("real_1"))
    await _set(hass, OCC, "off")
    await _report(hass, "off", START)
    await setup_entries(hass, _light(kind, occupancy=OCC))
    await _set(hass, OCC, "on")
    assert _seen(hass) == ("off", STATE_IDLE, "off")

    await _set(hass, OCC, "off")
    await _report(hass, "on", END)
    assert _seen(hass) == ("off", STATE_IDLE, "on")
    await _set(hass, OCC, "on")
    assert _seen(hass) == ("on", STATE_OCCUPIED, "on")


@every_kind
async def test_never_published_ahead_of_the_reaction(
    hass: HomeAssistant, kind: str
) -> None:
    """Each boundary is published once the light is done with it, and not before."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
    await setup_entries(hass, _light(kind))
    published: list[tuple[str, str | None]] = []

    @callback
    def _record(event: Event) -> None:
        new = event.data["new_state"]
        if event.data["entity_id"] == VIRTUAL and new.state in ("on", "off"):
            published.append((new.state, new.attributes["schedule_state"]))

    hass.bus.async_listen(EVENT_STATE_CHANGED, _record)
    lit = "on" if kind == SCHEDULE_MODE_FOLLOW else "off"
    await _report(hass, "on", END)
    assert set(published) == {(lit, "on")}
    published.clear()
    await _report(hass, "off", NEXT_START)
    assert set(published) == {("off", "off")}


@every_kind
@pytest.mark.parametrize("outage", ["unavailable", "unknown"])
@pytest.mark.parametrize("lit", [True, False], ids=["lit", "unlit"])
@pytest.mark.parametrize("schedule", ["on", "off"])
async def test_schedule_goes_unavailable_and_comes_back(
    hass: HomeAssistant, kind: str, outage: str, schedule: str, lit: bool
) -> None:
    """Null through the outage, then back."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, schedule, END)
    await setup_entries(hass, _light(kind))
    await _turn(hass, "turn_on" if lit else "turn_off")
    assert _schedule(hass) == schedule

    await _report(hass, outage, None)
    assert _schedule(hass) is None
    await _report(hass, schedule, END)
    assert _schedule(hass) == schedule


@every_kind
@pytest.mark.parametrize("how", ["deleted", "entity disabled", "entry disabled"])
async def test_schedule_deleted_or_disabled(
    hass: HomeAssistant, freezer, kind: str, how: str
) -> None:
    """Null once the schedule is gone."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-07-02 05:00:00+00:00")
    await add_real(hass, RealLight("real_1"))
    day = _day()
    await setup_entries(hass, day, _light(kind, schedule=DAY))
    assert _schedule(hass) == "off"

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
    assert _schedule(hass) is None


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
    assert _schedule(hass) == "off"
    await _move_to(hass, freezer, "2026-07-02 08:00:01+00:00")
    assert _schedule(hass) == "on"


@every_kind
@pytest.mark.parametrize("started", [True, False], ids=["running", "starting"])
async def test_not_restored(hass: HomeAssistant, kind: str, started: bool) -> None:
    """A restart shows null until the schedule reports, not the value saved."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "on", END)
    light = _light(kind)
    await setup_entries(hass, light)
    assert _schedule(hass) == "on"

    hass.states.async_remove(SCHED)
    await restart_entries(hass, light, started=started)
    assert _schedule(hass) is None
    await _report(hass, "off", NEXT_START)
    if not started:
        await finish_startup(hass)
    assert _schedule(hass) == "off"


async def test_null_without_a_schedule(hass: HomeAssistant) -> None:
    """Always present, also on a light that has no schedule."""
    await add_real(hass, RealLight("real_1"))
    await setup_entries(hass, make_light_entry())
    assert _schedule(hass) is None


@every_kind
async def test_binary_sensor_schedule(hass: HomeAssistant, kind: str) -> None:
    """Such a schedule has no next change, but it does have a state."""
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
    assert _schedule(hass) == "off"
    await _set(hass, "binary_sensor.guests", "on")
    assert _schedule(hass) == "on"


@pytest.mark.parametrize("lit", [True, False], ids=["lit", "unlit"])
@pytest.mark.parametrize("outer_kind", ["regular", "scheduled_light"])
@every_gate
async def test_wrapped_by_another_virtual_light(
    hass: HomeAssistant, freezer, kind: str, outer_kind: str, lit: bool
) -> None:
    """A boundary that leaves the light alone leaves the wrapping light alone."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "off", START)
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
    events = [
        record_events(hass, "event.matrix_light_events"),
        record_events(hass, "event.outer_events"),
    ]
    await _report(hass, "on", END)
    assert _schedule(hass) == "on"
    assert hass.states.get(OUTER) is before
    assert events == [[], []]


async def test_outer_light_shows_its_own_schedule(hass: HomeAssistant) -> None:
    """A wrapping light does not take over the state of the inner schedule."""
    await add_real(hass, RealLight("real_1"))
    await _report(hass, "on", END)
    await setup_entries(
        hass,
        _light(SCHEDULE_MODE_GATE_KEEP),
        make_light_entry(name="Outer", lights=[VIRTUAL]),
    )
    assert _schedule(hass) == "on"
    assert _schedule(hass, OUTER) is None
