"""Turn-on and turn-off trigger tests for virtual lights.

The triggers are Home Assistant's own, as an automation stores them. A turn-on
trigger firing is an automatic turn-on, gated like the door in On open mode,
and the turn-off timer then runs. A turn-off trigger firing is a manual off
made by MoLight. Both are edges: nothing is held or blocked afterwards.

Every test runs as a regular Virtual Light and as each settings set of a
Virtual Scheduled Light, unless marked otherwise.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_restore_state_shutdown_restart,
)

from custom_components.molight.const import (
    CONF_AUTO_OFF_TRANSITION,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_OFF_TRIGGERS,
    CONF_TURN_ON_TRIGGERS,
    EVENT_TURN_ON_BLOCKED,
    EVENT_TURNED_OFF,
    EVENT_TURNED_ON,
    ILLUMINANCE_MODE_GATE_ONLY,
    REASON_BRIGHT,
    REASON_SCHEDULE,
    REASON_TIMER,
    REASON_TURN_OFF_TRIGGER,
    REASON_TURN_ON_TRIGGER,
    SCHEDULE_MODE_FOLLOW,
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
    finish_startup,
    make_light_entry,
    make_scheduled_light_entry,
    molight_issues,
    record_service_calls,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import record_events

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

pytestmark = pytest.mark.usefixtures("virtual_light_behavior_variant")

LOCK = "lock.back_door"
BED = "input_boolean.in_bed"
OCC = "binary_sensor.occ"
MAINT = "binary_sensor.maint"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
KEEP_ON = "input_boolean.guest"
REAL = "light.real_1"
VIRTUAL = "light.matrix_light"
EVENTS = "event.matrix_light_events"
MARKER = "2026-07-02T21:00:00+00:00"

# As the form stores them: Home Assistant saves the key `trigger` as `platform`.
ON_TRIGGERS = [{"platform": "state", "entity_id": [LOCK], "to": "unlocked"}]
OFF_TRIGGERS = [{"platform": "state", "entity_id": [LOCK], "to": "locked"}]
BOTH = {"turn_on_triggers": ON_TRIGGERS, "turn_off_triggers": OFF_TRIGGERS}


@pytest.fixture(autouse=True)
async def trigger_platforms(hass: HomeAssistant) -> None:
    """Load the integration that provides the state trigger, as a real start does."""
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set(LOCK, "jammed")
    hass.states.async_set(REAL, "off")


def _state(hass: HomeAssistant):
    return hass.states.get(VIRTUAL)


def _machine(hass: HomeAssistant) -> str:
    return _state(hass).attributes["molight_state"]


async def _tick(hass: HomeAssistant, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await settle(hass)


async def _fire(hass: HomeAssistant, state: str) -> None:
    """Move the lock, which fires the trigger that names the state."""
    hass.states.async_set(LOCK, state)
    await hass.async_block_till_done()
    await settle(hass)


async def _fire_on(hass: HomeAssistant) -> None:
    await _fire(hass, "unlocked")


async def _fire_off(hass: HomeAssistant) -> None:
    await _fire(hass, "locked")


async def _virtual(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)


async def _setup(hass: HomeAssistant, entry, **states: str) -> None:
    for entity_id, state in states.items():
        hass.states.async_set(entity_id.replace("__", "."), state)
    await setup_entries(hass, entry)
    await settle(hass)


def _light_calls(calls: list[dict]) -> list[tuple[str, dict]]:
    """The light service calls made to the real light, less the target."""
    return [
        (
            call["service"],
            {k: v for k, v in call["service_data"].items() if k != "entity_id"},
        )
        for call in calls
        if call["domain"] == "light" and call["service_data"]["entity_id"] == [REAL]
    ]


# ---------------------------------------------------------------------------
# Turn-off triggers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_off_trigger_turns_an_on_light_off_as_a_manual_off(
    hass: HomeAssistant, freezer
) -> None:
    """The off is a manual off with its own reason, over the auto-off transition."""
    entry = make_light_entry(turn_off_triggers=OFF_TRIGGERS, auto_off_transition=3)
    await _setup(hass, entry)
    await _virtual(hass, "turn_on")
    assert _machine(hass) == STATE_ACTIVE
    records = record_events(hass, EVENTS)
    calls = record_service_calls(hass)

    freezer.tick(timedelta(seconds=30))
    await _fire_off(hass)

    assert _state(hass).state == "off"
    assert _machine(hass) == STATE_IDLE
    assert _state(hass).attributes["last_off_manual"] == datetime.now(UTC).isoformat()
    assert _light_calls(calls) == [("turn_off", {"transition": 3})]
    assert records == [
        {
            "event_type": EVENT_TURNED_OFF,
            "reason": REASON_TURN_OFF_TRIGGER,
            "standby": False,
        }
    ]


@pytest.mark.asyncio
async def test_turn_off_trigger_on_an_off_light_does_nothing(
    hass: HomeAssistant,
) -> None:
    """No command, no event and no manual off is recorded."""
    await _setup(hass, make_light_entry(turn_off_triggers=OFF_TRIGGERS))
    records = record_events(hass, EVENTS)
    calls = record_service_calls(hass)

    await _fire_off(hass)

    assert _state(hass).state == "off"
    assert _state(hass).attributes["last_off_manual"] is None
    assert _light_calls(calls) == []
    assert records == []


@pytest.mark.asyncio
@pytest.mark.parametrize("held", [False, True], ids=["not_held", "held"])
@pytest.mark.parametrize(
    "machine_state",
    [STATE_ACTIVE, STATE_OCCUPIED, STATE_COUNTDOWN, STATE_EFFECT, STATE_WARN],
)
async def test_turn_off_trigger_turns_off_from_every_state(
    hass: HomeAssistant, freezer, machine_state: str, held: bool
) -> None:
    """Whatever the light was doing, and through an auto-off hold."""
    entry = make_light_entry(
        occupancy=OCC,
        keep_on_entities=[KEEP_ON],
        turn_off_triggers=OFF_TRIGGERS,
        effect_duration=10,
        warn_duration=10,
    )
    await _setup(hass, entry, binary_sensor__occ="off", input_boolean__guest="off")
    if machine_state == STATE_OCCUPIED:
        hass.states.async_set(OCC, "on")
        await settle(hass)
    elif machine_state == STATE_COUNTDOWN:
        hass.states.async_set(OCC, "on")
        await settle(hass)
        hass.states.async_set(OCC, "off", {"latest_occupied_time": datetime.now(UTC)})
        await settle(hass)
    else:
        await _virtual(hass, "turn_on")
    if machine_state == STATE_EFFECT:
        await _tick(hass, freezer, 61)
    elif machine_state == STATE_WARN:
        await _tick(hass, freezer, 61)
        await _tick(hass, freezer, 11)
    assert _machine(hass) == machine_state
    if held:
        hass.states.async_set(KEEP_ON, "on")
        await settle(hass)
        assert _state(hass).attributes["auto_off_held"] is True
    records = record_events(hass, EVENTS)

    await _fire_off(hass)

    assert _state(hass).state == "off"
    assert _machine(hass) == STATE_IDLE
    assert _state(hass).attributes["warning_active"] is False
    assert [(r["event_type"], r["reason"]) for r in records] == [
        (EVENT_TURNED_OFF, REASON_TURN_OFF_TRIGGER)
    ]
    # No timer is left behind to act on the light later.
    await _tick(hass, freezer, 600)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
async def test_turn_off_trigger_ends_the_visit_in_progress_only(
    hass: HomeAssistant,
) -> None:
    """The visit that was lighting the room stays off; the next one lights it."""
    entry = make_light_entry(occupancy=OCC, turn_off_triggers=OFF_TRIGGERS)
    await _setup(hass, entry, binary_sensor__occ="off")
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _machine(hass) == STATE_OCCUPIED

    await _fire_off(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(OCC, "off")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _machine(hass) == STATE_OCCUPIED


@pytest.mark.asyncio
async def test_a_light_turned_on_after_a_turn_off_trigger_stays_on(
    hass: HomeAssistant, freezer
) -> None:
    """A trigger is an edge: the entity staying in its state blocks nothing."""
    await _setup(hass, make_light_entry(turn_off_triggers=OFF_TRIGGERS))
    await _virtual(hass, "turn_on")
    await _fire_off(hass)
    assert hass.states.get(LOCK).state == "locked"

    await _virtual(hass, "turn_on")
    assert _machine(hass) == STATE_ACTIVE
    await _tick(hass, freezer, 59)
    assert _state(hass).state == "on"
    await _tick(hass, freezer, 2)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_turn_off_trigger_in_a_follow_window_stays_off_until_the_next_window(
    hass: HomeAssistant,
) -> None:
    """The light drops to IDLE inside its window and comes back at the next start."""
    entry = make_light_entry(
        schedule=SCHED,
        schedule_mode=SCHEDULE_MODE_FOLLOW,
        turn_off_triggers=OFF_TRIGGERS,
    )
    await _setup(hass, entry, binary_sensor__sched="off")
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await settle(hass)
    assert _machine(hass) == STATE_SCHEDULED

    await _fire_off(hass)
    assert _state(hass).state == "off"
    assert _machine(hass) == STATE_IDLE

    hass.states.async_set(SCHED, "off")
    await settle(hass)
    hass.states.async_set(
        SCHED, "on", {"current_window_start": "2026-07-03T21:00:00+00:00"}
    )
    await settle(hass)
    assert _machine(hass) == STATE_SCHEDULED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_turn_off_trigger_leaves_an_on_period_that_going_bright_cut_short(
    hass: HomeAssistant,
) -> None:
    """A light that is off is left alone, so going dark still resumes it."""
    entry = make_light_entry(illuminance=ILLUM, turn_off_triggers=OFF_TRIGGERS)
    await _setup(hass, entry, binary_sensor__illum="off")
    await _virtual(hass, "turn_on")
    hass.states.async_set(ILLUM, "on")
    await settle(hass)
    assert _state(hass).state == "off"
    assert _state(hass).attributes["bright_forced_off"] is True

    await _fire_off(hass)
    assert _state(hass).attributes["bright_forced_off"] is True

    hass.states.async_set(ILLUM, "off")
    await settle(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
async def test_turn_off_trigger_waits_for_its_duration(
    hass: HomeAssistant, freezer
) -> None:
    """Whatever Home Assistant's trigger offers works, such as `for`."""
    triggers = [{**OFF_TRIGGERS[0], "for": {"seconds": 30}}]
    await _setup(hass, make_light_entry(turn_off_triggers=triggers, timeout=600))
    await _virtual(hass, "turn_on")

    await _fire_off(hass)
    await _tick(hass, freezer, 29)
    assert _state(hass).state == "on"
    await _tick(hass, freezer, 2)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
async def test_any_of_several_triggers_fires(hass: HomeAssistant) -> None:
    """Each trigger in a field acts by itself."""
    triggers = [
        *OFF_TRIGGERS,
        {"platform": "state", "entity_id": [BED], "attribute": "mode", "to": "night"},
    ]
    entry = make_light_entry(turn_off_triggers=triggers)
    hass.states.async_set(BED, "on", {"mode": "day"})
    await _setup(hass, entry)

    await _virtual(hass, "turn_on")
    hass.states.async_set(BED, "on", {"mode": "night"})
    await hass.async_block_till_done()
    await settle(hass)
    assert _state(hass).state == "off"

    await _virtual(hass, "turn_on")
    await _fire_off(hass)
    assert _state(hass).state == "off"


# ---------------------------------------------------------------------------
# Turn-on triggers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_on_trigger_lights_the_room_with_the_turn_off_timer(
    hass: HomeAssistant, freezer
) -> None:
    """An automatic turn-on, with the auto-on values, that does not hold."""
    entry = make_light_entry(
        turn_on_triggers=ON_TRIGGERS,
        auto_on_brightness=40,
        auto_on_color_temp=2700,
        auto_on_transition=2,
    )
    await _setup(hass, entry)
    records = record_events(hass, EVENTS)
    calls = record_service_calls(hass)

    freezer.tick(timedelta(seconds=90))
    await _fire_on(hass)

    assert _state(hass).state == "on"
    assert _machine(hass) == STATE_ACTIVE
    attributes = _state(hass).attributes
    assert attributes["last_on_turn_on_trigger"] == datetime.now(UTC).isoformat()
    assert attributes["last_on_door"] is None
    assert _light_calls(calls) == [
        ("turn_on", {"transition": 2, "brightness": 102, "color_temp_kelvin": 2700})
    ]
    assert records == [
        {
            "event_type": EVENT_TURNED_ON,
            "reason": REASON_TURN_ON_TRIGGER,
            "standby": False,
            "brightness": 102,
            "color": {"color_temp_kelvin": 2700},
            "selection": None,
        }
    ]

    # The lock staying unlocked holds nothing.
    await _tick(hass, freezer, 61)
    assert _state(hass).state == "off"
    assert records[-1]["reason"] == REASON_TIMER


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "machine_state", [STATE_ACTIVE, STATE_COUNTDOWN, STATE_EFFECT, STATE_WARN]
)
async def test_turn_on_trigger_restarts_the_timer_of_an_on_light(
    hass: HomeAssistant, freezer, machine_state: str
) -> None:
    """As the door re-opening does: a fresh timer, and a warning is undone."""
    entry = make_light_entry(
        occupancy=OCC,
        turn_on_triggers=ON_TRIGGERS,
        effect_duration=10,
        warn_duration=10,
    )
    await _setup(hass, entry, binary_sensor__occ="off")
    if machine_state == STATE_COUNTDOWN:
        hass.states.async_set(OCC, "on")
        await settle(hass)
        hass.states.async_set(OCC, "off", {"latest_occupied_time": datetime.now(UTC)})
        await settle(hass)
    else:
        await _virtual(hass, "turn_on")
    await _tick(hass, freezer, 40)
    if machine_state == STATE_EFFECT:
        await _tick(hass, freezer, 21)
    elif machine_state == STATE_WARN:
        await _tick(hass, freezer, 21)
        await _tick(hass, freezer, 11)
    assert _machine(hass) == machine_state
    records = record_events(hass, EVENTS)

    await _fire_on(hass)

    assert _machine(hass) == STATE_ACTIVE
    assert _state(hass).attributes["warning_active"] is False
    # The light was on: nothing was turned on.
    assert EVENT_TURNED_ON not in [r["event_type"] for r in records]
    await _tick(hass, freezer, 59)
    assert _machine(hass) == STATE_ACTIVE
    await _tick(hass, freezer, 2)
    assert _machine(hass) == STATE_EFFECT


@pytest.mark.asyncio
@pytest.mark.parametrize("presence", ["occupancy", "maintain"])
async def test_turn_on_trigger_leaves_a_held_light_to_its_presence(
    hass: HomeAssistant, freezer, presence: str
) -> None:
    """Presence holds the light with no timer, before and after the trigger."""
    entry = make_light_entry(
        occupancy=OCC, maintain=MAINT, turn_on_triggers=ON_TRIGGERS
    )
    await _setup(hass, entry, binary_sensor__occ="off", binary_sensor__maint="off")
    if presence == "occupancy":
        hass.states.async_set(OCC, "on")
    else:
        hass.states.async_set(MAINT, "on")
    await settle(hass)

    await _fire_on(hass)

    assert _machine(hass) == STATE_OCCUPIED
    await _tick(hass, freezer, 600)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
async def test_turn_on_trigger_under_an_auto_off_hold_arms_no_timer(
    hass: HomeAssistant, freezer
) -> None:
    """The light comes on; the hold's release starts the timer."""
    entry = make_light_entry(turn_on_triggers=ON_TRIGGERS, keep_on_entities=[KEEP_ON])
    await _setup(hass, entry, input_boolean__guest="on")

    await _fire_on(hass)
    assert _machine(hass) == STATE_ACTIVE
    await _tick(hass, freezer, 600)
    assert _state(hass).state == "on"

    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)
    await _tick(hass, freezer, 61)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.parametrize("lit", [False, True], ids=["off", "on"])
async def test_bright_blocks_a_turn_on_trigger(hass: HomeAssistant, lit: bool) -> None:
    """Gated by darkness like the door; a light that is on has nothing blocked."""
    entry = make_light_entry(
        illuminance=ILLUM,
        illuminance_mode=ILLUMINANCE_MODE_GATE_ONLY,
        turn_on_triggers=ON_TRIGGERS,
    )
    await _setup(hass, entry, binary_sensor__illum="off")
    if lit:
        await _virtual(hass, "turn_on")
    hass.states.async_set(ILLUM, "on")
    await settle(hass)
    records = record_events(hass, EVENTS)

    await _fire_on(hass)

    assert _state(hass).state == ("on" if lit else "off")
    assert records == (
        []
        if lit
        else [
            {
                "event_type": EVENT_TURN_ON_BLOCKED,
                "trigger": REASON_TURN_ON_TRIGGER,
                "reason": REASON_BRIGHT,
            }
        ]
    )


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("inside", [False, True], ids=["outside", "inside"])
async def test_a_gate_window_gates_a_turn_on_trigger(
    hass: HomeAssistant, inside: bool
) -> None:
    """Outside a gate-mode window the trigger is blocked; inside it lights the room."""
    entry = make_light_entry(
        schedule=SCHED,
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        turn_on_triggers=ON_TRIGGERS,
    )
    await _setup(hass, entry, binary_sensor__sched="on" if inside else "off")
    records = record_events(hass, EVENTS)

    await _fire_on(hass)

    assert _state(hass).state == ("on" if inside else "off")
    assert [(r["event_type"], r.get("trigger"), r["reason"]) for r in records] == [
        (EVENT_TURNED_ON, None, REASON_TURN_ON_TRIGGER)
        if inside
        else (EVENT_TURN_ON_BLOCKED, REASON_TURN_ON_TRIGGER, REASON_SCHEDULE)
    ]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_turn_on_trigger_is_ignored_inside_a_follow_window(
    hass: HomeAssistant, freezer
) -> None:
    """The window owns a light it lit: no timer starts and nothing is sent."""
    entry = make_light_entry(
        schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW, turn_on_triggers=ON_TRIGGERS
    )
    await _setup(hass, entry, binary_sensor__sched="off")
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await settle(hass)
    assert _machine(hass) == STATE_SCHEDULED
    records = record_events(hass, EVENTS)
    calls = record_service_calls(hass)

    await _fire_on(hass)

    assert _machine(hass) == STATE_SCHEDULED
    assert records == []
    assert _light_calls(calls) == []
    await _tick(hass, freezer, 600)
    assert _machine(hass) == STATE_SCHEDULED


@pytest.mark.asyncio
async def test_turn_on_trigger_lights_a_light_that_was_turned_off_manually(
    hass: HomeAssistant, freezer
) -> None:
    """Nothing is blocked after a manual off, nor after a turn-off trigger."""
    await _setup(hass, make_light_entry(**BOTH))
    await _virtual(hass, "turn_on")
    await _virtual(hass, "turn_off")

    await _fire_on(hass)
    assert _machine(hass) == STATE_ACTIVE

    freezer.tick(timedelta(seconds=5))
    await _fire_off(hass)
    assert _state(hass).state == "off"
    await _fire_on(hass)
    assert _machine(hass) == STATE_ACTIVE


@pytest.mark.asyncio
async def test_turn_on_trigger_ends_a_manual_off_across_a_restart(
    hass: HomeAssistant, freezer
) -> None:
    """Its timestamp is restored: presence that began before the manual off
    lights the room when it is dark at startup, as after any other turn-on."""
    entry = make_light_entry(
        occupancy=OCC, illuminance=ILLUM, turn_on_triggers=ON_TRIGGERS
    )
    await _setup(hass, entry, binary_sensor__occ="on", binary_sensor__illum="off")
    assert _state(hass).state == "on"
    freezer.tick(timedelta(seconds=5))
    await _virtual(hass, "turn_off")
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert _state(hass).state == "off"
    freezer.tick(timedelta(seconds=10))

    await _fire_on(hass)
    assert _state(hass).state == "on"
    hass.states.async_set(ILLUM, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    await async_mock_restore_state_shutdown_restart(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set(ILLUM, "off")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await settle(hass)
    assert _machine(hass) == STATE_OCCUPIED


# ---------------------------------------------------------------------------
# Virtual Scheduled Light: standby, and one settings set's triggers at a time
# ---------------------------------------------------------------------------

SETTINGS_SCHEDULE = "binary_sensor.settings_schedule"
SCHEDULED = "light.scheduled_light"
SCHEDULED_EVENTS = "event.scheduled_light_events"


def _scheduled_machine(hass: HomeAssistant) -> str:
    return hass.states.get(SCHEDULED).attributes["molight_state"]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_turn_off_trigger_turns_off_standby_until_the_next_boundary(
    hass: HomeAssistant,
) -> None:
    """Standby is on, so the trigger turns it off, and it stays off as after
    a manual off."""
    entry = make_scheduled_light_entry(
        inside={
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_STANDBY_BRIGHTNESS: 20,
            CONF_TURN_OFF_TRIGGERS: OFF_TRIGGERS,
        }
    )
    hass.states.async_set(SETTINGS_SCHEDULE, "on", {"current_window_start": MARKER})
    await setup_entries(hass, entry)
    await settle(hass)
    assert _scheduled_machine(hass) == STATE_STANDBY
    records = record_events(hass, SCHEDULED_EVENTS)

    await _fire_off(hass)

    state = hass.states.get(SCHEDULED)
    assert state.state == "off"
    assert state.attributes["standby_suppressed"] is True
    assert records == [
        {
            "event_type": EVENT_TURNED_OFF,
            "reason": REASON_TURN_OFF_TRIGGER,
            "standby": False,
        }
    ]

    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await settle(hass)
    hass.states.async_set(
        SETTINGS_SCHEDULE, "on", {"current_window_start": "2026-07-03T21:00:00+00:00"}
    )
    await settle(hass)
    assert _scheduled_machine(hass) == STATE_STANDBY


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_turn_on_trigger_raises_standby_and_the_timer_returns_to_it(
    hass: HomeAssistant, freezer
) -> None:
    """As the door does: up to the auto-on brightness, then back to standby."""
    entry = make_scheduled_light_entry(
        inside={
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_STANDBY_BRIGHTNESS: 20,
            "auto_on_brightness": 100,
            CONF_TURN_ON_TRIGGERS: ON_TRIGGERS,
        }
    )
    hass.states.async_set(SETTINGS_SCHEDULE, "on", {"current_window_start": MARKER})
    await setup_entries(hass, entry)
    await settle(hass)
    assert hass.states.get(SCHEDULED).attributes["brightness"] == 51
    records = record_events(hass, SCHEDULED_EVENTS)

    await _fire_on(hass)

    assert _scheduled_machine(hass) == STATE_ACTIVE
    assert hass.states.get(SCHEDULED).attributes["brightness"] == 255
    assert [(r["event_type"], r["reason"], r["standby"]) for r in records] == [
        (EVENT_TURNED_ON, REASON_TURN_ON_TRIGGER, False)
    ]
    await _tick(hass, freezer, 61)
    assert _scheduled_machine(hass) == STATE_STANDBY
    assert hass.states.get(SCHEDULED).attributes["brightness"] == 51


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_only_the_active_settings_sets_triggers_are_attached(
    hass: HomeAssistant,
) -> None:
    """Each settings set has its own triggers, swapped at a schedule boundary."""
    entry = make_scheduled_light_entry(
        outside={CONF_TURN_OFF_TIMEOUT: 60, CONF_TURN_ON_TRIGGERS: ON_TRIGGERS},
        inside={
            CONF_TURN_OFF_TIMEOUT: 60,
            CONF_AUTO_OFF_TRANSITION: 4,
            CONF_TURN_OFF_TRIGGERS: OFF_TRIGGERS,
        },
    )
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await setup_entries(hass, entry)
    await settle(hass)

    # Outside: the turn-on trigger is attached, the turn-off trigger is not.
    await _fire_on(hass)
    assert hass.states.get(SCHEDULED).state == "on"
    await _fire_off(hass)
    assert hass.states.get(SCHEDULED).state == "on"

    hass.states.async_set(SETTINGS_SCHEDULE, "on", {"current_window_start": MARKER})
    await hass.async_block_till_done()
    await settle(hass)
    assert hass.states.get(SCHEDULED).state == "on"

    # Inside: the other way around, with the inside set's transition.
    calls = record_service_calls(hass)
    await _fire(hass, "jammed")
    await _fire_off(hass)
    assert hass.states.get(SCHEDULED).state == "off"
    assert _light_calls(calls) == [("turn_off", {"transition": 4})]
    await _fire_on(hass)
    assert hass.states.get(SCHEDULED).state == "off"

    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await hass.async_block_till_done()
    await settle(hass)
    await _fire(hass, "jammed")
    await _fire_on(hass)
    assert hass.states.get(SCHEDULED).state == "on"


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_triggers_shared_by_both_settings_sets_stay_attached(
    hass: HomeAssistant, freezer
) -> None:
    """A boundary does not restart a trigger's `for` when both sets have it."""
    triggers = [{**OFF_TRIGGERS[0], "for": {"seconds": 30}}]
    settings = {CONF_TURN_OFF_TIMEOUT: None, CONF_TURN_OFF_TRIGGERS: triggers}
    entry = make_scheduled_light_entry(outside=dict(settings), inside=dict(settings))
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await setup_entries(hass, entry)
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": SCHEDULED}, blocking=True
    )

    await _fire_off(hass)
    await _tick(hass, freezer, 20)
    hass.states.async_set(SETTINGS_SCHEDULE, "on", {"current_window_start": MARKER})
    await hass.async_block_till_done()
    await settle(hass)
    assert hass.states.get(SCHEDULED).state == "on"
    await _tick(hass, freezer, 11)
    assert hass.states.get(SCHEDULED).state == "off"


# ---------------------------------------------------------------------------
# Attaching and detaching
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_triggers_detach_on_unload_and_attach_again_on_reload(
    hass: HomeAssistant,
) -> None:
    entry = make_light_entry(**BOTH)
    await _setup(hass, entry)
    calls = record_service_calls(hass)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    await _fire_on(hass)
    await _fire_off(hass)
    assert _light_calls(calls) == []

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await settle(hass)
    await _fire_on(hass)
    assert _state(hass).state == "on"
    await _fire_off(hass)
    assert _state(hass).state == "off"
    assert [service for service, _ in _light_calls(calls)] == ["turn_on", "turn_off"]


@pytest.mark.asyncio
async def test_nothing_fires_while_home_assistant_starts(hass: HomeAssistant) -> None:
    """Triggers attach once Home Assistant has started; an earlier change is
    not replayed."""
    entry = make_light_entry(**BOTH)
    await _setup(hass, entry)
    await restart_entries(hass, entry, started=False)
    calls = record_service_calls(hass)

    await _fire_on(hass)
    assert _light_calls(calls) == []

    await finish_startup(hass)
    await settle(hass)
    assert _light_calls(calls) == []
    assert _state(hass).state == "off"

    await _fire_off(hass)
    await _fire_on(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_a_trigger_that_fails_to_attach_raises_an_issue_and_leaves_the_others(
    hass: HomeAssistant,
) -> None:
    """Home Assistant's reason is named, and a reload re-checks it."""
    broken = {"platform": "state", "entity_id": [LOCK], "for": "not a duration"}
    entry = make_light_entry(
        turn_on_triggers=ON_TRIGGERS, turn_off_triggers=[broken, *OFF_TRIGGERS]
    )
    await _setup(hass, entry)

    issues = molight_issues(hass, entry.entry_id)
    assert list(issues) == ["turn_off_trigger_not_attached_1"]
    issue = issues["turn_off_trigger_not_attached_1"]
    assert issue["entity"] == VIRTUAL
    assert issue["position"] == "1"
    assert issue["error"]

    await _fire_on(hass)
    assert _state(hass).state == "on"
    await _fire_off(hass)
    assert _state(hass).state == "off"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert molight_issues(hass, entry.entry_id) == {}


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_a_stored_trigger_is_read_as_an_automations_would_be(
    hass: HomeAssistant,
) -> None:
    """The key `trigger` works as `platform` does, and a trigger with neither
    raises an issue instead of stopping the others from attaching."""
    entry = make_light_entry(
        turn_on_triggers=[
            {"entity_id": [LOCK], "to": "unlocked"},
            {"trigger": "state", "entity_id": [LOCK], "to": "unlocked"},
        ]
    )
    await _setup(hass, entry)

    assert list(molight_issues(hass, entry.entry_id)) == [
        "turn_on_trigger_not_attached_1"
    ]
    await _fire_on(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
async def test_a_trigger_may_name_the_light_itself(
    hass: HomeAssistant, freezer
) -> None:
    """On for two hours, then off, whatever holds it."""
    entry = make_light_entry(
        keep_on_entities=[KEEP_ON],
        turn_off_triggers=[
            {
                "platform": "state",
                "entity_id": [VIRTUAL],
                "to": "on",
                "for": {"hours": 2},
            }
        ],
    )
    await _setup(hass, entry, input_boolean__guest="on")

    await _virtual(hass, "turn_on")
    await _tick(hass, freezer, 7199)
    assert _state(hass).state == "on"
    await _tick(hass, freezer, 2)
    assert _state(hass).state == "off"
