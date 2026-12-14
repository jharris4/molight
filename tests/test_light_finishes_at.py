"""The finishes_at attribute: when the turn-off timer finishes.

It counts the off warning stages still to come, and is null while no timer
runs. Every test reads the published state, so a timer started or cancelled
with no state write fails it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, State, callback
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.molight.const import (
    CONF_EFFECT_DURATION,
    CONF_OCCUPANCY_SENSOR,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_WARN_DURATION,
    DOOR_MODE_OPEN_CLOSE,
    ILLUMINANCE_MODE_CONTROL,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_MODE_FOLLOW,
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
    restart_entries,
    settle,
    setup_entries,
)

OCC = "binary_sensor.occ"
MAINTAIN = "binary_sensor.maintain"
DOOR = "binary_sensor.door"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
SETTINGS_SCHEDULE = "binary_sensor.settings_schedule"
KEEP_ON = "input_boolean.keep_on"
REAL = "light.real_1"
VIRTUAL = "light.matrix_light"
SCHEDULED = "light.scheduled_light"
SWITCH = "switch.matrix_light_auto_off"
MARKER = "2026-07-02T21:00:00+00:00"

pytestmark = pytest.mark.usefixtures("freezer")
both_light_types = pytest.mark.usefixtures("virtual_light_behavior_variant")


def _published(state: State) -> tuple[str, float | None]:
    """The machine state, and the seconds left until finishes_at."""
    raw = state.attributes["finishes_at"]
    left = None
    if raw is not None:
        finishes_at = datetime.fromisoformat(raw)
        assert finishes_at.utcoffset() == timedelta(0)
        left = (finishes_at - datetime.now(UTC)).total_seconds()
    return state.attributes["molight_state"], left


def _now(hass: HomeAssistant, entity_id: str = VIRTUAL) -> tuple[str, float | None]:
    return _published(hass.states.get(entity_id))


async def _tick(hass: HomeAssistant, freezer, seconds: int) -> None:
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


async def _turn_off(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("effect", "warn"), [(0, 0), (10, 0), (0, 15), (10, 15)], ids=str
)
async def test_counts_the_off_warning_stages_left(
    hass: HomeAssistant, freezer, effect: int, warn: int
) -> None:
    """The end stays put from the turn-on, through each stage, to the off."""
    await setup_entries(
        hass, make_light_entry(effect_duration=effect, warn_duration=warn)
    )
    assert _now(hass) == (STATE_IDLE, None)

    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, 60 + effect + warn)
    end = hass.states.get(VIRTUAL).attributes["finishes_at"]

    await _tick(hass, freezer, 20)
    assert _now(hass) == (STATE_ACTIVE, 40 + effect + warn)

    published: list[tuple[str, str | None]] = []

    @callback
    def _record(event: Event) -> None:
        if event.data["entity_id"] == VIRTUAL and event.data["new_state"].state == "on":
            attributes = event.data["new_state"].attributes
            published.append((attributes["molight_state"], attributes["finishes_at"]))

    hass.bus.async_listen(EVENT_STATE_CHANGED, _record)
    await _tick(hass, freezer, 40)
    if effect:
        assert _now(hass) == (STATE_EFFECT, effect + warn)
        await _tick(hass, freezer, effect)
    if warn:
        assert _now(hass) == (STATE_WARN, warn)
        await _tick(hass, freezer, warn)
    assert _now(hass) == (STATE_IDLE, None)

    # No write at a stage's start showed another end, or none.
    stages = [(state, at) for state, at in published if state != STATE_IDLE]
    assert {at for state, at in stages if state in (STATE_EFFECT, STATE_WARN)} <= {end}
    assert (STATE_EFFECT in dict(stages)) is bool(effect)
    assert (STATE_WARN in dict(stages)) is bool(warn)


@both_light_types
@pytest.mark.asyncio
async def test_activity_moves_it(hass: HomeAssistant, freezer) -> None:
    """A turn-on and a physical dim each restart the timer, also mid-warning."""
    await setup_entries(hass, make_light_entry(effect_duration=10, warn_duration=15))
    await _turn_on(hass)
    await _tick(hass, freezer, 20)
    assert _now(hass) == (STATE_ACTIVE, 65)

    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, 85)

    await _tick(hass, freezer, 20)
    await _set(hass, REAL, "on", brightness=90)
    assert _now(hass) == (STATE_ACTIVE, 85)

    await _tick(hass, freezer, 60)
    await _tick(hass, freezer, 4)
    assert _now(hass) == (STATE_EFFECT, 21)
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, 85)


@both_light_types
@pytest.mark.asyncio
async def test_manual_off_clears_it(hass: HomeAssistant, freezer) -> None:
    """A light turned off has no timer left, whatever stage it was in."""
    await setup_entries(hass, make_light_entry(warn_duration=15))
    await _turn_on(hass)
    await _turn_off(hass)
    assert _now(hass) == (STATE_IDLE, None)

    await _turn_on(hass)
    await _tick(hass, freezer, 60)
    assert _now(hass) == (STATE_WARN, 15)
    await _turn_off(hass)
    assert _now(hass) == (STATE_IDLE, None)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["occupancy", "maintain"])
async def test_presence_clears_it_until_it_ends(
    hass: HomeAssistant, freezer, role: str
) -> None:
    """Presence suspends the timer; its end sets it from latest_occupied_time."""
    sensor = {"occupancy": OCC, "maintain": MAINTAIN}[role]
    hass.states.async_set(sensor, "off")
    await setup_entries(
        hass, make_light_entry(effect_duration=10, warn_duration=15, **{role: sensor})
    )
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, 85)

    await _set(hass, sensor, "on")
    assert _now(hass) == (STATE_OCCUPIED, None)

    await _tick(hass, freezer, 600)
    left_at = datetime.now(UTC) - timedelta(seconds=25)
    await _set(hass, sensor, "off", latest_occupied_time=left_at.isoformat())
    assert _now(hass) == (STATE_COUNTDOWN, 60 - 25 + 25)

    # Back during the warning, too.
    await _tick(hass, freezer, 35)
    assert _now(hass) == (STATE_EFFECT, 25)
    await _set(hass, sensor, "on", latest_occupied_time=left_at.isoformat())
    assert _now(hass) == (STATE_OCCUPIED, None)


@both_light_types
@pytest.mark.asyncio
async def test_false_detection_off_delay(hass: HomeAssistant) -> None:
    """After a false detection it counts the false-detection off delay."""
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, false_off_delay=5, warn_duration=15)
    )
    await _set(hass, OCC, "on")
    assert _now(hass) == (STATE_OCCUPIED, None)
    await _set(hass, OCC, "off", last_clear_false_detection=True)
    assert _now(hass) == (STATE_COUNTDOWN, 20)


@both_light_types
@pytest.mark.asyncio
async def test_door_closing_sets_it(hass: HomeAssistant) -> None:
    """An Open & close door holds the light, and its closing starts the timer."""
    hass.states.async_set(DOOR, "off")
    await setup_entries(
        hass,
        make_light_entry(door=DOOR, door_mode=DOOR_MODE_OPEN_CLOSE, warn_duration=15),
    )
    await _set(hass, DOOR, "on")
    assert _now(hass) == (STATE_OCCUPIED, None)
    await _set(hass, DOOR, "off")
    assert _now(hass) == (STATE_COUNTDOWN, 75)


@both_light_types
@pytest.mark.asyncio
async def test_presence_sensor_gone_sets_it(hass: HomeAssistant, freezer) -> None:
    """A sensor deleted while it held the light leaves a fresh timer."""
    hass.states.async_set(OCC, "on")
    await setup_entries(hass, make_light_entry(occupancy=OCC, warn_duration=15))
    assert _now(hass) == (STATE_OCCUPIED, None)
    hass.states.async_remove(OCC)
    await settle(hass)
    await _tick(hass, freezer, 60)
    assert _now(hass) == (STATE_ACTIVE, 75)


@both_light_types
@pytest.mark.asyncio
async def test_blank_timeout_has_none(hass: HomeAssistant) -> None:
    """A light with no turn-off timer never shows an end."""
    await setup_entries(hass, make_light_entry(timeout=None, warn_duration=15))
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, None)


@both_light_types
@pytest.mark.asyncio
@pytest.mark.parametrize("hold", ["switch", "keep_on"])
@pytest.mark.parametrize("stage", [STATE_ACTIVE, STATE_EFFECT, STATE_WARN])
async def test_auto_off_hold(
    hass: HomeAssistant, freezer, hold: str, stage: str
) -> None:
    """Holding auto-off clears it at any stage; releasing shows a fresh timer."""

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

    hass.states.async_set(KEEP_ON, "off")
    await setup_entries(
        hass,
        make_light_entry(
            effect_duration=10, warn_duration=15, keep_on_entities=[KEEP_ON]
        ),
    )
    await _turn_on(hass)
    await _tick(hass, freezer, 20)
    if stage != STATE_ACTIVE:
        await _tick(hass, freezer, 40)
    if stage == STATE_WARN:
        await _tick(hass, freezer, 10)
    left = {STATE_ACTIVE: 65, STATE_EFFECT: 25, STATE_WARN: 15}[stage]
    assert _now(hass) == (stage, left)

    await _hold(True)
    assert _now(hass) == (STATE_ACTIVE, None)
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, None)

    await _tick(hass, freezer, 600)
    await _hold(False)
    assert _now(hass) == (STATE_ACTIVE, 85)


@both_light_types
@pytest.mark.asyncio
async def test_bright_forced_off_clears_it(hass: HomeAssistant, freezer) -> None:
    """bright_resume_until stays the timer's own end, without the warning."""
    hass.states.async_set(ILLUM, "off")
    await setup_entries(
        hass,
        make_light_entry(
            illuminance=ILLUM,
            illuminance_mode=ILLUMINANCE_MODE_CONTROL,
            warn_duration=15,
        ),
    )
    await _turn_on(hass)
    timer_end = datetime.now(UTC) + timedelta(seconds=60)
    await _tick(hass, freezer, 20)
    await _set(hass, ILLUM, "on")
    assert _now(hass) == (STATE_IDLE, None)
    resume_until = hass.states.get(VIRTUAL).attributes["bright_resume_until"]
    assert resume_until == timer_end.isoformat()

    await _tick(hass, freezer, 10)
    await _set(hass, ILLUM, "off")
    assert _now(hass) == (STATE_COUNTDOWN, 30 + 15)


@both_light_types
@pytest.mark.asyncio
async def test_restart_shows_the_fresh_timer(hass: HomeAssistant, freezer) -> None:
    """The saved end is not restored: an adopted light starts a new timer."""
    entry = make_light_entry(warn_duration=15)
    await setup_entries(hass, entry)
    await _turn_on(hass)
    await _tick(hass, freezer, 40)
    assert _now(hass) == (STATE_ACTIVE, 35)

    await restart_entries(hass, entry, started=False)
    assert _now(hass) == (STATE_ACTIVE, None)
    await finish_startup(hass)
    await settle(hass)
    assert _now(hass) == (STATE_ACTIVE, 75)


@pytest.mark.asyncio
async def test_follow_window_has_none(hass: HomeAssistant) -> None:
    """A follow-mode window that takes over a running timer clears it."""
    hass.states.async_set(SCHED, "off")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW, warn_duration=15
        ),
    )
    await _turn_on(hass)
    assert _now(hass) == (STATE_ACTIVE, 75)
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    assert _now(hass) == (STATE_SCHEDULED, None)


# ---------------------------------------------------------------------------
# Virtual Scheduled Light
# ---------------------------------------------------------------------------

INSIDE = {CONF_TURN_OFF_TIMEOUT: 60, CONF_EFFECT_DURATION: 10, CONF_WARN_DURATION: 15}
OUTSIDE = {CONF_TURN_OFF_TIMEOUT: 30, CONF_WARN_DURATION: 5}


@pytest.mark.asyncio
async def test_kept_timer_counts_the_new_settings_stages(
    hass: HomeAssistant, freezer
) -> None:
    """A timer kept over a boundary ends with the stages that will then run."""
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            schedule_end_action=SCHEDULE_END_ACTION_KEEP, inside=INSIDE, outside=OUTSIDE
        ),
    )
    await _turn_on(hass, SCHEDULED)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, 35)

    await _tick(hass, freezer, 10)
    await _set(hass, SETTINGS_SCHEDULE, "on")
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, 20 + 25)

    await _tick(hass, freezer, 5)
    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, 15 + 5)

    # Mid-stage, only the stages still to come change.
    await _set(hass, SETTINGS_SCHEDULE, "on")
    await _tick(hass, freezer, 15)
    await _tick(hass, freezer, 4)
    assert _now(hass, SCHEDULED) == (STATE_EFFECT, 6 + 15)
    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _now(hass, SCHEDULED) == (STATE_EFFECT, 6 + 5)
    await _tick(hass, freezer, 6)
    assert _now(hass, SCHEDULED) == (STATE_WARN, 5)


@pytest.mark.asyncio
async def test_switch_state_replaces_it(hass: HomeAssistant, freezer) -> None:
    """Switch state at the schedule end replaces the running timer."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            schedule_end_action=SCHEDULE_END_ACTION_SWITCH,
            inside=INSIDE,
            outside=OUTSIDE,
        ),
    )
    await _turn_on(hass, SCHEDULED)
    await _tick(hass, freezer, 10)
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, 75)
    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, 35)


@pytest.mark.asyncio
async def test_standby_has_none(hass: HomeAssistant, freezer) -> None:
    """Raised from standby it is when the light drops back, which clears it."""
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            schedule_end_action=SCHEDULE_END_ACTION_KEEP,
            inside={
                **INSIDE,
                CONF_STANDBY_BRIGHTNESS: 20,
                CONF_OCCUPANCY_SENSOR: OCC,
            },
            outside=OUTSIDE,
        ),
    )
    assert _now(hass, SCHEDULED) == (STATE_STANDBY, None)

    await _set(hass, OCC, "on")
    assert _now(hass, SCHEDULED) == (STATE_OCCUPIED, None)
    await _set(hass, OCC, "off")
    assert _now(hass, SCHEDULED) == (STATE_COUNTDOWN, 85)

    await _tick(hass, freezer, 60)
    await _tick(hass, freezer, 10)
    assert _now(hass, SCHEDULED) == (STATE_WARN, 15)
    await _tick(hass, freezer, 15)
    assert _now(hass, SCHEDULED) == (STATE_STANDBY, None)

    # Settings without standby end it with their own timer.
    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _now(hass, SCHEDULED) == (STATE_ACTIVE, 35)
