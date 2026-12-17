"""Tests for the turned_off event on a light's Events entity.

It fires once per on-period end, with why: a person, the timer, a false
detection's off delay, brightness, or a schedule end, including one left pending
by an auto-off hold or missed during a restart. Going to standby is a
turned_off with standby set.
"""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.core import State
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
)

from custom_components.molight.const import (
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    DOMAIN,
    ENTITY_TYPE_OCCUPANCY,
    EVENT_TURNED_OFF,
    EVENT_TURNED_ON,
    ILLUMINANCE_MODE_CONTROL,
    REASON_BRIGHT,
    REASON_FALSE_DETECTION,
    REASON_OCCUPANCY,
    REASON_PHYSICAL,
    REASON_SCHEDULE_END,
    REASON_STARTUP,
    REASON_TIMER,
    REASON_VIRTUAL,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_TURN_OFF,
)
from tests.conftest import (
    finish_startup,
    make_light_entry,
    make_scheduled_light_entry,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import record_events, tick
from tests.real_entities import RealLight, RealSelect, add_real

pytestmark = pytest.mark.usefixtures("virtual_light_behavior_variant")

REAL = "light.real_1"
VIRTUAL = "light.hall"
EVENTS = "event.hall_events"
OCC = "binary_sensor.occ"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
KEEP_ON = "input_boolean.guest"
MARKER = "2026-01-14T18:00:00+00:00"


def _turned_off(reason: str, *, standby: bool = False) -> dict:
    return {
        "event_type": EVENT_TURNED_OFF,
        "reason": reason,
        "standby": standby,
    }


async def _setup(hass, entry, **states) -> list[dict]:
    hass.states.async_set(REAL, "off")
    for entity_id, state in states.items():
        hass.states.async_set(entity_id.replace("__", "."), state)
    await setup_entries(hass, entry)
    await settle(hass)
    return record_events(hass, EVENTS)


async def _lit_virtually(hass) -> None:
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on", {"brightness": 255})
    await settle(hass)


def _offs(records: list[dict]) -> list[dict]:
    return [r for r in records if r["event_type"] == EVENT_TURNED_OFF]


@pytest.mark.asyncio
async def test_virtual_turn_off(hass) -> None:
    records = await _setup(hass, make_light_entry(name="Hall"))
    await _lit_virtually(hass)

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_VIRTUAL)]


@pytest.mark.asyncio
async def test_physical_turn_off(hass) -> None:
    records = await _setup(hass, make_light_entry(name="Hall"))
    await _lit_virtually(hass)

    hass.states.async_set(REAL, "off")
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_PHYSICAL)]


@pytest.mark.asyncio
async def test_timer_turn_off(hass, freezer) -> None:
    records = await _setup(hass, make_light_entry(name="Hall", timeout=10))
    await _lit_virtually(hass)

    await tick(hass, freezer, 11)

    assert _offs(records) == [_turned_off(REASON_TIMER)]


@pytest.mark.asyncio
async def test_false_detection_off_delay(hass, freezer) -> None:
    """A light that a blip lit goes off after the false-detection off delay, and says
    so."""
    sensor = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Motion",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.pir",
            CONF_OCCUPANCY_TIMEOUT: 30,
            CONF_FALSE_DETECTION_GRACE: 3,
        },
    )
    hass.states.async_set("binary_sensor.pir", "off")
    sensor.add_to_hass(hass)
    assert await hass.config_entries.async_setup(sensor.entry_id)
    records = await _setup(
        hass, make_light_entry(name="Hall", occupancy="binary_sensor.motion")
    )

    hass.states.async_set("binary_sensor.pir", "on")
    await settle(hass)
    await tick(hass, freezer, 31)
    hass.states.async_set("binary_sensor.pir", "off")
    await settle(hass)
    await tick(hass, freezer, 6)

    assert hass.states.get(VIRTUAL).state == "off"
    assert _offs(records) == [_turned_off(REASON_FALSE_DETECTION)]


@pytest.mark.asyncio
async def test_bright_turn_off(hass) -> None:
    records = await _setup(
        hass,
        make_light_entry(
            name="Hall", illuminance=ILLUM, illuminance_mode=ILLUMINANCE_MODE_CONTROL
        ),
        binary_sensor__illum="off",
    )
    await _lit_virtually(hass)

    hass.states.async_set(ILLUM, "on")
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_BRIGHT)]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_window_end(hass) -> None:
    records = await _setup(
        hass,
        make_light_entry(
            name="Hall", schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW
        ),
        binary_sensor__sched="off",
    )
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await settle(hass)

    hass.states.async_set(SCHED, "off")
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_SCHEDULE_END)]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_window_end(hass) -> None:
    """A Gate and turn off window's end is a schedule_end too."""
    records = await _setup(
        hass,
        make_light_entry(
            name="Hall",
            occupancy=OCC,
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        ),
        binary_sensor__occ="off",
        binary_sensor__sched="on",
    )
    hass.states.async_set(OCC, "on")
    await settle(hass)

    hass.states.async_set(SCHED, "off")
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_SCHEDULE_END)]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_window_end_held_by_auto_off_hold_fires_at_release(hass) -> None:
    """A schedule end off pending a hold fires when it releases, as a schedule_end."""
    records = await _setup(
        hass,
        make_light_entry(
            name="Hall",
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_FOLLOW,
            keep_on_entities=[KEEP_ON],
        ),
        binary_sensor__sched="off",
        input_boolean__guest="off",
    )
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await settle(hass)
    hass.states.async_set(KEEP_ON, "on")
    await settle(hass)

    hass.states.async_set(SCHED, "off")
    await settle(hass)
    assert _offs(records) == []
    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_SCHEDULE_END)]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_window_end_missed_during_a_restart(hass) -> None:
    """A window that ended while Home Assistant was down is applied at startup."""
    mock_restore_cache(hass, [State(VIRTUAL, "on", {"schedule_window_start": MARKER})])
    hass.states.async_set(REAL, "on")
    hass.states.async_set(SCHED, "off")
    await setup_entries(
        hass,
        make_light_entry(
            name="Hall", schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW
        ),
    )
    await settle(hass)

    assert hass.states.get(VIRTUAL).state == "off"
    state = hass.states.get(EVENTS)
    assert state.attributes["event_type"] == EVENT_TURNED_OFF
    assert state.attributes["reason"] == REASON_SCHEDULE_END


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_timer_finishes_at_standby(hass, freezer) -> None:
    """A raised standby light's timer finishes at standby, not off."""
    records = await _setup(
        hass,
        make_scheduled_light_entry(
            name="Hall",
            schedule=SCHED,
            outside={CONF_TURN_OFF_TIMEOUT: 30},
            inside={
                CONF_TURN_OFF_TIMEOUT: 30,
                CONF_OCCUPANCY_SENSOR: OCC,
                CONF_AUTO_ON_BRIGHTNESS: 100,
                CONF_STANDBY_BRIGHTNESS: 20,
            },
        ),
        binary_sensor__occ="off",
        binary_sensor__sched="on",
    )
    assert hass.states.get(EVENTS).attributes["reason"] == REASON_STARTUP
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)

    await tick(hass, freezer, 31)

    assert [r["event_type"] for r in records] == [EVENT_TURNED_ON, EVENT_TURNED_OFF]
    assert records[0]["reason"] == REASON_OCCUPANCY
    assert records[1] == _turned_off(REASON_TIMER, standby=True)
    assert hass.states.get(VIRTUAL).attributes["brightness"] == 51


async def _unload_and_switch_off(hass, entry, state: str = "off") -> None:
    """Take the entry down and change the member, as happens while HA is down.

    The Events entity restores its last event at the restart, which the
    records list first.
    """
    assert await hass.config_entries.async_unload(entry.entry_id)
    await settle(hass)
    hass.states.async_set(REAL, state, {"restored": True} if state != "off" else {})
    await settle(hass)


@pytest.mark.asyncio
async def test_a_restart_finding_the_lights_off_ends_the_on_period(hass) -> None:
    """A light switched off while Home Assistant was down is found off at the
    restart: its on-period ended, which consumers are told."""
    entry = make_light_entry(name="Hall", timeout=60)
    records = await _setup(hass, entry)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on", {"brightness": 200})
    await settle(hass)
    assert [r["event_type"] for r in records] == [EVENT_TURNED_ON]
    del records[:]

    await _unload_and_switch_off(hass, entry)
    await restart_entries(hass, entry)

    assert hass.states.get(VIRTUAL).state == "off"
    assert records[1:] == [_turned_off(REASON_STARTUP)]


@pytest.mark.asyncio
async def test_a_restart_mid_warning_finding_the_lights_off_ends_the_on_period(
    hass, freezer
) -> None:
    """Landing mid-warning with the lights off is the same end, not a
    cancelled warning."""
    entry = make_light_entry(
        name="Hall", timeout=60, occupancy=OCC, warn_duration=15, warn_brightness=100
    )
    records = await _setup(hass, entry, binary_sensor__occ="off")
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(REAL, "on", {"brightness": 255})
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    await tick(hass, freezer, 61)
    assert hass.states.get(VIRTUAL).attributes["molight_state"] == "warn"
    del records[:]

    await _unload_and_switch_off(hass, entry)
    await restart_entries(hass, entry)

    assert hass.states.get(VIRTUAL).state == "off"
    assert hass.states.get(VIRTUAL).attributes["warning_active"] is False
    assert records[1:] == [_turned_off(REASON_STARTUP)]


@pytest.mark.asyncio
@pytest.mark.parametrize("late", ["off", "on"])
async def test_an_unreadable_member_at_a_restart_settles_the_on_period(
    hass, late: str
) -> None:
    """A member unreadable at the restart proves nothing yet: its first
    report does. Off ends the on-period; on continues it."""
    entry = make_light_entry(name="Hall", timeout=60)
    records = await _setup(hass, entry)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on", {"brightness": 200})
    await settle(hass)
    del records[:]
    last_on_physical = hass.states.get(VIRTUAL).attributes["last_on_physical"]
    await _unload_and_switch_off(hass, entry, "unavailable")
    await restart_entries(hass, entry)
    assert hass.states.get(VIRTUAL).state == "off"
    assert records[1:] == []

    hass.states.async_set(REAL, late, {"brightness": 200} if late == "on" else {})
    await settle(hass)

    assert hass.states.get(VIRTUAL).state == late
    if late == "off":
        assert records[1:] == [_turned_off(REASON_STARTUP)]
    else:
        # Adopted as the seed would have: no turn-on, by nobody.
        assert records[1:] == []
        attributes = hass.states.get(VIRTUAL).attributes
        assert attributes["last_on_physical"] == last_on_physical


async def _before_the_seed(hass, entry) -> list[dict]:
    """Restart up to where the light loaded and Home Assistant is still starting."""
    await restart_entries(hass, entry, started=False)
    await settle(hass)
    return record_events(hass, EVENTS)


async def _command(hass, service: str, **data) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": VIRTUAL, **data}, blocking=True
    )
    await settle(hass)


def _ended(hass, records: list[dict]) -> tuple:
    """Return the events sent, and the light's state with why it is off."""
    state = hass.states.get(VIRTUAL)
    return records, state.state, state.attributes["turned_off_by"]


@pytest.mark.asyncio
@pytest.mark.parametrize("commands", [["turn_off"], ["turn_off", "turn_off"]])
async def test_turn_off_before_the_seed_ends_the_restored_on_period(
    hass, commands: list[str]
) -> None:
    await add_real(hass, RealLight("real_1"))
    entry = make_light_entry(name="Hall")
    await setup_entries(hass, entry)
    await _command(hass, "turn_on")

    records = await _before_the_seed(hass, entry)
    for command in commands:
        await _command(hass, command)
    ended = ([_turned_off(REASON_VIRTUAL)], "off", REASON_VIRTUAL)
    assert _ended(hass, records) == ended
    await finish_startup(hass)
    await settle(hass)

    assert _ended(hass, records) == ended


@pytest.mark.asyncio
async def test_turn_off_before_the_seed_of_a_light_restored_off(hass) -> None:
    """No on-period ended, so there is nothing to tell."""
    await add_real(hass, RealLight("real_1"))
    entry = make_light_entry(name="Hall")
    await setup_entries(hass, entry)

    records = await _before_the_seed(hass, entry)
    await _command(hass, "turn_off")
    await finish_startup(hass)
    await settle(hass)

    assert _ended(hass, records) == ([], "off", None)


@pytest.mark.asyncio
async def test_turn_off_before_the_seed_after_a_turn_on(hass) -> None:
    """The turn-on continued the restored on-period, which the off then ends."""
    await add_real(hass, RealLight("real_1"))
    entry = make_light_entry(name="Hall")
    await setup_entries(hass, entry)
    await _command(hass, "turn_on")

    records = await _before_the_seed(hass, entry)
    await _command(hass, "turn_on", brightness=90)
    await _command(hass, "turn_off")
    await finish_startup(hass)
    await settle(hass)

    assert _offs(records) == [_turned_off(REASON_VIRTUAL)]


class _SlowSelect(RealSelect):
    """A select that takes as long over an option as the test says."""

    release: asyncio.Event | None = None

    async def async_select_option(self, option: str) -> None:
        if self.release is not None:
            await self.release.wait()
        await super().async_select_option(option)


@pytest.mark.asyncio
@pytest.mark.parametrize("was_on", [True, False])
async def test_turn_off_while_a_turn_on_before_the_seed_waits_for_its_selection(
    hass, was_on: bool
) -> None:
    """Only a light that was on at the restart had an on-period to end."""
    scene = _SlowSelect("scene", "Cozy")
    await add_real(hass, RealLight("real_1"), scene)
    entry = make_light_entry(
        name="Hall",
        turn_on_selection_entities=["select.scene"],
        turn_on_selection_option="Cozy",
    )
    await setup_entries(hass, entry)
    if was_on:
        await _command(hass, "turn_on")

    records = await _before_the_seed(hass, entry)
    scene.release = asyncio.Event()
    # A turn-on selects only while its real lights are off.
    await hass.services.async_call("light", "turn_off", {"entity_id": REAL}, True)
    turn_on = hass.async_create_task(
        hass.services.async_call("light", "turn_on", {"entity_id": VIRTUAL}, True)
    )
    for _ in range(50):
        await asyncio.sleep(0)
    assert not turn_on.done()
    await hass.services.async_call("light", "turn_off", {"entity_id": VIRTUAL}, True)
    scene.release.set()
    await turn_on
    await finish_startup(hass)
    await settle(hass)

    assert hass.states.get(REAL).state == "off"
    assert hass.states.get(VIRTUAL).state == "off"
    assert _offs(records) == ([_turned_off(REASON_VIRTUAL)] if was_on else [])


@pytest.mark.asyncio
async def test_turn_off_before_the_seed_during_the_off_warning(hass, freezer) -> None:
    await add_real(hass, RealLight("real_1"))
    entry = make_light_entry(
        name="Hall", timeout=60, warn_duration=15, warn_brightness=30
    )
    await setup_entries(hass, entry)
    await _command(hass, "turn_on")
    await tick(hass, freezer, 61)
    assert hass.states.get(VIRTUAL).attributes["molight_state"] == "warn"

    records = await _before_the_seed(hass, entry)
    await _command(hass, "turn_off")
    await finish_startup(hass)
    await settle(hass)

    assert _ended(hass, records) == (
        [_turned_off(REASON_VIRTUAL)],
        "off",
        REASON_VIRTUAL,
    )


@pytest.mark.asyncio
async def test_turn_off_before_the_seed_at_standby(hass) -> None:
    await add_real(hass, RealLight("real_1"))
    entry = make_scheduled_light_entry(
        name="Hall",
        schedule=SCHED,
        inside={CONF_TURN_OFF_TIMEOUT: 60, CONF_STANDBY_BRIGHTNESS: 20},
    )
    hass.states.async_set(SCHED, "on")
    await setup_entries(hass, entry)
    await settle(hass)
    assert hass.states.get(VIRTUAL).attributes["molight_state"] == "standby"

    records = await _before_the_seed(hass, entry)
    await _command(hass, "turn_off")
    await finish_startup(hass)
    await settle(hass)

    assert _ended(hass, records) == (
        [_turned_off(REASON_VIRTUAL)],
        "off",
        REASON_VIRTUAL,
    )


@pytest.mark.asyncio
async def test_turn_off_after_the_seed_with_the_member_unreadable(hass) -> None:
    entry = make_light_entry(name="Hall", timeout=60)
    records = await _setup(hass, entry)
    await _lit_virtually(hass)
    await _unload_and_switch_off(hass, entry, "unavailable")
    await restart_entries(hass, entry)
    del records[:]
    await _command(hass, "turn_off")
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert _offs(records) == [_turned_off(REASON_VIRTUAL)]


@pytest.mark.asyncio
async def test_a_restart_finding_the_lights_off_at_standby_puts_them_back(
    hass,
) -> None:
    """A light at standby that was switched off while Home Assistant
    was down: standby ended, and the startup puts the lights back."""
    entry = make_scheduled_light_entry(
        name="Hall",
        schedule=SCHED,
        inside={CONF_TURN_OFF_TIMEOUT: 60, CONF_STANDBY_BRIGHTNESS: 20},
    )
    records = await _setup(hass, entry, binary_sensor__sched="on")
    assert hass.states.get(VIRTUAL).attributes["molight_state"] == "standby"
    hass.states.async_set(REAL, "on", {"brightness": 51})
    await settle(hass)
    del records[:]

    await _unload_and_switch_off(hass, entry)
    await restart_entries(hass, entry)

    assert hass.states.get(VIRTUAL).attributes["molight_state"] == "standby"
    assert [(r["event_type"], r["reason"], r["standby"]) for r in records[1:]] == [
        (EVENT_TURNED_OFF, REASON_STARTUP, False),
        (EVENT_TURNED_ON, REASON_STARTUP, True),
    ]
