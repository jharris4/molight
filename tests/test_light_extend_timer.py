"""The extend_timer action: add time to the running turn-off timer.

With no timer running, the light stays on at least that long from now. The
new end stands for the rest of the on-period: no timer that starts later
finishes before it. Every test reads the published state, so an end that is
set or dropped with no state write fails it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import voluptuous as vol
from homeassistant.const import ATTR_RESTORED, EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_WARN_DURATION,
    DOMAIN,
    ENTITY_TYPE_OCCUPANCY,
    ILLUMINANCE_MODE_CONTROL,
    ILLUMINANCE_MODE_GATE_ONLY,
    MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_TURN_OFF,
    STATE_ACTIVE,
    STATE_COUNTDOWN,
    STATE_EFFECT,
    STATE_IDLE,
    STATE_OCCUPIED,
    STATE_SCHEDULED,
    STATE_STANDBY,
    STATE_WARN,
)
from tests.conftest import (
    crash_entries,
    finish_startup,
    light_targets,
    make_light_entry,
    make_scheduled_light_entry,
    record_service_calls,
    restart_entries,
    settle,
    setup_entries,
)

OCC = "binary_sensor.occ"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
SETTINGS_SCHEDULE = "binary_sensor.settings_schedule"
KEEP_ON = "input_boolean.keep_on"
SWITCH = "switch.matrix_light_auto_off"
TRIGGER = "input_boolean.off_now"
REAL = "light.real_1"
REAL2 = "light.real_2"
VIRTUAL = "light.matrix_light"
SCHEDULED = "light.scheduled_light"
EVENTS = "event.matrix_light_events"
MARKER = "2026-07-02T21:00:00+00:00"

# The light's timeout, its warn stage, and what one call adds here.
TIMEOUT = 60
WARN = 15
ADDED = 1800
FRESH = TIMEOUT + WARN

pytestmark = pytest.mark.usefixtures("freezer")
both_light_types = pytest.mark.usefixtures("virtual_light_behavior_variant")


def _now(hass: HomeAssistant, entity_id: str = VIRTUAL) -> tuple[str, float | None]:
    """The machine state, and the seconds left until finishes_at."""
    attributes = hass.states.get(entity_id).attributes
    raw = attributes["finishes_at"]
    left = None
    if raw is not None:
        left = (datetime.fromisoformat(raw) - datetime.now(UTC)).total_seconds()
    return attributes["molight_state"], left


def _until(hass: HomeAssistant, entity_id: str = VIRTUAL) -> float | None:
    """The seconds left until extended_until."""
    raw = hass.states.get(entity_id).attributes["extended_until"]
    if raw is None:
        return None
    return (datetime.fromisoformat(raw) - datetime.now(UTC)).total_seconds()


async def _tick(hass: HomeAssistant, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await settle(hass)


async def _set(hass: HomeAssistant, entity_id: str, state: str, **attributes) -> None:
    hass.states.async_set(entity_id, state, attributes)
    await settle(hass)


async def _turn_on(hass: HomeAssistant, entity_id: str = VIRTUAL, **data) -> None:
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": entity_id, **data}, blocking=True
    )
    await _set(hass, REAL, "on", brightness=data.get("brightness", 200))


async def _turn_off(hass: HomeAssistant, entity_id: str = VIRTUAL) -> None:
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await _set(hass, REAL, "off")


async def _extend(
    hass: HomeAssistant, entity_id: str = VIRTUAL, duration=ADDED
) -> None:
    await hass.services.async_call(
        DOMAIN,
        "extend_timer",
        {"entity_id": entity_id, "duration": duration},
        blocking=True,
    )
    await settle(hass)


async def _lit_and_extended(hass: HomeAssistant, entity_id: str = VIRTUAL) -> None:
    """Turn the light on and extend its fresh timer."""
    await _turn_on(hass, entity_id)
    await _extend(hass, entity_id)


async def _assert_next_on_period_is_normal(
    hass: HomeAssistant, entity_id: str = VIRTUAL, left: int = FRESH
) -> None:
    """The light is off, and nothing of the extended end is left over."""
    assert _now(hass, entity_id) == (STATE_IDLE, None)
    assert _until(hass, entity_id) is None
    await _turn_on(hass, entity_id)
    assert _now(hass, entity_id) == (STATE_ACTIVE, left)
    assert _until(hass, entity_id) is None


# ---------------------------------------------------------------------------
# What a call does
# ---------------------------------------------------------------------------


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("state", [STATE_ACTIVE, STATE_COUNTDOWN])
async def test_adds_exactly_the_duration(
    hass: HomeAssistant, freezer, state: str
) -> None:
    """Each call moves the end by its duration, whenever it is made."""
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, effect_duration=10, warn_duration=WARN)
    )
    if state == STATE_ACTIVE:
        await _turn_on(hass)
    else:
        await _set(hass, OCC, "on")
        await _set(hass, REAL, "on", brightness=200)
        await _set(hass, OCC, "off")
    assert _now(hass) == (state, 85)
    end = datetime.fromisoformat(hass.states.get(VIRTUAL).attributes["finishes_at"])

    calls = record_service_calls(hass)
    for added in (timedelta(minutes=30), timedelta(seconds=1), timedelta(hours=24)):
        await _tick(hass, freezer, 7.3)
        await _extend(hass, duration={"seconds": added.total_seconds()})
        end += added
        attributes = hass.states.get(VIRTUAL).attributes
        assert attributes["finishes_at"] == end.isoformat()
        # The same end, without the effect and warn stages.
        before_stages = end - timedelta(seconds=10 + WARN)
        assert attributes["extended_until"] == before_stages.isoformat()
        assert attributes["molight_state"] == state
    # The real lights are left alone.
    assert light_targets(calls, "turn_on") == light_targets(calls, "turn_off") == []


@both_light_types
@pytest.mark.asyncio
async def test_runs_the_warning_and_turns_off_at_the_new_end(
    hass: HomeAssistant, freezer
) -> None:
    """The timer fires at the extended end, and the usual stages follow it."""
    await setup_entries(hass, make_light_entry(effect_duration=10, warn_duration=WARN))
    await _lit_and_extended(hass)

    await _tick(hass, freezer, TIMEOUT + ADDED - 1)
    assert _now(hass) == (STATE_ACTIVE, 1 + 25)
    await _tick(hass, freezer, 1)
    assert _now(hass) == (STATE_EFFECT, 25)
    await _tick(hass, freezer, 10)
    assert _now(hass) == (STATE_WARN, WARN)
    await _tick(hass, freezer, WARN)
    await _assert_next_on_period_is_normal(hass, left=TIMEOUT + 25)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("stage", [STATE_EFFECT, STATE_WARN])
async def test_cancels_a_warning(hass: HomeAssistant, freezer, stage: str) -> None:
    """The look is restored, and the timer runs for the duration from now."""
    await setup_entries(
        hass,
        make_light_entry(
            effect_duration=10, effect_brightness=10, warn_duration=WARN, timeout=60
        ),
    )
    await _turn_on(hass)
    await _tick(hass, freezer, TIMEOUT)
    if stage == STATE_WARN:
        await _tick(hass, freezer, 10)
    await _tick(hass, freezer, 3)
    assert _now(hass)[0] == stage

    calls = record_service_calls(hass)
    published = []

    @callback
    def _record(event: Event) -> None:
        if event.data["entity_id"] == VIRTUAL:
            published.append(_now(hass))

    stop = hass.bus.async_listen(EVENT_STATE_CHANGED, _record)
    await _extend(hass)
    stop()

    # No write on the way showed the stage's own end.
    assert set(published) == {(STATE_ACTIVE, ADDED + 25)}
    attributes = hass.states.get(VIRTUAL).attributes
    assert attributes["warning_active"] is False
    sent = [c["service_data"] for c in calls if c["service"] == "turn_on"]
    assert [(c["entity_id"], c["brightness"]) for c in sent] == [([REAL], 200)]
    event = hass.states.get(EVENTS).attributes
    assert (event["event_type"], event["stage"]) == ("off_warning", "cancelled")

    await _tick(hass, freezer, ADDED)
    assert _now(hass) == (STATE_EFFECT, 25)


@both_light_types
@pytest.mark.asyncio
async def test_does_nothing_while_off(hass: HomeAssistant) -> None:
    """It never turns a light on, nor affects the next on-period."""
    await setup_entries(hass, make_light_entry(warn_duration=WARN))
    calls = record_service_calls(hass)
    await _extend(hass)
    assert light_targets(calls, "turn_on") == []
    await _assert_next_on_period_is_normal(hass)


@both_light_types
@pytest.mark.asyncio
async def test_keeps_an_occupied_light_on_at_least_the_duration(
    hass: HomeAssistant, freezer
) -> None:
    """No timer runs yet: the one that starts later finishes no earlier."""
    hass.states.async_set(OCC, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, warn_duration=WARN))
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)

    calls = record_service_calls(hass)
    await _extend(hass)
    assert _now(hass) == (STATE_OCCUPIED, None)
    assert _until(hass) == ADDED
    assert light_targets(calls, "turn_on") == light_targets(calls, "turn_off") == []

    await _tick(hass, freezer, 100)
    await _set(hass, OCC, "off", latest_occupied_time=datetime.now(UTC).isoformat())
    assert _now(hass) == (STATE_COUNTDOWN, ADDED - 100 + WARN)
    await _tick(hass, freezer, ADDED - 100)
    assert _now(hass) == (STATE_WARN, WARN)
    assert _until(hass) is None
    await _tick(hass, freezer, WARN)
    await _assert_next_on_period_is_normal(hass)


@both_light_types
@pytest.mark.asyncio
async def test_a_normal_end_after_the_extended_one_stands(
    hass: HomeAssistant, freezer
) -> None:
    """The extended end is a floor: a room left late gets its usual timeout."""
    hass.states.async_set(OCC, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, warn_duration=WARN))
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)
    await _extend(hass)

    await _tick(hass, freezer, ADDED - 20)
    await _set(hass, OCC, "off", latest_occupied_time=datetime.now(UTC).isoformat())
    assert _now(hass) == (STATE_COUNTDOWN, FRESH)


@both_light_types
@pytest.mark.asyncio
async def test_a_second_call_while_occupied_adds(hass: HomeAssistant, freezer) -> None:
    """To the end still ahead, or to now once that end has passed."""
    hass.states.async_set(OCC, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, warn_duration=WARN))
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)
    await _extend(hass)
    await _tick(hass, freezer, 7.3)
    await _extend(hass, duration=600)
    assert _now(hass) == (STATE_OCCUPIED, None)
    assert _until(hass) == pytest.approx(ADDED + 600 - 7.3)

    await _tick(hass, freezer, ADDED + 600)
    await _set(hass, REAL, "on", brightness=150)
    assert _now(hass) == (STATE_OCCUPIED, None)
    assert _until(hass) is None
    await _extend(hass)
    assert _until(hass) == ADDED
    await _set(hass, OCC, "off", latest_occupied_time=datetime.now(UTC).isoformat())
    assert _now(hass) == (STATE_COUNTDOWN, ADDED + WARN)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("hold", ["switch", "keep_on"])
@pytest.mark.parametrize("occupied", [False, True])
async def test_counts_from_the_call_while_auto_off_is_held(
    hass: HomeAssistant, freezer, hold: str, occupied: bool
) -> None:
    """A held light has no timer: the one its release starts finishes no earlier."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(KEEP_ON, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, keep_on_entities=[KEEP_ON], warn_duration=WARN),
    )

    async def _hold(held: bool) -> None:
        if hold == "keep_on":
            await _set(hass, KEEP_ON, "on" if held else "off")
            return
        await hass.services.async_call(
            "switch",
            "turn_off" if held else "turn_on",
            {"entity_id": SWITCH},
            blocking=True,
        )
        await settle(hass)

    await _turn_on(hass)
    if occupied:
        await _set(hass, OCC, "on")
    await _hold(True)
    await _extend(hass)
    assert _now(hass) == (STATE_OCCUPIED if occupied else STATE_ACTIVE, None)
    assert _until(hass) == ADDED

    await _tick(hass, freezer, 100)
    if occupied:
        await _set(hass, OCC, "off", latest_occupied_time=datetime.now(UTC).isoformat())
        assert _now(hass) == (STATE_COUNTDOWN, None)
    await _hold(False)
    assert _now(hass) == (STATE_ACTIVE, ADDED - 100 + WARN)

    # Released after the end has passed, the light gets a normal timer.
    await _hold(True)
    await _tick(hass, freezer, ADDED)
    await _hold(False)
    assert _now(hass) == (STATE_ACTIVE, FRESH)
    assert _until(hass) is None


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("occupied", [False, True])
async def test_does_nothing_with_a_blank_timeout(
    hass: HomeAssistant, occupied: bool
) -> None:
    """A light that stays on until it is turned off has no timer."""
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass, make_light_entry(timeout=None, occupancy=OCC, warn_duration=WARN)
    )
    await _turn_on(hass)
    if occupied:
        await _set(hass, OCC, "on")
    await _extend(hass)
    assert _now(hass) == (STATE_OCCUPIED if occupied else STATE_ACTIVE, None)
    assert _until(hass) is None
    await _set(hass, OCC, "off")
    assert _now(hass) == (STATE_ACTIVE, None)


@both_light_types
@pytest.mark.asyncio
async def test_extends_a_false_detection_timer_under_a_blank_timeout(
    hass: HomeAssistant,
) -> None:
    """The one timer that does run there. A restart leaves the light on, as ever."""
    hass.states.async_set(OCC, "off")
    entry = make_light_entry(
        timeout=None, occupancy=OCC, false_off_delay=5, warn_duration=WARN
    )
    await setup_entries(hass, entry)
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)
    await _set(hass, OCC, "off", last_clear_false_detection=True)
    assert _now(hass) == (STATE_COUNTDOWN, 5 + WARN)
    await _extend(hass)
    assert _now(hass) == (STATE_COUNTDOWN, 5 + ADDED + WARN)

    await restart_entries(hass, entry)
    await settle(hass)
    assert _now(hass) == (STATE_ACTIVE, None)


@pytest.mark.asyncio
async def test_does_nothing_in_a_follow_window(hass: HomeAssistant) -> None:
    """The window ends the light, not a timer."""
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    assert _now(hass) == (STATE_SCHEDULED, None)
    await _extend(hass)
    assert _now(hass) == (STATE_SCHEDULED, None)
    assert _until(hass) is None


@pytest.mark.asyncio
async def test_does_nothing_at_standby(hass: HomeAssistant) -> None:
    """Standby runs no timer; raised from it, the light gets a normal one."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            inside={CONF_TURN_OFF_TIMEOUT: TIMEOUT, CONF_STANDBY_BRIGHTNESS: 20}
        ),
    )
    await _extend(hass, SCHEDULED)
    assert _now(hass, SCHEDULED) == (STATE_STANDBY, None)
    assert _until(hass, SCHEDULED) is None
    await _turn_on(hass, SCHEDULED)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, TIMEOUT)


@pytest.mark.asyncio
async def test_drops_to_standby_at_the_new_end(hass: HomeAssistant, freezer) -> None:
    """The extended end is used up there: the next raise is a normal one."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            inside={CONF_TURN_OFF_TIMEOUT: TIMEOUT, CONF_STANDBY_BRIGHTNESS: 20}
        ),
    )
    await _lit_and_extended(hass, SCHEDULED)
    await _tick(hass, freezer, TIMEOUT + ADDED)
    assert _now(hass, SCHEDULED) == (STATE_STANDBY, None)
    await _turn_on(hass, SCHEDULED)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, TIMEOUT)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data",
    [
        {"duration": 0},
        {"duration": {"minutes": 0}},
        {"duration": {"milliseconds": 999}},
        {"duration": {"hours": 24, "seconds": 1}},
        {"duration": -60},
        {"duration": "soon"},
        {},
    ],
    ids=str,
)
async def test_refuses_a_bad_duration(hass: HomeAssistant, data: dict) -> None:
    """From 1 second to 24 hours, and required."""
    await setup_entries(hass, make_light_entry())
    await _turn_on(hass)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "extend_timer", {"entity_id": VIRTUAL, **data}, blocking=True
        )
    assert _now(hass) == (STATE_ACTIVE, TIMEOUT)


@pytest.mark.asyncio
async def test_exists_without_a_light(hass: HomeAssistant) -> None:
    """The action is there while no virtual light is loaded."""
    hass.states.async_set("binary_sensor.pir", "off")
    await setup_entries(
        hass,
        MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
                CONF_NAME: "Motion",
                CONF_OCCUPANCY_SOURCE: "binary_sensor.pir",
                CONF_OCCUPANCY_TIMEOUT: 30,
            },
        ),
    )
    assert hass.services.has_service(DOMAIN, "extend_timer")


# ---------------------------------------------------------------------------
# No later timer of the on-period finishes before the extended end
# ---------------------------------------------------------------------------


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("activity", ["turn_on", "dim", "recolor", "occupancy", "hold"])
async def test_later_timers_finish_no_earlier(
    hass: HomeAssistant, freezer, activity: str
) -> None:
    """Activity gives the later of the normal end and the extended one."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(KEEP_ON, "off")
    hass.states.async_set(
        REAL, "off", {"supported_color_modes": ["hs"], "color_mode": None}
    )
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, keep_on_entities=[KEEP_ON], warn_duration=WARN),
    )
    look = {
        "brightness": 200,
        "supported_color_modes": ["hs"],
        "color_mode": "hs",
        "hs_color": (30.0, 80.0),
    }
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await _set(hass, REAL, "on", **look)
    await _extend(hass)

    async def _act() -> str:
        if activity == "turn_on":
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
            )
        elif activity == "dim":
            look["brightness"] -= 60
            await _set(hass, REAL, "on", **look)
        elif activity == "recolor":
            look["hs_color"] = (look["hs_color"][0] + 60, 80.0)
            await _set(hass, REAL, "on", **look)
        elif activity == "occupancy":
            await _set(hass, OCC, "on")
            assert _now(hass) == (STATE_OCCUPIED, None)
            await _set(
                hass, OCC, "off", latest_occupied_time=datetime.now(UTC).isoformat()
            )
            return STATE_COUNTDOWN
        else:
            await _set(hass, KEEP_ON, "on")
            assert _now(hass) == (STATE_ACTIVE, None)
            await _set(hass, KEEP_ON, "off")
        return STATE_ACTIVE

    await _tick(hass, freezer, 100)
    state = await _act()
    assert _now(hass) == (state, FRESH + ADDED - 100)

    # 20 seconds before the extended end, a normal timer finishes later.
    await _tick(hass, freezer, TIMEOUT + ADDED - 100 - 20)
    assert _now(hass) == (state, 20 + WARN)
    state = await _act()
    assert _now(hass) == (state, FRESH)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("first_visit_false", [True, False])
async def test_a_false_detection_does_not_cut_it_short(
    hass: HomeAssistant, freezer, first_visit_false: bool
) -> None:
    """Neither the one whose short timer runs, nor a visit judged false later.

    A person made the on-period theirs: even just before the extended end, a
    false visit leaves the usual timeout.
    """
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, false_off_delay=5, warn_duration=WARN)
    )
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)
    await _set(hass, OCC, "off", last_clear_false_detection=first_visit_false)
    timer = 5 if first_visit_false else TIMEOUT
    assert _now(hass) == (STATE_COUNTDOWN, timer + WARN)
    await _extend(hass)
    assert _now(hass) == (STATE_COUNTDOWN, timer + ADDED + WARN)
    for wait in (100, timer + ADDED - 100 - 20):
        await _tick(hass, freezer, wait)
        _, left = _now(hass)
        await _set(hass, OCC, "on")
        await _set(hass, OCC, "off", last_clear_false_detection=True)
        assert _now(hass) == (STATE_COUNTDOWN, max(left, FRESH))


@both_light_types
@pytest.mark.asyncio
async def test_a_call_in_an_occupied_room_makes_the_visit_a_persons(
    hass: HomeAssistant,
) -> None:
    """The visit that lit the light, judged false later, gets no short timer."""
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, false_off_delay=5, warn_duration=WARN)
    )
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)
    await _extend(hass)
    await _set(hass, OCC, "off", last_clear_false_detection=True)
    assert _now(hass) == (STATE_COUNTDOWN, ADDED + WARN)


@both_light_types
@pytest.mark.asyncio
async def test_the_off_after_a_false_detection_is_the_timers(
    hass: HomeAssistant, freezer
) -> None:
    """turned_off names the timer, as a person chose this end."""
    hass.states.async_set(OCC, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, false_off_delay=5))
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=200)
    await _set(hass, OCC, "off", last_clear_false_detection=True)
    await _extend(hass)
    await _tick(hass, freezer, 5 + ADDED)
    assert _now(hass) == (STATE_IDLE, None)
    assert hass.states.get(VIRTUAL).attributes["turned_off_by"] == "timer"


@both_light_types
@pytest.mark.asyncio
async def test_used_up_when_the_timer_finishes(hass: HomeAssistant, freezer) -> None:
    """A re-trigger during the warning gets a normal timer.

    Also when the system clock was set back, so the end still lies ahead.
    """
    await setup_entries(hass, make_light_entry(warn_duration=WARN))
    await _lit_and_extended(hass)
    async_fire_time_changed(
        hass, datetime.now(UTC) + timedelta(seconds=TIMEOUT + ADDED)
    )
    await settle(hass)
    assert _now(hass) == (STATE_WARN, WARN)
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


# ---------------------------------------------------------------------------
# What still turns it off, and forgets the extended end
# ---------------------------------------------------------------------------


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("off", ["virtual", "physical", "dimmed_out", "trigger"])
async def test_a_manual_off_forgets_it(hass: HomeAssistant, freezer, off: str) -> None:
    """Off now, and the next on-period gets its normal timeout."""
    hass.states.async_set(TRIGGER, "off")
    await setup_entries(
        hass,
        make_light_entry(
            warn_duration=WARN,
            turn_off_triggers=[{"trigger": "state", "entity_id": TRIGGER, "to": "on"}],
        ),
    )
    # Lit physically, so that no reply to a command is still awaited.
    await _set(hass, REAL, "on", brightness=200)
    await _extend(hass)
    await _tick(hass, freezer, 20)
    if off == "virtual":
        await _turn_off(hass)
    elif off == "physical":
        await _set(hass, REAL, "off")
    elif off == "dimmed_out":
        await _set(hass, REAL, "on", brightness=0)
    else:
        await _set(hass, TRIGGER, "on")
    await _tick(hass, freezer, 20)
    await _assert_next_on_period_is_normal(hass)


@both_light_types
@pytest.mark.asyncio
async def test_a_manual_off_forgets_an_end_set_in_an_occupied_room(
    hass: HomeAssistant,
) -> None:
    """Turned off and on again, the light has its normal timer."""
    hass.states.async_set(OCC, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, warn_duration=WARN))
    await _turn_on(hass)
    await _set(hass, OCC, "on")
    await _extend(hass)
    await _turn_off(hass)
    await _set(hass, OCC, "off")
    await _assert_next_on_period_is_normal(hass)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [SCHEDULE_MODE_FOLLOW, SCHEDULE_MODE_GATE_TURN_OFF])
async def test_a_schedule_window_end_forgets_it(hass: HomeAssistant, mode: str) -> None:
    """A follow or Gate and turn off window that ends turns the light off."""
    hass.states.async_set(SCHED, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=mode, warn_duration=WARN)
    )
    await _lit_and_extended(hass)
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    await _set(hass, SCHED, "off")
    await _assert_next_on_period_is_normal(hass)


@pytest.mark.asyncio
async def test_a_turn_off_schedule_end_forgets_it(hass: HomeAssistant) -> None:
    """At schedule end set to Turn off turns a Virtual Scheduled Light off."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await setup_entries(
        hass,
        make_scheduled_light_entry(schedule_end_action=SCHEDULE_END_ACTION_TURN_OFF),
    )
    await _lit_and_extended(hass, SCHEDULED)
    await _set(hass, SETTINGS_SCHEDULE, "off")
    await _assert_next_on_period_is_normal(hass, SCHEDULED, TIMEOUT)


@pytest.mark.asyncio
@pytest.mark.parametrize("light", ["regular", "scheduled"])
@pytest.mark.parametrize("room", ["none", "left_long_ago"])
async def test_switch_state_keeps_the_later_end(
    hass: HomeAssistant, freezer, light: str, room: str
) -> None:
    """Switch state: the later of the new settings' end and the extended one.

    Also when the room was left so long ago that the light is due off.
    """
    hass.states.async_set(OCC, "off")
    if light == "regular":
        schedule, entity_id = SCHED, VIRTUAL
        entry = make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_SWITCH,
            occupancy=OCC if room == "left_long_ago" else None,
            warn_duration=WARN,
        )
    else:
        schedule, entity_id = SETTINGS_SCHEDULE, SCHEDULED
        settings = {CONF_TURN_OFF_TIMEOUT: TIMEOUT, CONF_WARN_DURATION: WARN}
        if room == "left_long_ago":
            settings[CONF_OCCUPANCY_SENSOR] = OCC
        entry = make_scheduled_light_entry(
            schedule_end_action=SCHEDULE_END_ACTION_SWITCH,
            inside={CONF_TURN_OFF_TIMEOUT: 600},
            outside=settings,
        )
    hass.states.async_set(schedule, "on")
    await setup_entries(hass, entry)
    await _turn_on(hass, entity_id)
    await _extend(hass, entity_id)
    timer = TIMEOUT if light == "regular" else 600

    async def _switch() -> tuple[str, float | None]:
        await _set(hass, schedule, "on")
        await _set(
            hass,
            OCC,
            "off",
            latest_occupied_time=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        )
        await _set(hass, schedule, "off")
        return _now(hass, entity_id)

    await _tick(hass, freezer, 100)
    state = STATE_ACTIVE if room == "none" else STATE_COUNTDOWN
    assert await _switch() == (state, timer + ADDED - 100 + WARN)

    await _tick(hass, freezer, timer + ADDED - 100 - 20)
    assert await _switch() == (state, FRESH if room == "none" else 20 + WARN)


@pytest.mark.asyncio
async def test_switch_state_after_the_extended_end_warns_at_once(
    hass: HomeAssistant, freezer
) -> None:
    """An extended end that presence outlasted no longer delays a due off."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(SCHED, "on")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_SWITCH,
            occupancy=OCC,
            warn_duration=WARN,
        ),
    )
    await _lit_and_extended(hass)
    await _set(hass, OCC, "on")
    await _tick(hass, freezer, TIMEOUT + ADDED + 100)
    now = datetime.now(UTC)
    await _set(hass, OCC, "off", latest_occupied_time=now.isoformat())
    assert _now(hass) == (STATE_COUNTDOWN, FRESH)
    left_at = now - timedelta(hours=1)
    await _set(hass, OCC, "off", latest_occupied_time=left_at.isoformat())
    await _set(hass, SCHED, "off")
    assert _now(hass) == (STATE_WARN, WARN)


@both_light_types
@pytest.mark.asyncio
async def test_bright_turns_it_off_and_dark_resumes_the_rest(
    hass: HomeAssistant, freezer
) -> None:
    """Going dark brings it back for the time left; then timeouts are normal."""
    hass.states.async_set(ILLUM, "off")
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass,
        make_light_entry(
            illuminance=ILLUM,
            illuminance_mode=ILLUMINANCE_MODE_CONTROL,
            occupancy=OCC,
            warn_duration=WARN,
        ),
    )
    await _lit_and_extended(hass)
    await _tick(hass, freezer, 100)
    await _set(hass, ILLUM, "on")
    assert _now(hass) == (STATE_IDLE, None)

    await _tick(hass, freezer, 100)
    await _set(hass, ILLUM, "off")
    assert _now(hass) == (STATE_COUNTDOWN, FRESH + ADDED - 200)

    await _set(hass, OCC, "on")
    await _set(hass, OCC, "off")
    assert _now(hass) == (STATE_COUNTDOWN, FRESH)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["bright", "hold_released"])
@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("extended", ["timer", "occupied"])
async def test_bright_while_occupied_resumes_the_later_end(
    hass: HomeAssistant, freezer, how: str, late: bool, extended: str
) -> None:
    """An occupied light lasts a timeout, or until the extended end if later."""
    for entity_id in (ILLUM, OCC, KEEP_ON):
        hass.states.async_set(entity_id, "off")
    await setup_entries(
        hass,
        make_light_entry(
            illuminance=ILLUM,
            illuminance_mode=ILLUMINANCE_MODE_CONTROL,
            occupancy=OCC,
            keep_on_entities=[KEEP_ON],
        ),
    )
    await _turn_on(hass)
    left = ADDED
    if extended == "timer":
        await _extend(hass)
        left += TIMEOUT
    await _set(hass, OCC, "on")
    if extended == "occupied":
        await _extend(hass)
    extended_end = datetime.now(UTC) + timedelta(seconds=left)
    if how == "hold_released":
        await _set(hass, KEEP_ON, "on")
    await _tick(hass, freezer, left - 20 if late else 100)
    await _set(hass, ILLUM, "on")
    if how == "hold_released":
        assert _now(hass) == (STATE_OCCUPIED, None)
        await _set(hass, KEEP_ON, "off")
    assert _now(hass) == (STATE_IDLE, None)
    end = datetime.now(UTC) + timedelta(seconds=TIMEOUT) if late else extended_end
    resume_until = hass.states.get(VIRTUAL).attributes["bright_resume_until"]
    assert resume_until == end.isoformat()


@pytest.mark.asyncio
async def test_switch_state_to_bright_while_occupied_resumes_the_later_end(
    hass: HomeAssistant, freezer
) -> None:
    """Switched to settings that turn the light off for a bright room."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    hass.states.async_set(ILLUM, "off")
    hass.states.async_set(OCC, "off")
    settings = {CONF_TURN_OFF_TIMEOUT: TIMEOUT, CONF_ILLUMINANCE_SENSOR: ILLUM}
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            schedule_end_action=SCHEDULE_END_ACTION_SWITCH,
            inside={
                **settings,
                CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_GATE_ONLY,
                CONF_OCCUPANCY_SENSOR: OCC,
            },
            outside={**settings, CONF_ILLUMINANCE_MODE: ILLUMINANCE_MODE_CONTROL},
        ),
    )
    await _lit_and_extended(hass, SCHEDULED)
    extended_end = datetime.now(UTC) + timedelta(seconds=TIMEOUT + ADDED)
    await _set(hass, OCC, "on")
    await _set(hass, ILLUM, "on")
    assert _now(hass, SCHEDULED) == (STATE_OCCUPIED, None)
    await _tick(hass, freezer, 100)
    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _now(hass, SCHEDULED) == (STATE_IDLE, None)
    resume_until = hass.states.get(SCHEDULED).attributes["bright_resume_until"]
    assert resume_until == extended_end.isoformat()


@pytest.mark.asyncio
async def test_kept_over_a_boundary(hass: HomeAssistant, freezer) -> None:
    """Keep as is leaves the timer alone, and the end outlasts the boundary."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await setup_entries(
        hass, make_scheduled_light_entry(schedule_end_action=SCHEDULE_END_ACTION_KEEP)
    )
    await _lit_and_extended(hass, SCHEDULED)
    await _tick(hass, freezer, 100)
    await _set(hass, SETTINGS_SCHEDULE, "off")
    await _turn_on(hass, SCHEDULED)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, TIMEOUT + ADDED - 100)


# ---------------------------------------------------------------------------
# Restarts and reloads
# ---------------------------------------------------------------------------


async def _reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)


async def _restart(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await restart_entries(hass, entry)
    await settle(hass)


both_restarts = pytest.mark.parametrize("again", [_restart, _reload])


@both_light_types
@pytest.mark.asyncio
@both_restarts
async def test_survives_while_the_light_is_on(
    hass: HomeAssistant, freezer, again
) -> None:
    """The later of a fresh timer and the extended end, each time."""
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    for _ in range(2):
        await _tick(hass, freezer, 100)
        _, left = _now(hass)
        await again(hass, entry)
        assert _now(hass) == (STATE_ACTIVE, left)
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, left)

    await _tick(hass, freezer, left - WARN - 20)
    await again(hass, entry)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


@both_light_types
@pytest.mark.asyncio
async def test_survives_a_restart_while_occupied_or_held(
    hass: HomeAssistant, freezer
) -> None:
    """It waits through the presence and the hold, and then applies."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(KEEP_ON, "off")
    entry = make_light_entry(
        occupancy=OCC, keep_on_entities=[KEEP_ON], warn_duration=WARN
    )
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _set(hass, OCC, "on")
    await _set(hass, KEEP_ON, "on")
    await _restart(hass, entry)
    assert _now(hass) == (STATE_OCCUPIED, None)
    await _tick(hass, freezer, 100)
    await _set(hass, OCC, "off")
    assert _now(hass) == (STATE_COUNTDOWN, None)
    await _set(hass, KEEP_ON, "off")
    assert _now(hass) == (STATE_ACTIVE, FRESH + ADDED - 100)


@both_light_types
@pytest.mark.asyncio
@both_restarts
async def test_an_end_set_in_an_occupied_room_survives(
    hass: HomeAssistant, freezer, again
) -> None:
    """The light shows it again, and the timer that starts later uses it."""
    hass.states.async_set(OCC, "off")
    entry = make_light_entry(occupancy=OCC, warn_duration=WARN)
    await setup_entries(hass, entry)
    await _turn_on(hass)
    await _set(hass, OCC, "on")
    await _extend(hass)
    await _tick(hass, freezer, 100)
    await again(hass, entry)
    assert _now(hass) == (STATE_OCCUPIED, None)
    assert _until(hass) == ADDED - 100
    await _set(hass, OCC, "off", latest_occupied_time=datetime.now(UTC).isoformat())
    assert _now(hass) == (STATE_COUNTDOWN, ADDED - 100 + WARN)


@both_light_types
@pytest.mark.asyncio
async def test_survives_a_restart_interrupted_before_the_light_seeds(
    hass: HomeAssistant, freezer
) -> None:
    """Home Assistant saves every state as it starts, with the restored end."""
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _tick(hass, freezer, 100)
    await restart_entries(hass, entry, started=False)
    await crash_entries(hass, entry)
    await settle(hass)
    assert _now(hass) == (STATE_ACTIVE, FRESH + ADDED - 100)


@both_light_types
@pytest.mark.asyncio
async def test_a_crash_before_it_was_saved_leaves_a_fresh_timer(
    hass: HomeAssistant,
) -> None:
    """Only what was saved comes back."""
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _turn_on(hass)
    await restart_entries(hass, entry)
    await _extend(hass)
    await crash_entries(hass, entry)
    await settle(hass)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


@both_light_types
@pytest.mark.asyncio
async def test_a_restart_during_the_warning_leaves_a_fresh_timer(
    hass: HomeAssistant, freezer
) -> None:
    """The end was used up when the warning began."""
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _tick(hass, freezer, TIMEOUT + ADDED)
    assert _now(hass) == (STATE_WARN, WARN)
    await _restart(hass, entry)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("down", ["before", "during"])
async def test_a_light_off_after_a_restart_has_forgotten_it(
    hass: HomeAssistant, down: str
) -> None:
    """Turned off before the restart, or found off after it."""
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    if down == "before":
        await _turn_off(hass)
    else:
        assert await hass.config_entries.async_unload(entry.entry_id)
        await _set(hass, REAL, "off")
    await _restart(hass, entry)
    await _assert_next_on_period_is_normal(hass)


@both_light_types
@pytest.mark.asyncio
async def test_a_light_found_off_after_an_early_turn_on_has_forgotten_it(
    hass: HomeAssistant,
) -> None:
    """Turned on before startup finished, then off at the wall: no turned_off."""
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await restart_entries(hass, entry, started=False)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await _set(hass, REAL, "off")
    await finish_startup(hass)
    await settle(hass)
    await _assert_next_on_period_is_normal(hass)


@pytest.mark.asyncio
async def test_a_follow_window_that_ended_during_a_restart_forgets_it(
    hass: HomeAssistant,
) -> None:
    """The missed end turns the light off, as one seen live does."""
    hass.states.async_set(SCHED, "off")
    entry = make_light_entry(
        schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW, warn_duration=WARN
    )
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    assert _now(hass) == (STATE_SCHEDULED, None)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await _set(hass, SCHED, "off")
    await _restart(hass, entry)
    await _assert_next_on_period_is_normal(hass)


# ---------------------------------------------------------------------------
# A real light that can't be read at startup
# ---------------------------------------------------------------------------

UNREADABLE = {
    "absent": None,
    "placeholder": {ATTR_RESTORED: True},
    "unavailable": {},
}


async def _restart_unreadable(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    boot: str,
    *unreadable: str,
    meanwhile: tuple[str, str] | None = None,
) -> None:
    """Restart with real lights that report nothing yet.

    meanwhile is a sensor that changed while Home Assistant was down.
    """
    assert await hass.config_entries.async_unload(entry.entry_id)
    if meanwhile:
        hass.states.async_set(*meanwhile)
    for entity_id in unreadable or (REAL,):
        if (attributes := UNREADABLE[boot]) is None:
            hass.states.async_remove(entity_id)
        else:
            hass.states.async_set(entity_id, "unavailable", attributes)
    await _restart(hass, entry)


def _register(hass: HomeAssistant, *entity_ids: str) -> None:
    """Put real lights in the entity registry, so that an absent one may return."""
    for entity_id in entity_ids:
        er.async_get(hass).async_get_or_create(
            "light", "test", entity_id, suggested_object_id=entity_id.split(".")[1]
        )


every_boot = pytest.mark.parametrize("boot", list(UNREADABLE))


@both_light_types
@pytest.mark.asyncio
@every_boot
@pytest.mark.parametrize("late", [False, True])
async def test_owed_to_a_light_that_reports_on(
    hass: HomeAssistant, freezer, boot: str, late: bool
) -> None:
    """Its on-period goes on: the later of a fresh timer and the extended end."""
    _register(hass, REAL)
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    last_on = hass.states.get(VIRTUAL).attributes["last_on_physical"]
    await _restart_unreadable(hass, entry, boot)
    assert _now(hass) == (STATE_IDLE, None)
    events = hass.states.get(EVENTS)

    waited = TIMEOUT + ADDED - 20 if late else 100
    await _tick(hass, freezer, waited)
    await _set(hass, REAL, "on", brightness=200)
    left = FRESH if late else FRESH + ADDED - waited
    assert _now(hass) == (STATE_ACTIVE, left)
    # Adopted as the startup would have: nobody turned it on.
    assert hass.states.get(EVENTS) == events
    assert hass.states.get(VIRTUAL).attributes["last_on_physical"] == last_on


@both_light_types
@pytest.mark.asyncio
@every_boot
@pytest.mark.parametrize("passed", ["while_waiting", "while_down"])
async def test_not_owed_once_the_extended_end_has_passed(
    hass: HomeAssistant, freezer, boot: str, passed: str
) -> None:
    """Switched on the next day, the light does as it would with no extension."""
    _register(hass, REAL)
    results = []
    for extended in (False, True):
        entry = make_light_entry(warn_duration=WARN)
        await setup_entries(hass, entry)
        await _turn_on(hass)
        if extended:
            await _extend(hass)
        if passed == "while_down":
            assert await hass.config_entries.async_unload(entry.entry_id)
            await _tick(hass, freezer, 86400)
        await _restart_unreadable(hass, entry, boot)
        if passed == "while_waiting":
            await _tick(hass, freezer, 86400)
        now = datetime.now(UTC).isoformat()
        await _set(hass, REAL, "on", brightness=200)
        attributes = hass.states.get(VIRTUAL).attributes
        event = hass.states.get(EVENTS)
        results.append(
            (
                _now(hass),
                attributes["turned_on_by"],
                attributes["last_on_physical"] == now,
                event.attributes["event_type"],
                event.attributes["reason"],
            )
        )
        assert await hass.config_entries.async_remove(entry.entry_id)
        await _set(hass, REAL, "off")
    assert results[0] == results[1]
    assert results[0][0] == (STATE_ACTIVE, FRESH)
    if boot == "unavailable":
        assert results[0][1:] == ("physical", True, "turned_on", "physical")


@both_light_types
@pytest.mark.asyncio
@every_boot
@pytest.mark.parametrize("how", ["off", "deleted", "disabled"])
async def test_dropped_when_the_light_is_not_on(
    hass: HomeAssistant, boot: str, how: str
) -> None:
    """It reports off, or can never report again."""
    _register(hass, REAL)
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart_unreadable(hass, entry, boot)
    registry = er.async_get(hass)
    if how == "off":
        await _set(hass, REAL, "off")
    elif how == "deleted":
        registry.async_remove(REAL)
        hass.states.async_remove(REAL)
    else:
        registry.async_update_entity(REAL, disabled_by=er.RegistryEntryDisabler.USER)
        hass.states.async_remove(REAL)
    await settle(hass)
    if how == "disabled":
        registry.async_update_entity(REAL, disabled_by=None)
    await _assert_next_on_period_is_normal(hass)


@both_light_types
@pytest.mark.asyncio
@every_boot
@pytest.mark.parametrize("first", ["off", "deleted"])
async def test_still_owed_to_the_other_light(
    hass: HomeAssistant, boot: str, first: str
) -> None:
    """One of two unreadable lights proves nothing about the other."""
    _register(hass, REAL, REAL2)
    entry = make_light_entry(lights=[REAL, REAL2], warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart_unreadable(hass, entry, boot, REAL, REAL2)
    if first == "off":
        await _set(hass, REAL2, "off")
    else:
        er.async_get(hass).async_remove(REAL2)
        hass.states.async_remove(REAL2)
        await settle(hass)
    assert _now(hass) == (STATE_IDLE, None)
    await _set(hass, REAL, "on", brightness=200)
    assert _now(hass) == (STATE_ACTIVE, FRESH + ADDED)


@both_light_types
@pytest.mark.asyncio
@every_boot
async def test_not_owed_while_another_light_kept_it_on(
    hass: HomeAssistant, boot: str
) -> None:
    """Found on, the light has its extended end, and its off forgets it."""
    _register(hass, REAL, REAL2)
    entry = make_light_entry(lights=[REAL, REAL2], warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _set(hass, REAL2, "on", brightness=200)
    await _restart_unreadable(hass, entry, boot, REAL2)
    assert _now(hass) == (STATE_ACTIVE, FRESH + ADDED)
    if boot == "absent":
        # Not proven off, REAL2 keeps the light on until it reports.
        hass.states.async_set(REAL2, "unavailable")
        await settle(hass)
    await _set(hass, REAL, "off")
    assert _now(hass) == (STATE_IDLE, None)
    await _set(hass, REAL2, "on", brightness=200)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


@both_light_types
@pytest.mark.asyncio
@every_boot
@pytest.mark.parametrize("how", ["virtual", "physical", "occupancy"])
async def test_a_turn_on_in_the_meantime_drops_it(
    hass: HomeAssistant, freezer, boot: str, how: str
) -> None:
    """A new on-period gets its normal timeout, also once the light reports."""
    _register(hass, REAL, REAL2)
    hass.states.async_set(OCC, "off")
    entry = make_light_entry(lights=[REAL, REAL2], occupancy=OCC, warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart_unreadable(hass, entry, boot, REAL, REAL2)
    await _tick(hass, freezer, 10)
    if how == "physical":
        await _set(hass, REAL2, "off")
        await _set(hass, REAL2, "on", brightness=200)
    elif how == "virtual":
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
        )
        await _set(hass, REAL2, "on", brightness=200)
    else:
        await _set(hass, OCC, "on")
        await _set(hass, REAL2, "on", brightness=200)
        await _set(hass, OCC, "off")
    state = STATE_COUNTDOWN if how == "occupancy" else STATE_ACTIVE
    assert _now(hass) == (state, FRESH)

    # Off again at the wall, and then the unreadable light reports on.
    await _set(hass, REAL2, "off")
    await _set(hass, REAL, "on", brightness=200)
    assert 0 < _now(hass)[1] <= FRESH


@both_light_types
@pytest.mark.asyncio
@every_boot
async def test_occupancy_at_startup_begins_a_new_on_period(
    hass: HomeAssistant, boot: str
) -> None:
    """The startup itself turned the light on, so nothing is left to extend."""
    _register(hass, REAL)
    hass.states.async_set(OCC, "off")
    entry = make_light_entry(occupancy=OCC, warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart_unreadable(hass, entry, boot, meanwhile=(OCC, "on"))
    assert _now(hass) == (STATE_OCCUPIED, None)
    await _set(hass, REAL, "on", brightness=200)
    await _set(hass, OCC, "off")
    assert _now(hass) == (STATE_COUNTDOWN, FRESH)


@both_light_types
@pytest.mark.asyncio
@every_boot
async def test_a_manual_off_in_the_meantime_drops_it(
    hass: HomeAssistant, freezer, boot: str
) -> None:
    """Turned off while it waits: the next on is a normal one."""
    _register(hass, REAL)
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart_unreadable(hass, entry, boot)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    await _tick(hass, freezer, 20)
    await _set(hass, REAL, "off")
    await _set(hass, REAL, "on", brightness=200)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


@both_light_types
@pytest.mark.asyncio
@every_boot
async def test_a_manual_off_is_not_undone_by_the_light_reporting_on(
    hass: HomeAssistant, freezer, boot: str
) -> None:
    """It missed the off: what it does is the same with and without an extension."""
    _register(hass, REAL)
    results = []
    for extended in (False, True):
        entry = make_light_entry(warn_duration=WARN)
        await setup_entries(hass, entry)
        await _turn_on(hass)
        if extended:
            await _extend(hass)
        await _restart_unreadable(hass, entry, boot)
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        await settle(hass)
        await _tick(hass, freezer, 20)
        calls = record_service_calls(hass)
        await _set(hass, REAL, "on", brightness=200)
        event = hass.states.get(EVENTS).attributes
        results.append(
            (
                _now(hass),
                light_targets(calls, "turn_off"),
                event["event_type"],
                event["reason"],
            )
        )
        assert await hass.config_entries.async_remove(entry.entry_id)
        await _set(hass, REAL, "off")
    assert results[0] == results[1]


@both_light_types
@pytest.mark.asyncio
@every_boot
async def test_a_second_restart_drops_it(hass: HomeAssistant, boot: str) -> None:
    """The light was saved as off by then."""
    _register(hass, REAL)
    entry = make_light_entry(warn_duration=WARN)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart_unreadable(hass, entry, boot)
    await _restart(hass, entry)
    await _set(hass, REAL, "on", brightness=200)
    assert _now(hass) == (STATE_ACTIVE, FRESH)


@pytest.mark.asyncio
async def test_a_schedule_start_in_the_meantime_leaves_it_owed(
    hass: HomeAssistant,
) -> None:
    """A boundary turns nothing on or off, so the on-period may still run."""
    _register(hass, REAL)
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    entry = make_scheduled_light_entry(schedule_end_action=SCHEDULE_END_ACTION_KEEP)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass, SCHEDULED)
    await _restart_unreadable(hass, entry, "unavailable")
    await _set(hass, SETTINGS_SCHEDULE, "on")
    await _set(hass, REAL, "on", brightness=200)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, TIMEOUT + ADDED)


@pytest.mark.asyncio
async def test_a_missed_turn_off_wins_over_it(hass: HomeAssistant) -> None:
    """The schedule ended during the restart: the light turns off as it reports."""
    _register(hass, REAL)
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    entry = make_scheduled_light_entry(schedule_end_action=SCHEDULE_END_ACTION_TURN_OFF)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass, SCHEDULED)
    await _restart_unreadable(
        hass, entry, "unavailable", meanwhile=(SETTINGS_SCHEDULE, "off")
    )
    assert _now(hass, SCHEDULED) == (STATE_IDLE, None)
    calls = record_service_calls(hass)
    await _set(hass, REAL, "on", brightness=200)
    assert light_targets(calls, "turn_off") == [[REAL]]
    await _assert_next_on_period_is_normal(hass, SCHEDULED, TIMEOUT)


@pytest.mark.asyncio
async def test_a_missed_switch_state_keeps_the_later_end(hass: HomeAssistant) -> None:
    """The schedule ended during the restart: recalculated, but no earlier."""
    _register(hass, REAL)
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    entry = make_scheduled_light_entry(schedule_end_action=SCHEDULE_END_ACTION_SWITCH)
    await setup_entries(hass, entry)
    await _lit_and_extended(hass, SCHEDULED)
    await _restart_unreadable(
        hass, entry, "unavailable", meanwhile=(SETTINGS_SCHEDULE, "off")
    )
    assert _now(hass, SCHEDULED) == (STATE_IDLE, None)
    await _set(hass, REAL, "on", brightness=200)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, TIMEOUT + ADDED)


@pytest.mark.asyncio
async def test_a_restart_that_matches_the_schedule_forgets_it(
    hass: HomeAssistant,
) -> None:
    """Found on outside its follow window, the light is turned off."""
    hass.states.async_set(SCHED, "off")
    entry = make_light_entry(
        schedule=SCHED,
        schedule_mode=SCHEDULE_MODE_FOLLOW,
        match_schedule_after_restart=MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE,
        warn_duration=WARN,
    )
    await setup_entries(hass, entry)
    await _lit_and_extended(hass)
    await _restart(hass, entry)
    await _assert_next_on_period_is_normal(hass)
