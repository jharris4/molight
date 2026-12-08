"""Entities a virtual light uses that are deleted or disabled while it runs.

Such an entity leaves the state machine and can never report again. Startup
counts a missing keep-on entity as not holding, a missing door as closed, a
missing occupancy or maintain occupancy sensor as clear and a missing real light as
not there; the same
has to hold when the entity goes missing at runtime, or it would keep its
last known value until the next restart.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_NAME,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    DOMAIN,
    DOOR_MODE_OPEN,
    DOOR_MODE_OPEN_CLOSE,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_OCCUPANCY,
    EVENT_TURNED_OFF,
    ILLUMINANCE_MODE_CONTROL,
    ILLUMINANCE_MODE_GATE_ONLY,
    REASON_GONE,
    RELOAD_GRACE,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_TURN_OFF,
    STATE_ACTIVE,
    STATE_COUNTDOWN,
    STATE_IDLE,
    STATE_OCCUPIED,
)
from tests.conftest import (
    finish_startup,
    light_targets,
    make_light_entry,
    record_service_calls,
    remove_unregistered,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import record_events
from tests.real_entities import (
    RealBinary,
    RealLight,
    RealLux,
    RealToggle,
    add_real,
    add_real_with_entry,
    start_slow_entity_id_change,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import Event, HomeAssistant

VIRTUAL = "light.matrix_light"
EVENTS = "event.matrix_light_events"
MEMBER = "light.real_1"
INPUT = "binary_sensor.input"
# How an entity leaves: its registry entry deleted or disabled, or, for an
# entity that never had one, its state removed.
GONE = ["deleted", "disabled", "unregistered"]


async def provide(
    hass: HomeAssistant, how: str, entity: RealBinary | RealToggle | RealLight
) -> None:
    """Add the entity for real, or as a bare state when it is to be unregistered."""
    if how != "unregistered":
        await add_real(hass, entity)
    elif isinstance(entity, RealLight):
        hass.states.async_set(
            entity.entity_id,
            "on" if entity.is_on else "off",
            {"brightness": entity.brightness} if entity.is_on else {},
        )
    else:
        hass.states.async_set(entity.entity_id, "on" if entity.is_on else "off")


async def remove(hass: HomeAssistant, how: str, entity_id: str) -> None:
    """Make the entity leave Home Assistant."""
    registry = er.async_get(hass)
    if how == "deleted":
        registry.async_remove(entity_id)
    elif how == "disabled":
        registry.async_update_entity(
            entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
    else:
        await remove_unregistered(hass, entity_id)
    await settle(hass)
    assert hass.states.get(entity_id) is None


async def tick(hass: HomeAssistant, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await settle(hass)


def attrs(hass: HomeAssistant) -> dict:
    return hass.states.get(VIRTUAL).attributes


async def turn_on(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(MEMBER, "on", {"brightness": 255})
    await settle(hass)


async def expect_fresh_timer(hass: HomeAssistant, freezer) -> None:
    """The light, no longer held, runs one full timeout of 60 s and turns off."""
    await tick(hass, freezer, 59)
    assert hass.states.get(VIRTUAL).state == "on"
    await tick(hass, freezer, 2)
    assert hass.states.get(VIRTUAL).state == "off"
    assert attrs(hass)["last_off_manual"] is None


@pytest.mark.parametrize("how", GONE)
async def test_keep_on_entity_that_goes_missing_stops_holding(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, how: str
) -> None:
    """A keep-on entity that was on when it left no longer holds the light."""
    await provide(hass, how, RealBinary("input", on=True))
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(keep_on_entities=[INPUT], timeout=60))
    await turn_on(hass)
    assert attrs(hass)["auto_off_held"] is True
    await tick(hass, freezer, 3600)
    assert hass.states.get(VIRTUAL).state == "on"

    await remove(hass, how, INPUT)
    assert attrs(hass)["auto_off_held"] is False
    assert attrs(hass)["molight_state"] == STATE_ACTIVE
    await expect_fresh_timer(hass, freezer)


@pytest.mark.parametrize("outage", [False, True], ids=["open", "unavailable"])
@pytest.mark.parametrize("how", GONE)
async def test_open_door_that_goes_missing_counts_as_closed(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, how: str, outage: bool
) -> None:
    """An Open & close door that left while open stops holding the light, also
    when it left during an outage that would have counted it closed later."""
    await provide(hass, how, RealBinary("input"))
    hass.states.async_set(MEMBER, "off")
    await setup_entries(
        hass,
        make_light_entry(door=INPUT, door_mode=DOOR_MODE_OPEN_CLOSE, timeout=60),
    )
    hass.states.async_set(INPUT, "on")
    await settle(hass)
    hass.states.async_set(MEMBER, "on", {"brightness": 255})
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED
    if outage:
        hass.states.async_set(INPUT, "unavailable")
        await settle(hass)
        await tick(hass, freezer, 30)
    else:
        await tick(hass, freezer, 3600)

    await remove(hass, how, INPUT)
    assert attrs(hass)["molight_state"] == STATE_ACTIVE
    await expect_fresh_timer(hass, freezer)


async def first_reading_while_open_door_awaits_its_reload(
    hass: HomeAssistant, freezer, role: str
) -> None:
    """A first illuminance or schedule reading while an unregistered door
    that stood open has its grace to come back still honors a manual off."""
    source = {"illuminance": "binary_sensor.illum", "schedule": "binary_sensor.sched"}[
        role
    ]
    config = {
        "illuminance": {"illuminance": source},
        "schedule": {"schedule": source, "schedule_mode": SCHEDULE_MODE_GATE_TURN_OFF},
    }[role]
    await provide(hass, "unregistered", RealBinary("input"))
    hass.states.async_set(MEMBER, "off")
    await setup_entries(
        hass, make_light_entry(door=INPUT, door_mode=DOOR_MODE_OPEN_CLOSE, **config)
    )
    hass.states.async_set(INPUT, "on")
    await settle(hass)
    await turn_on(hass)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "off"

    hass.states.async_remove(INPUT)
    await settle(hass)
    hass.states.async_set(source, "off" if role == "illuminance" else "on")
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "off"
    await tick(hass, freezer, RELOAD_GRACE)
    assert hass.states.get(VIRTUAL).state == "off"
    assert attrs(hass)["molight_state"] == STATE_IDLE


async def test_first_illuminance_reading_while_open_door_awaits_its_reload(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    await first_reading_while_open_door_awaits_its_reload(hass, freezer, "illuminance")


@pytest.mark.regular_virtual_light_only
async def test_first_schedule_reading_while_open_door_awaits_its_reload(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    await first_reading_while_open_door_awaits_its_reload(hass, freezer, "schedule")


@pytest.mark.parametrize("how", GONE)
@pytest.mark.parametrize("role", ["occupancy", "maintain"])
async def test_sensor_that_goes_missing_counts_as_clear(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, how: str, role: str
) -> None:
    """An occupancy or maintain occupancy sensor that left while on stops holding the
    light.

    The person may still be there, so the light gets a full timeout, as a
    restart would give it.
    """
    await provide(hass, how, RealBinary("input", on=True))
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(**{role: INPUT}, timeout=60))
    await turn_on(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED
    await tick(hass, freezer, 3600)

    await remove(hass, how, INPUT)
    assert attrs(hass)["molight_state"] == STATE_ACTIVE
    await expect_fresh_timer(hass, freezer)


@pytest.mark.parametrize("manual_off", [False, True], ids=["closed", "manual_off"])
@pytest.mark.parametrize("mode", [DOOR_MODE_OPEN, DOOR_MODE_OPEN_CLOSE])
@pytest.mark.parametrize("how", GONE)
async def test_door_back_open_after_going_missing_is_a_first_sighting(
    hass: HomeAssistant,
    virtual_light_behavior_variant,
    how: str,
    mode: str,
    manual_off: bool,
) -> None:
    """A door that comes back open is seen as at startup: no opening for an
    On open door, and presence for an Open & close one unless a manual off
    stands."""
    await provide(hass, how, RealBinary("input"))
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(door=INPUT, door_mode=mode))
    if manual_off:
        hass.states.async_set(INPUT, "on")
        await settle(hass)
        assert hass.states.get(VIRTUAL).state == "on"
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        await settle(hass)

    await remove(hass, how, INPUT)
    if how == "disabled":
        er.async_get(hass).async_update_entity(INPUT, disabled_by=None)
    hass.states.async_set(INPUT, "on")
    await settle(hass)
    lit = mode == DOOR_MODE_OPEN_CLOSE and not manual_off
    assert hass.states.get(VIRTUAL).state == ("on" if lit else "off")


async def test_sensor_that_remains_keeps_holding_when_another_goes_missing(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """Only the missing sensor stops counting: the maintain occupancy sensor still
    holds."""
    hass.states.async_set(INPUT, "on")
    hass.states.async_set("binary_sensor.desk", "on")
    hass.states.async_set(MEMBER, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=INPUT, maintain="binary_sensor.desk", timeout=60),
    )
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED

    await remove(hass, "unregistered", INPUT)
    await tick(hass, freezer, 3600)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED

    hass.states.async_set("binary_sensor.desk", "off")
    await settle(hass)
    await tick(hass, freezer, 61)
    assert hass.states.get(VIRTUAL).state == "off"


async def test_occupancy_sensor_that_comes_back_is_read_again(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """A sensor enabled again, still on, holds the light as when first seen."""
    hass.states.async_set(INPUT, "on")
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(occupancy=INPUT, timeout=60))
    await settle(hass)
    await remove(hass, "unregistered", INPUT)
    assert attrs(hass)["molight_state"] == STATE_ACTIVE

    hass.states.async_set(INPUT, "on")
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED
    await tick(hass, freezer, 3600)
    assert hass.states.get(VIRTUAL).state == "on"


async def test_registered_entity_without_a_state_keeps_its_last_value(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """An enabled, registered entity that lost its state may yet load again."""
    er.async_get(hass).async_get_or_create(
        "binary_sensor", "test", "input", suggested_object_id="input"
    )
    hass.states.async_set(INPUT, "on")
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(keep_on_entities=[INPUT], timeout=60))
    await turn_on(hass)

    hass.states.async_remove(INPUT)
    await settle(hass)
    assert attrs(hass)["auto_off_held"] is True
    await tick(hass, freezer, 3600)
    assert hass.states.get(VIRTUAL).state == "on"


@pytest.mark.parametrize("role", ["keep_on", "door", "occupancy", "maintain"])
async def test_entity_slow_to_return_after_an_entity_id_change_has_not_gone_missing(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, role: str
) -> None:
    """An entity between its former entity ID and the new one still holds the light."""
    sensor = RealBinary("input", on=True)
    await add_real(hass, sensor)
    hass.states.async_set(MEMBER, "on", {"brightness": 255})
    await setup_entries(
        hass,
        make_light_entry(
            timeout=60,
            **{
                "keep_on": {"keep_on_entities": [INPUT]},
                "door": {"door": INPUT, "door_mode": DOOR_MODE_OPEN_CLOSE},
                "occupancy": {"occupancy": INPUT},
                "maintain": {"maintain": INPUT},
            }[role],
        ),
    )
    await settle(hass)
    before = dict(attrs(hass))
    assert before["auto_off_held"] is (role == "keep_on")
    assert before["molight_state"] == (
        STATE_ACTIVE if role == "keep_on" else STATE_OCCUPIED
    )

    await start_slow_entity_id_change(hass, sensor, "binary_sensor.new_id")
    assert hass.states.get(INPUT) is None
    assert dict(attrs(hass)) == before

    sensor.added_gate.set()
    await settle(hass)
    assert attrs(hass)["auto_off_held"] is before["auto_off_held"]
    assert attrs(hass)["molight_state"] == before["molight_state"]
    await tick(hass, freezer, 3600)
    assert hass.states.get(VIRTUAL).state == "on"


# ---------------------------------------------------------------------------
# Real lights
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["deleted", "disabled"])
async def test_missing_real_light_does_not_block_a_physical_off(
    hass: HomeAssistant, virtual_light_behavior_variant, how: str
) -> None:
    """Turning the last real light off turns the light off: the other is gone."""
    await add_real(hass, RealLight("real_2", on=True))
    hass.states.async_set(MEMBER, "on", {"brightness": 200})
    await setup_entries(
        hass, make_light_entry(lights=[MEMBER, "light.real_2"], timeout=600)
    )
    await settle(hass)

    await remove(hass, how, "light.real_2")
    assert hass.states.get(VIRTUAL).state == "on"
    hass.states.async_set(MEMBER, "off")
    await settle(hass)
    state = hass.states.get(VIRTUAL)
    assert state.state == "off"
    assert state.attributes["last_off_manual"] is not None


@pytest.mark.parametrize("how", GONE)
async def test_light_whose_last_lit_real_light_goes_missing_is_off(
    hass: HomeAssistant, virtual_light_behavior_variant, how: str
) -> None:
    """With its only lit real light gone, the light is off, not turned off.

    The other real light is not commanded, no manual off is recorded, and
    the off is recorded as gone.
    """
    await provide(hass, how, RealLight("real_2", on=True))
    hass.states.async_set(MEMBER, "off")
    hass.states.async_set(INPUT, "on")
    await setup_entries(
        hass,
        make_light_entry(lights=[MEMBER, "light.real_2"], maintain=INPUT, timeout=60),
    )
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED

    calls = record_service_calls(hass)
    records = record_events(hass, EVENTS)
    await remove(hass, how, "light.real_2")
    state = hass.states.get(VIRTUAL)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["last_off_manual"] is None
    assert light_targets(calls, "turn_off") == light_targets(calls, "turn_on") == []
    assert [r["reason"] for r in records if r["event_type"] == EVENT_TURNED_OFF] == [
        REASON_GONE
    ]


@pytest.mark.parametrize("how", GONE)
async def test_light_stays_on_when_an_off_or_spare_real_light_goes_missing(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, how: str
) -> None:
    """A real light leaving changes nothing while another is still lit."""
    await provide(hass, how, RealLight("real_2", on=True))
    await provide(hass, how, RealLight("real_3"))
    hass.states.async_set(MEMBER, "on", {"brightness": 200})
    await setup_entries(
        hass,
        make_light_entry(lights=[MEMBER, "light.real_2", "light.real_3"], timeout=60),
    )
    await settle(hass)

    await tick(hass, freezer, 30)
    await remove(hass, how, "light.real_2")
    await remove(hass, how, "light.real_3")
    assert attrs(hass)["molight_state"] == STATE_ACTIVE
    # The running timer was left alone.
    await tick(hass, freezer, 31)
    assert hass.states.get(VIRTUAL).state == "off"


@pytest.mark.regular_virtual_light_only
async def test_real_light_going_missing_does_not_cancel_a_blink_off(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """Real lights blinked off for an effect stage are not a light that went off."""
    first = RealLight("real_1", on=True)
    second = RealLight("real_2", on=True)
    await add_real(hass, first, second)
    await setup_entries(
        hass,
        make_light_entry(
            lights=[MEMBER, "light.real_2"],
            timeout=60,
            effect_duration=5,
            effect_brightness=0,
            warn_duration=5,
        ),
    )
    await settle(hass)
    await tick(hass, freezer, 61)
    assert attrs(hass)["molight_state"] == "effect"
    assert not first.is_on
    assert not second.is_on

    await remove(hass, "deleted", "light.real_2")
    assert attrs(hass)["molight_state"] == "effect"
    await tick(hass, freezer, 6)
    assert attrs(hass)["molight_state"] == "warn"
    assert first.is_on


@pytest.mark.regular_virtual_light_only
async def test_follow_light_whose_real_light_goes_missing_stays_off_in_its_window(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """Inside a follow window too, and the remaining real light is not turned on
    again."""
    marker = "2026-01-14T09:00:00-08:00"
    hass.states.async_set("binary_sensor.sched", "on", {"current_window_start": marker})
    hass.states.async_set(MEMBER, "off")
    hass.states.async_set("light.real_2", "on", {"brightness": 200})
    await setup_entries(
        hass,
        make_light_entry(
            lights=[MEMBER, "light.real_2"],
            schedule="binary_sensor.sched",
            schedule_mode=SCHEDULE_MODE_FOLLOW,
        ),
    )
    await settle(hass)
    calls = record_service_calls(hass)

    await remove(hass, "unregistered", "light.real_2")
    state = hass.states.get(VIRTUAL)
    assert state.state == "off"
    assert state.attributes["schedule_window_start"] == marker
    assert light_targets(calls, "turn_on") == []


async def test_disabled_real_light_is_owed_nothing_after_a_restart(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """A warning interrupted by a restart is not kept open for a disabled light.

    A real light that cannot be read at startup is owed the pre-warning look
    until it reports; one that is disabled never will.
    """
    first = RealLight("real_1", on=True, brightness=200)
    second = RealLight("real_2", on=True, brightness=200)
    await add_real(hass, first, second)
    entry = make_light_entry(
        lights=[MEMBER, "light.real_2"],
        timeout=60,
        warn_duration=30,
        warn_brightness=20,
    )
    await setup_entries(hass, entry)
    await settle(hass)
    await tick(hass, freezer, 61)
    assert attrs(hass)["molight_state"] == "warn"

    # While Home Assistant is down, one real light is turned off and the
    # other leaves for good.
    await restart_entries(hass, entry, started=False)
    assert attrs(hass)["warning_active"] is True
    await first.async_turn_off()
    await remove(hass, "disabled", "light.real_2")
    await finish_startup(hass)
    await settle(hass)

    state = hass.states.get(VIRTUAL)
    assert state.state == "off"
    assert state.attributes["warning_active"] is False
    assert state.attributes["pre_warn_brightness"] is None


async def test_occupancy_sensor_that_comes_back_lights_an_off_light(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """An occupied sensor enabled again is new to a light that went off."""
    member = RealLight("real_1")
    await add_real(hass, member)
    hass.states.async_set(INPUT, "on")
    await setup_entries(hass, make_light_entry(occupancy=INPUT, timeout=60))
    await settle(hass)
    assert member.is_on
    await remove(hass, "unregistered", INPUT)
    await tick(hass, freezer, 61)
    assert hass.states.get(VIRTUAL).state == "off"
    assert not member.is_on

    hass.states.async_set(INPUT, "on")
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED
    assert member.is_on


async def test_real_light_still_owed_a_restore_goes_missing(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """What a restart owes an unreadable member ends when it is deleted."""
    first = RealLight("real_1", on=True, brightness=200)
    second = RealLight("real_2", on=True, brightness=200)
    await add_real(hass, first, second)
    entry = make_light_entry(
        lights=[MEMBER, "light.real_2"],
        timeout=60,
        warn_duration=30,
        warn_brightness=20,
    )
    await setup_entries(hass, entry)
    await settle(hass)
    await tick(hass, freezer, 61)
    assert attrs(hass)["molight_state"] == "warn"

    await restart_entries(hass, entry, started=False)
    await first.async_turn_off()
    second._attr_available = False
    second.async_write_ha_state()
    await finish_startup(hass)
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "off"
    assert attrs(hass)["warning_active"] is True

    await remove(hass, "deleted", "light.real_2")
    assert attrs(hass)["warning_active"] is False
    assert attrs(hass)["pre_warn_brightness"] is None


async def test_real_light_going_missing_does_not_cancel_a_waiting_resend(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """A turn-on waiting for its selection still lights the lights that remain.

    One real light comes back off and is being sent the settings again,
    behind a slow select call, when the lit one is deleted.
    """
    started = asyncio.Event()
    release = asyncio.Event()

    async def select_option(call) -> None:
        started.set()
        await release.wait()

    hass.services.async_register("select", "select_option", select_option)
    hass.states.async_set("select.preset", "Cozy", {"options": ["Cozy"]})
    first = RealLight("real_1", on=True)
    second = RealLight("real_2", on=True)
    await add_real(hass, first, second)
    await setup_entries(
        hass,
        make_light_entry(
            lights=[MEMBER, "light.real_2"],
            timeout=60,
            turn_on_selection_entities=["select.preset"],
            turn_on_selection_option="Cozy",
        ),
    )
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_ACTIVE

    # The second real light reboots and comes back off.
    second._attr_available = False
    second.async_write_ha_state()
    await settle(hass)
    second._attr_available = True
    second._attr_is_on = False
    second.async_write_ha_state()
    await asyncio.wait_for(started.wait(), 1)

    er.async_get(hass).async_remove(MEMBER)
    for _ in range(10):
        await asyncio.sleep(0)
    assert hass.states.get(MEMBER) is None
    assert hass.states.get(VIRTUAL).state == "on"

    release.set()
    await settle(hass)
    assert second.is_on
    assert hass.states.get(VIRTUAL).state == "on"
    assert attrs(hass)["last_off_manual"] is None


@pytest.mark.parametrize("others", ["none", "off", "lit"])
async def test_light_whose_last_lit_real_lights_entry_is_disabled_is_off(
    hass: HomeAssistant, virtual_light_behavior_variant, others: str
) -> None:
    """Disabling the entry of the only lit real light ends the on-period.

    Its placeholder hides that it was lit. Presence that only maintains
    cannot start a light, so the real light stays off when it is enabled
    again; another real light that is lit keeps the virtual light on.
    """
    boots_on = True
    hardware = await add_real_with_entry(
        hass, lambda: RealLight("real_1", on=boots_on, brightness=200)
    )
    other = RealLight("real_2", on=others == "lit")
    lights = [MEMBER]
    if others != "none":
        await add_real(hass, other)
        lights.append("light.real_2")
    hass.states.async_set(INPUT, "on")
    await setup_entries(hass, make_light_entry(lights=lights, maintain=INPUT))
    await settle(hass)
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED
    calls = record_service_calls(hass)

    await hass.config_entries.async_set_disabled_by(
        hardware.entry_id, ConfigEntryDisabler.USER
    )
    await settle(hass)
    member_state = hass.states.get(MEMBER)
    # No state from Home Assistant 2026.11, the unavailable placeholder before it.
    assert member_state is None or member_state.state == "unavailable"
    assert hass.states.get(VIRTUAL).state == ("on" if others == "lit" else "off")
    assert attrs(hass)["last_off_manual"] is None
    assert calls == []

    boots_on = False
    await hass.config_entries.async_set_disabled_by(hardware.entry_id, None)
    await settle(hass)
    # Lit, the virtual light sends the one that missed its command back on.
    assert hass.states.get(MEMBER).state == ("on" if others == "lit" else "off")
    assert other.is_on == (others == "lit")


@pytest.mark.parametrize("how", ["deleted", "disabled"])
async def test_lit_real_light_that_goes_missing_during_an_outage_is_off(
    hass: HomeAssistant, virtual_light_behavior_variant, how: str
) -> None:
    """A real light deleted while unavailable is judged as it was last read."""
    member = RealLight("real_1", on=True)
    await add_real(hass, member)
    await setup_entries(hass, make_light_entry(lights=[MEMBER], timeout=60))
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "on"

    member._attr_available = False
    member.async_write_ha_state()
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "on"
    await remove(hass, how, MEMBER)
    assert hass.states.get(VIRTUAL).state == "off"
    assert attrs(hass)["last_off_manual"] is None


async def test_real_lights_entry_reloading_is_sent_the_light_again(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """An entry that reloads, not disabled, comes back to a light still on."""
    boots_on = True
    hardware = await add_real_with_entry(
        hass, lambda: RealLight("real_1", on=boots_on, brightness=200)
    )
    hass.states.async_set(INPUT, "on")
    await setup_entries(hass, make_light_entry(lights=[MEMBER], maintain=INPUT))
    await settle(hass)

    boots_on = False
    assert await hass.config_entries.async_reload(hardware.entry_id)
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "on"
    assert hass.states.get(MEMBER).state == "on"


async def reload_unregistered(hass: HomeAssistant, freezer, entity_id: str) -> None:
    """Remove a registry-less entity and add it back, as its integration's reload."""
    state = hass.states.get(entity_id)
    hass.states.async_remove(entity_id)
    await settle(hass)
    await tick(hass, freezer, 1)
    hass.states.async_set(entity_id, state.state, state.attributes)
    await settle(hass)


@pytest.mark.parametrize("role", ["occupancy", "maintain", "keep_on", "door"])
async def test_unregistered_sensor_reloading_keeps_holding(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, role: str
) -> None:
    """A sensor with no registry entry that reloads has not gone missing."""
    hass.states.async_set(INPUT, "on")
    hass.states.async_set(MEMBER, "off")
    config = {
        "occupancy": {"occupancy": INPUT},
        "maintain": {"maintain": INPUT},
        "keep_on": {"keep_on_entities": [INPUT]},
        "door": {"door": INPUT, "door_mode": DOOR_MODE_OPEN_CLOSE},
    }[role]
    await setup_entries(hass, make_light_entry(**config, timeout=60))
    await turn_on(hass)
    held = attrs(hass)["molight_state"], attrs(hass)["auto_off_held"]
    seen: set[tuple[str, bool]] = set()

    @callback
    def _record(event: Event) -> None:
        if event.data["entity_id"] == VIRTUAL:
            new = event.data["new_state"].attributes
            seen.add((new["molight_state"], new["auto_off_held"]))

    unsub = hass.bus.async_listen(EVENT_STATE_CHANGED, _record)

    await reload_unregistered(hass, freezer, INPUT)
    await tick(hass, freezer, 3600)
    unsub()
    assert hass.states.get(VIRTUAL).state == "on"
    assert seen <= {held}


async def test_unregistered_real_light_reloading_keeps_its_timer(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """A real light with no registry entry that reloads is not a new turn-on."""
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(timeout=60))
    await turn_on(hass)
    await tick(hass, freezer, 30)
    timestamp = attrs(hass)["last_on_physical"]

    await reload_unregistered(hass, freezer, MEMBER)
    assert attrs(hass)["molight_state"] == STATE_ACTIVE
    assert attrs(hass)["last_on_physical"] == timestamp
    await tick(hass, freezer, 28)
    assert hass.states.get(VIRTUAL).state == "on"
    await tick(hass, freezer, 2)
    assert hass.states.get(VIRTUAL).state == "off"


async def test_unregistered_entity_removed_again_is_judged_once(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """Reloads leave nothing behind, and a removal that stays is judged once."""
    hass.states.async_set(INPUT, "on")
    hass.states.async_set(MEMBER, "off")
    await setup_entries(hass, make_light_entry(keep_on_entities=[INPUT], timeout=60))
    await turn_on(hass)
    light = hass.data["entity_components"]["light"].get_entity(VIRTUAL)
    cleanups = len(light._on_remove)
    for _ in range(3):
        await reload_unregistered(hass, freezer, INPUT)
    await tick(hass, freezer, RELOAD_GRACE)
    assert len(light._on_remove) == cleanups
    assert light._gone._pending == {}

    hass.states.async_remove(INPUT)
    await settle(hass)
    await tick(hass, freezer, RELOAD_GRACE - 1)
    assert attrs(hass)["auto_off_held"] is True
    await tick(hass, freezer, 1)
    assert attrs(hass)["auto_off_held"] is False
    assert light._gone._pending == {}
    await expect_fresh_timer(hass, freezer)


@pytest.mark.parametrize("role", ["occupancy", "maintain", "keep_on", "door"])
async def test_sensor_whose_entry_is_disabled_stops_holding(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, role: str
) -> None:
    """Disabling a Virtual Occupancy Sensor's entry is no outage either.

    An entry that merely reloads leaves the same placeholder for a moment,
    and that one still holds the light.
    """
    motion = RealBinary("motion", on=True)
    member = RealLight("real_1", on=True)
    await add_real(hass, motion, member)
    sensor = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Room Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    presence = "binary_sensor.room_occupancy"
    reference = {
        "keep_on": {"keep_on_entities": [presence]},
        "door": {"door": presence, "door_mode": DOOR_MODE_OPEN_CLOSE},
    }.get(role, {role: presence})
    await setup_entries(hass, sensor, make_light_entry(**reference, timeout=60))
    await settle(hass)
    held = dict(attrs(hass))
    assert held["auto_off_held"] is (role == "keep_on")
    assert held["molight_state"] == (
        STATE_ACTIVE if role == "keep_on" else STATE_OCCUPIED
    )

    await hass.config_entries.async_unload(sensor.entry_id)
    await settle(hass)
    assert hass.states.get(presence).state == "unavailable"
    await hass.config_entries.async_setup(sensor.entry_id)
    await settle(hass)
    for attribute in ("auto_off_held", "molight_state"):
        assert attrs(hass)[attribute] == held[attribute]

    await hass.config_entries.async_set_disabled_by(
        sensor.entry_id, ConfigEntryDisabler.USER
    )
    await settle(hass)
    # No state from Home Assistant 2026.11, the unavailable placeholder before it.
    presence_state = hass.states.get(presence)
    assert presence_state is None or presence_state.state == "unavailable"
    assert attrs(hass)["auto_off_held"] is False
    assert attrs(hass)["molight_state"] == STATE_ACTIVE
    await expect_fresh_timer(hass, freezer)
    assert not member.is_on


# ---------------------------------------------------------------------------
# An illuminance sensor left with no reading
# ---------------------------------------------------------------------------

LUX = "sensor.lux"
ROOM_LUX = "binary_sensor.room_lux"
OCC = "binary_sensor.occ"
LUX_GONE = ["deleted", "disabled", "entry_disabled", "unregistered"]


def lux_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
            CONF_NAME: "Room Lux",
            CONF_ILLUMINANCE_SOURCE: LUX,
            CONF_ILLUMINANCE_THRESHOLD: 10.0,
        },
    )


async def provide_lux(hass: HomeAssistant, how: str, lux: float) -> ConfigEntry | None:
    """Add sensor.lux as a bare state, or registered from its own entry."""
    if how == "unregistered":
        hass.states.async_set(LUX, str(lux))
        return None
    return await add_real_with_entry(hass, lambda: RealLux("lux", lux))


async def remove_lux(hass: HomeAssistant, how: str, source: ConfigEntry | None) -> None:
    if how == "entry_disabled":
        await hass.config_entries.async_set_disabled_by(
            source.entry_id, ConfigEntryDisabler.USER
        )
        await settle(hass)
    else:
        await remove(hass, how, LUX)
    assert hass.states.get(ROOM_LUX).state == "unavailable"


async def bright_occupied_room(
    hass: HomeAssistant, how: str = "deleted", **light
) -> tuple[ConfigEntry | None, MockConfigEntry, MockConfigEntry]:
    """A room occupied while bright, so its light is off."""
    source = await provide_lux(hass, how, 100)
    hass.states.async_set(OCC, "on")
    hass.states.async_set(MEMBER, "off")
    sensor = lux_entry()
    entry = make_light_entry(occupancy=OCC, illuminance=ROOM_LUX, **light)
    await setup_entries(hass, sensor, entry)
    await settle(hass)
    assert hass.states.get(ROOM_LUX).state == "on"
    assert hass.states.get(VIRTUAL).state == "off"
    return source, sensor, entry


@pytest.mark.parametrize("mode", [ILLUMINANCE_MODE_CONTROL, ILLUMINANCE_MODE_GATE_ONLY])
@pytest.mark.parametrize("how", LUX_GONE)
async def test_illuminance_source_that_goes_missing_lights_an_occupied_room(
    hass: HomeAssistant, virtual_light_behavior_variant, how: str, mode: str
) -> None:
    """A bright sensor left with no reading is no longer bright, so the
    occupied room that it kept dark lights up, as when the room goes dark."""
    source, _, _ = await bright_occupied_room(hass, how, illuminance_mode=mode)
    calls = record_service_calls(hass)
    await remove_lux(hass, how, source)
    assert light_targets(calls, "turn_on") == [[MEMBER]]
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED


async def test_illuminance_source_that_goes_missing_resumes_a_bright_off(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """An on-period that going bright cut short resumes for the time it had left."""
    source = await provide_lux(hass, "deleted", 0)
    hass.states.async_set(OCC, "off")
    hass.states.async_set(MEMBER, "off")
    await setup_entries(
        hass, lux_entry(), make_light_entry(occupancy=OCC, illuminance=ROOM_LUX)
    )
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(LUX, "100")
    await settle(hass)
    assert attrs(hass)["bright_forced_off"] is True
    hass.states.async_set(
        OCC, "off", {"latest_occupied_time": dt_util.utcnow().isoformat()}
    )
    await settle(hass)

    await remove_lux(hass, "deleted", source)
    assert hass.states.get(VIRTUAL).state == "on"
    assert attrs(hass)["molight_state"] == STATE_COUNTDOWN
    await expect_fresh_timer(hass, freezer)


async def test_illuminance_sensor_losing_a_dark_reading_changes_nothing(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """Dark already: a light turned off manually stays off."""
    source = await provide_lux(hass, "deleted", 0)
    hass.states.async_set(OCC, "on")
    hass.states.async_set(MEMBER, "off")
    await setup_entries(
        hass, lux_entry(), make_light_entry(occupancy=OCC, illuminance=ROOM_LUX)
    )
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    calls = record_service_calls(hass)
    await remove_lux(hass, "deleted", source)
    hass.states.async_set(LUX, "0")  # a source back is a first reading
    await settle(hass)
    assert light_targets(calls, "turn_on") == []
    assert hass.states.get(VIRTUAL).state == "off"


@pytest.mark.parametrize("how", ["deleted", "disabled", "entry_disabled", "removed"])
async def test_illuminance_sensor_that_goes_missing_lights_an_occupied_room(
    hass: HomeAssistant, virtual_light_behavior_variant, how: str
) -> None:
    """The illuminance sensor itself deleted or disabled counts as dark."""
    _, sensor, _ = await bright_occupied_room(hass)
    calls = record_service_calls(hass)
    if how == "entry_disabled":
        await hass.config_entries.async_set_disabled_by(
            sensor.entry_id, ConfigEntryDisabler.USER
        )
    elif how == "removed":
        assert await hass.config_entries.async_remove(sensor.entry_id)
    else:
        await remove(hass, how, ROOM_LUX)
    await settle(hass)
    assert light_targets(calls, "turn_on") == [[MEMBER]]
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED


async def test_illuminance_entry_reloading_keeps_the_room_dark(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """The placeholder of a reloading illuminance entry is no lost reading."""
    _, sensor, _ = await bright_occupied_room(hass)
    calls = record_service_calls(hass)
    assert await hass.config_entries.async_reload(sensor.entry_id)
    await settle(hass)
    assert hass.states.get(ROOM_LUX).state == "on"
    assert light_targets(calls, "turn_on") == []
    assert hass.states.get(VIRTUAL).state == "off"


async def test_unregistered_illuminance_source_reloading_keeps_the_room_dark(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """A source with no registry entry that reloads keeps its reading."""
    await bright_occupied_room(hass, "unregistered")
    calls = record_service_calls(hass)
    await reload_unregistered(hass, freezer, LUX)
    await tick(hass, freezer, RELOAD_GRACE)
    assert hass.states.get(ROOM_LUX).state == "on"
    assert light_targets(calls, "turn_on") == []
    assert hass.states.get(VIRTUAL).state == "off"


async def test_illuminance_source_change_to_one_not_reporting_lights_the_room(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """Accepted: the sensor has no reading until the new source reports, so an
    occupied room lights, and goes off again if that reading is bright."""
    _, sensor, _ = await bright_occupied_room(hass)
    calls = record_service_calls(hass)
    options = {k: v for k, v in sensor.data.items() if k != CONF_ENTITY_TYPE}
    hass.config_entries.async_update_entry(
        sensor, options={**options, CONF_ILLUMINANCE_SOURCE: "sensor.new_lux"}
    )
    await settle(hass)
    assert hass.states.get(ROOM_LUX).state == "unavailable"
    assert light_targets(calls, "turn_on") == [[MEMBER]]
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED

    hass.states.async_set("sensor.new_lux", "100")
    await settle(hass)
    assert light_targets(calls, "turn_off") == [[MEMBER]]
    assert hass.states.get(VIRTUAL).state == "off"


async def test_occupancy_back_after_the_lux_reading_was_lost_lights_the_room(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """Losing the reading while occupancy was unreadable lifted the gate; the
    occupancy that returns lights the room."""
    source, _, _ = await bright_occupied_room(hass)
    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    await remove_lux(hass, "deleted", source)
    assert hass.states.get(VIRTUAL).state == "off"

    calls = record_service_calls(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert light_targets(calls, "turn_on") == [[MEMBER]]
    assert attrs(hass)["molight_state"] == STATE_OCCUPIED
