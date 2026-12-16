"""A member that comes back from unavailable, or that is first seen late.

What the member showed before it dropped out, and the power sent to it
while it was away, decide what it is sent: a virtual light that is on does
not mean each of its members should be. Only that member is commanded.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import Context, CoreState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.molight.const import (
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    SCHEDULE_MODE_FOLLOW,
    STATE_ACTIVE,
    STATE_EFFECT,
    STATE_IDLE,
    STATE_SCHEDULED,
    STATE_STANDBY,
    STATE_WARN,
)
from custom_components.molight.light import ECHO_SETTLE_SECONDS

from .conftest import (
    finish_startup,
    light_targets,
    make_light_entry,
    make_scheduled_light_entry,
    record_service_calls,
    settle,
    setup_entries,
)
from .real_entities import (
    RealLight,
    RealSelect,
    add_real,
    add_real_with_entry,
    change_entity_id,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

R1, R2, R3 = REALS = ["light.real_1", "light.real_2", "light.real_3"]
I1, I2, I3 = INNERS = ["light.inner_1", "light.inner_2", "light.inner_3"]
OUTER = "light.outer"
WINDOW = "binary_sensor.window"
SETTINGS = "binary_sensor.settings_schedule"
HOLD = "input_boolean.hold"
SELECT = "select.theme"
# The standby brightness of 20 %, and a warn brightness of 30 %.
STANDBY = 51
WARN = 76


async def _bulbs(hass: HomeAssistant) -> list[RealLight]:
    bulbs = [RealLight(f"real_{n}") for n in (1, 2, 3)]
    await add_real(hass, *bulbs)
    return bulbs


def _regular(lights: list[str] = REALS, **settings) -> MockConfigEntry:
    return make_light_entry(name="Outer", lights=lights, **{"timeout": 600, **settings})


def _follow(lights: list[str] = REALS, **settings) -> MockConfigEntry:
    return make_light_entry(
        name="Outer",
        lights=lights,
        timeout=600,
        schedule=WINDOW,
        schedule_mode=SCHEDULE_MODE_FOLLOW,
        **settings,
    )


def _standby(lights: list[str] = REALS) -> MockConfigEntry:
    return make_scheduled_light_entry(
        name="Outer",
        lights=lights,
        inside={CONF_TURN_OFF_TIMEOUT: 60, CONF_STANDBY_BRIGHTNESS: 20},
    )


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": entity_id, **data}, blocking=True
    )
    await settle(hass)


async def _by_hand(
    hass: HomeAssistant, bulb: RealLight, *, on: bool, brightness: int | None = None
) -> None:
    """Change a bulb with no command behind it."""
    bulb._attr_is_on = on
    if brightness is not None:
        bulb._attr_brightness = brightness
    bulb.async_write_ha_state()
    await settle(hass)


async def _drop(hass: HomeAssistant, *bulbs: RealLight) -> None:
    for bulb in bulbs:
        bulb._attr_available = False
        bulb.async_write_ha_state()
    await settle(hass)


async def _back(
    hass: HomeAssistant, *bulbs: RealLight, on: bool, brightness: int | None = None
) -> None:
    """The bulbs come back together, as on or as off."""
    for bulb in bulbs:
        bulb._attr_available = True
        bulb._attr_is_on = on
        if brightness is not None:
            bulb._attr_brightness = brightness
        bulb.async_write_ha_state()
    await settle(hass)


async def _tick(hass: HomeAssistant, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await settle(hass)


def _age_expectations(hass: HomeAssistant, seconds: float) -> None:
    outer = next(
        entity
        for entity in hass.data["entity_components"]["light"].entities
        if entity.entity_id == OUTER
    )
    for expectations in outer._echo_expectations.values():
        for expectation in expectations:
            expectation.issued -= seconds


def _lit(hass: HomeAssistant, lights: list[str] = REALS) -> list[str]:
    return [light for light in lights if hass.states.get(light).state == "on"]


def _attrs(hass: HomeAssistant, entity_id: str = OUTER) -> dict:
    return hass.states.get(entity_id).attributes


def _sent(calls: list[dict]) -> tuple[list[list[str]], list[list[str]]]:
    """The targets of the light turn-ons and of the turn-offs recorded."""
    return light_targets(calls, "turn_on"), light_targets(calls, "turn_off")


def _brightnesses(calls: list[dict]) -> list[int | None]:
    return [
        call["service_data"].get("brightness")
        for call in calls
        if call["domain"] == "light" and call["service"] == "turn_on"
    ]


# ---------------------------------------------------------------------------
# A real light of a virtual light that is on
# ---------------------------------------------------------------------------


async def test_real_light_that_was_off_comes_back_off_and_nothing_happens(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """A real light switched off by itself drops out and comes back off: the
    other real lights being on is no reason to light it."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[1], on=False)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert calls == []
    assert _lit(hass) == [R1, R3]
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE
    assert _attrs(hass)["last_off_manual"] is None


async def test_real_light_that_was_on_comes_back_off_and_is_lit_alone(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """A real light that was on missed nothing but its boot: it gets the light's
    brightness again, and the real light at another brightness is left alone."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[1], on=True, brightness=90)
    assert _attrs(hass)["brightness"] == 90
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert _sent(calls) == ([[R2]], [])
    assert _brightnesses(calls) == [90]
    assert [bulb.brightness for bulb in bulbs] == [200, 90, 200]
    assert _lit(hass) == REALS
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE


async def test_real_light_whose_entry_reloads_is_judged_alone(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """Reloading a real light's own integration is coming back from
    unavailable too: off before and off after sends nothing."""
    boots_on = False
    await add_real(hass, RealLight("real_1"), RealLight("real_3"))
    hardware = await add_real_with_entry(
        hass, lambda: RealLight("real_2", on=boots_on, brightness=255)
    )
    await setup_entries(hass, _regular())
    await _call(hass, "turn_on", R1, brightness=200)
    calls = record_service_calls(hass)

    assert await hass.config_entries.async_reload(hardware.entry_id)
    await settle(hass)
    assert calls == []
    assert _lit(hass) == [R1]

    await _call(hass, "turn_on", R2, brightness=150)
    calls.clear()
    assert await hass.config_entries.async_reload(hardware.entry_id)
    await settle(hass)
    assert _sent(calls) == ([[R2]], [])
    assert _lit(hass) == [R1, R2]


@pytest.mark.parametrize(
    ("sent", "back", "targets", "lit", "state"),
    [
        ("off", "on", [], [R2], STATE_ACTIVE),
        ("off", "off", [], [], STATE_IDLE),
        ("on", "off", [[R2]], REALS, STATE_ACTIVE),
        ("on", "on", [], REALS, STATE_ACTIVE),
    ],
)
async def test_command_sent_while_a_real_light_was_away(
    hass: HomeAssistant,
    virtual_light_behavior_variant,
    sent: str,
    back: str,
    targets: list,
    lit: list,
    state: str,
) -> None:
    """A turn-on the real light missed is sent again, to it alone. A missed
    turn-off is not: a real light that comes back on may have been switched on, so
    the light turns on with a fresh timer."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    if sent == "off":
        await _call(hass, "turn_on", OUTER, brightness=200)
    await _drop(hass, bulbs[1])
    if sent == "off":
        await _call(hass, "turn_off", OUTER)
    else:
        await _call(hass, "turn_on", OUTER, brightness=120)
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=back == "on", brightness=77)

    assert _sent(calls) == (targets, [])
    assert _brightnesses(calls) == [120] * len(targets)
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == state
    if (sent, back) == ("off", "on"):
        assert _attrs(hass)["last_on_physical"] is not None
    if (sent, back) == ("on", "on"):
        assert _attrs(hass)["brightness"] == 77


async def test_missed_turn_on_ends_with_its_on_period(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """The real lights are switched off by hand before the one that missed the
    turn-on is back: a real light switched on later does not owe it that turn-on."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _drop(hass, bulbs[1])
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[0], on=False)
    await _by_hand(hass, bulbs[2], on=False)
    assert hass.states.get(OUTER).state == "off"
    await _by_hand(hass, bulbs[0], on=True)
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert calls == []
    assert _lit(hass) == [R1]


async def test_real_light_back_lit_after_an_off_by_hand_turns_the_light_on(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """The on-period ended with no command, so the turn-on that the real light
    missed is over too: lit past the settle time is no late reply to it."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _drop(hass, bulbs[1])
    await _call(hass, "turn_on", OUTER)
    await _by_hand(hass, bulbs[0], on=False)
    await _by_hand(hass, bulbs[2], on=False)
    assert _attrs(hass)["molight_state"] == STATE_IDLE
    _age_expectations(hass, 10)

    await _back(hass, bulbs[1], on=True)

    assert hass.states.get(OUTER).state == "on"
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE
    assert _attrs(hass)["finishes_at"] is not None


async def test_real_light_back_lit_after_a_turn_off_turns_the_light_on(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """The same when a turn-off through the virtual light ended the on-period."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _drop(hass, bulbs[1])
    await _call(hass, "turn_on", OUTER)
    await _call(hass, "turn_off", OUTER)
    assert _attrs(hass)["molight_state"] == STATE_IDLE
    _age_expectations(hass, 10)

    await _back(hass, bulbs[1], on=True)

    assert hass.states.get(OUTER).state == "on"
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE
    assert _attrs(hass)["finishes_at"] is not None


async def test_redundant_turn_on_does_not_relight_a_real_light_switched_off_since(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """A turn-on of real lights that are on gets no reply from them, so it stays
    recorded; the real light's own off since then still counts."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[1], on=False)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert calls == []
    assert _lit(hass) == [R1, R3]


@pytest.mark.parametrize("first", ["off", "on"])
async def test_real_light_first_seen_after_startup(
    hass: HomeAssistant, virtual_light_behavior_variant, first: str
) -> None:
    """Nothing is known of a real light that loads after startup, and nothing was
    sent to it: off it stays off, on it is mirrored."""
    await add_real(
        hass, RealLight("real_1", on=True, brightness=180), RealLight("real_3")
    )
    hass.set_state(CoreState.starting)
    await setup_entries(hass, _regular())
    await finish_startup(hass)
    await settle(hass)
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE
    calls = record_service_calls(hass)

    await add_real(hass, RealLight("real_2", on=first == "on", brightness=60))
    await settle(hass)

    assert calls == []
    assert _lit(hass) == ([R1, R2] if first == "on" else [R1])
    assert _attrs(hass)["brightness"] == (60 if first == "on" else 180)
    assert _attrs(hass)["last_on_physical"] is None


@pytest.mark.allow_warning_log
@pytest.mark.parametrize(("was_on", "targets"), [(False, []), (True, [[R2], [R2]])])
async def test_real_light_shared_by_two_lights(
    hass: HomeAssistant, was_on: bool, targets: list
) -> None:
    """Each virtual light judges the shared real light by itself and commands no
    other real light of its own."""
    bulbs = await _bulbs(hass)
    await setup_entries(
        hass,
        make_light_entry(name="Left", lights=[R1, R2], timeout=600),
        make_light_entry(name="Right", lights=[R2, R3], timeout=600),
    )
    await _call(hass, "turn_on", R1, brightness=200)
    await _call(hass, "turn_on", R3, brightness=90)
    if was_on:
        await _call(hass, "turn_on", R2, brightness=150)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert _sent(calls) == (targets, [])
    assert [bulb.brightness for bulb in bulbs if bulb.is_on] == (
        [200, 150, 90] if was_on else [200, 90]
    )


# ---------------------------------------------------------------------------
# Follow mode
# ---------------------------------------------------------------------------


@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    ("off_by_hand", "drops", "back", "targets", "lit", "state"),
    [
        (R2, 1, "off", [], [R1, R3], STATE_SCHEDULED),
        (R2, 2, "on", [[R3]], [R1, R3], STATE_SCHEDULED),
        (R2, 2, "off", [[R3]], [R1, R3], STATE_SCHEDULED),
        (R2, 1, "on", [[R2]], REALS, STATE_SCHEDULED),
        (OUTER, 1, "off", [], [], STATE_IDLE),
        (OUTER, 1, "on", [[R2]], [R2], STATE_SCHEDULED),
    ],
)
async def test_follow_real_light_back_inside_the_window(
    hass: HomeAssistant,
    off_by_hand: str,
    drops: int,
    back: str,
    targets: list,
    lit: list,
    state: str,
) -> None:
    """Inside the window a real light that was on, or that comes back on, gets the
    window's settings alone. One that was off and comes back off stays off,
    also when the whole light was turned off."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    hass.states.async_set(WINDOW, "on", {"current_window_start": "m1"})
    await settle(hass)
    assert _lit(hass) == REALS
    if off_by_hand == OUTER:
        await _call(hass, "turn_off", OUTER)
    else:
        await _by_hand(hass, bulbs[1], on=False)
    await _drop(hass, bulbs[drops])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[drops], on=back == "on")

    assert _sent(calls) == (targets, [])
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == state
    assert hass.states.get(OUTER).state == ("on" if lit else "off")


@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    ("on_by_hand", "back", "sent", "lit", "state"),
    [
        ([0], "off", ([], []), [R1], STATE_ACTIVE),
        ([0], "on", ([], [[R2]]), [R1], STATE_ACTIVE),
        ([0, 1], "off", ([[R2]], []), [R1, R2], STATE_ACTIVE),
        ([0, 1], "on", ([], []), [R1, R2], STATE_ACTIVE),
        ([], "on", ([], [[R2]]), [], STATE_IDLE),
        ([], "off", ([], []), [], STATE_IDLE),
    ],
)
async def test_follow_real_light_back_outside_the_window(
    hass: HomeAssistant, on_by_hand: list, back: str, sent: tuple, lit: list, state: str
) -> None:
    """Outside the window a real light that was off and boots lit is turned off
    alone. A real light turned on by hand keeps the light on, and is lit again if it
    comes back off."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    for index in on_by_hand:
        await _by_hand(hass, bulbs[index], on=True, brightness=200)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=back == "on")

    assert _sent(calls) == sent
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == state


@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    ("on_by_hand", "attributes_between", "lit", "state"),
    [
        ([], False, [], STATE_IDLE),
        ([0], False, [R1], STATE_ACTIVE),
        ([], True, [], STATE_IDLE),
    ],
)
async def test_follow_real_light_that_reports_off_before_it_boots_lit(
    hass: HomeAssistant,
    on_by_hand: list,
    attributes_between: bool,
    lit: list,
    state: str,
) -> None:
    """Outside the window a real light that was off and boots lit is turned off
    alone, also when it reports off first as it comes back."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    for index in on_by_hand:
        await _by_hand(hass, bulbs[index], on=True, brightness=200)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)
    if attributes_between:
        bulbs[1]._attr_extra_state_attributes = {"linkquality": 80}
        bulbs[1].async_write_ha_state()
        await settle(hass)
    await _by_hand(hass, bulbs[1], on=True)

    assert _sent(calls) == ([], [[R2]])
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == state


@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    ("seconds", "by_user"), [(ECHO_SETTLE_SECONDS + 1, False), (0, True)]
)
async def test_follow_real_light_turned_on_after_it_came_back_off_stays_on(
    hass: HomeAssistant, freezer, seconds: float, by_user: bool
) -> None:
    """An on that comes later than a boot would, or that names a user, is a person's
    turn-on: outside the window it keeps the real light on."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)
    await _tick(hass, freezer, seconds)
    if by_user:
        bulbs[1].async_set_context(Context(user_id="someone"))
    await _by_hand(hass, bulbs[1], on=True)

    assert calls == []
    assert _lit(hass) == [R2]
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE


@pytest.mark.regular_virtual_light_only
async def test_follow_real_light_that_boots_lit_under_a_hold_stays_on(
    hass: HomeAssistant,
) -> None:
    """An auto-off hold keeps the real light that boots lit outside the window."""
    hass.states.async_set(WINDOW, "off")
    hass.states.async_set(HOLD, "on")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow(keep_on_entities=[HOLD]))
    await _by_hand(hass, bulbs[0], on=True, brightness=200)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=True)

    assert calls == []
    assert _lit(hass) == [R1, R2]


@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(("back", "sent"), [("on", ([], [[R2]])), ("off", ([], []))])
async def test_follow_turn_off_a_real_light_never_answered_still_counts(
    hass: HomeAssistant, back: str, sent: tuple
) -> None:
    """A real light that was off says nothing to a turn-off of the whole light. It
    is still a real light that was off when it boots lit outside the window."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[1], on=False)
    await _call(hass, "turn_off", OUTER)
    await _by_hand(hass, bulbs[0], on=True)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=back == "on")

    assert _sent(calls) == sent
    assert _lit(hass) == [R1]


@pytest.mark.regular_virtual_light_only
async def test_follow_redundant_turn_off_leaves_a_real_light_switched_on_since(
    hass: HomeAssistant,
) -> None:
    """A turn-off of real lights that are off stays recorded; the real light's own on
    since then still counts, so it is left on outside the window."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    await _call(hass, "turn_off", OUTER)
    await _by_hand(hass, bulbs[1], on=True)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=True)

    assert calls == []
    assert _lit(hass) == [R2]


# ---------------------------------------------------------------------------
# Standby
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("off_by_hand", "back", "targets", "lit", "state"),
    [
        (R2, "off", [], [R1, R3], STATE_STANDBY),
        (R2, "on", [[R2]], REALS, STATE_STANDBY),
        (None, "off", [[R2]], REALS, STATE_STANDBY),
        (None, "on", [[R2]], REALS, STATE_STANDBY),
        (OUTER, "off", [], [], STATE_IDLE),
    ],
)
async def test_standby_real_light_back(
    hass: HomeAssistant,
    off_by_hand: str | None,
    back: str,
    targets: list,
    lit: list,
    state: str,
) -> None:
    """At standby a real light that was on, or that comes back on, is sent the
    standby settings alone; one that was off and comes back off stays off."""
    hass.states.async_set(SETTINGS, "on")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _standby())
    await settle(hass)
    assert [bulb.brightness for bulb in bulbs] == [STANDBY] * 3
    if off_by_hand == OUTER:
        await _call(hass, "turn_off", OUTER)
    elif off_by_hand:
        await _by_hand(hass, bulbs[1], on=False)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=back == "on", brightness=255)

    assert _sent(calls) == (targets, [])
    assert _brightnesses(calls) == [STANDBY] * len(targets)
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == state
    assert [bulb.brightness for bulb in bulbs if bulb.is_on] == [STANDBY] * len(lit)


@pytest.mark.parametrize("first", ["off", "on"])
async def test_standby_real_light_first_seen_after_startup(
    hass: HomeAssistant, first: str
) -> None:
    """Standby was sent while the real light was still loading: it gets it alone."""
    hass.states.async_set(SETTINGS, "on")
    await add_real(hass, RealLight("real_1"), RealLight("real_3"))
    hass.set_state(CoreState.starting)
    await setup_entries(hass, _standby())
    await finish_startup(hass)
    await settle(hass)
    assert _attrs(hass)["molight_state"] == STATE_STANDBY
    calls = record_service_calls(hass)

    late = RealLight("real_2", on=first == "on", brightness=255)
    await add_real(hass, late)
    await settle(hass)

    assert _sent(calls) == ([[R2]], [])
    assert late.brightness == STANDBY
    assert _attrs(hass)["molight_state"] == STATE_STANDBY
    assert _attrs(hass)["brightness"] == STANDBY


# ---------------------------------------------------------------------------
# A running off warning
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("off_by_hand", "targets", "lit"), [(False, [[R2]], REALS), (True, [], [R1, R3])]
)
async def test_real_light_back_during_a_warn_stage(
    hass: HomeAssistant,
    freezer,
    virtual_light_behavior_variant,
    off_by_hand: bool,
    targets: list,
    lit: list,
) -> None:
    """Mid-warning a real light that was on gets the stage alone, and the warning
    runs on; a real light that was off is left out."""
    bulbs = await _bulbs(hass)
    await setup_entries(
        hass,
        make_light_entry(
            name="Outer", lights=REALS, timeout=60, warn_duration=60, warn_brightness=30
        ),
    )
    await _call(hass, "turn_on", OUTER, brightness=200)
    if off_by_hand:
        await _by_hand(hass, bulbs[1], on=False)
        await _tick(hass, freezer, 1)
    await _tick(hass, freezer, 61)
    assert _attrs(hass)["molight_state"] == STATE_WARN
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert _sent(calls) == (targets, [])
    assert _brightnesses(calls) == [WARN] * len(targets)
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == STATE_WARN
    assert _attrs(hass)["last_off_manual"] is None


async def test_real_light_back_during_a_blink_off_stage(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant
) -> None:
    """A stage that blinks the lights off has nothing to send, and the real light
    coming back off does not end the warning."""
    bulbs = await _bulbs(hass)
    await setup_entries(
        hass,
        make_light_entry(
            name="Outer",
            lights=REALS,
            timeout=60,
            effect_duration=60,
            effect_brightness=0,
        ),
    )
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _tick(hass, freezer, 61)
    assert _attrs(hass)["molight_state"] == STATE_EFFECT
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert calls == []
    assert _attrs(hass)["molight_state"] == STATE_EFFECT
    assert hass.states.get(OUTER).state == "on"


@pytest.mark.parametrize("then", ["in_the_stage", "after_a_dim"])
async def test_stage_that_starts_while_an_off_real_light_is_away_leaves_it_out(
    hass: HomeAssistant, freezer, virtual_light_behavior_variant, then: str
) -> None:
    """The stage, and the restore after a physical dim ends the warning,
    are not sent to a real light that was off when it dropped out."""
    bulbs = await _bulbs(hass)
    await setup_entries(
        hass,
        make_light_entry(
            name="Outer", lights=REALS, timeout=60, warn_duration=60, warn_brightness=30
        ),
    )
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[1], on=False)
    await _drop(hass, bulbs[1])
    await _tick(hass, freezer, 61)
    assert _attrs(hass)["molight_state"] == STATE_WARN
    if then == "after_a_dim":
        await _by_hand(hass, bulbs[2], on=True, brightness=120)
        assert _attrs(hass)["molight_state"] == STATE_ACTIVE
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=False)

    assert calls == []
    assert _lit(hass) == [R1, R3]
    assert [bulbs[0].brightness, bulbs[2].brightness] == (
        [200, 120] if then == "after_a_dim" else [WARN, WARN]
    )


# ---------------------------------------------------------------------------
# The turn-on selection
# ---------------------------------------------------------------------------


def _plain_select(hass: HomeAssistant) -> list[dict]:
    """A select on no device; returns the select calls made."""
    hass.states.async_set(SELECT, "a", {"options": ["a", "b"]})
    selected: list[dict] = []

    async def _select(call) -> None:
        selected.append(dict(call.data))

    hass.services.async_register("select", "select_option", _select)
    return selected


@pytest.mark.parametrize(("drops", "selects", "targets"), [(1, 0, []), (0, 1, [[R1]])])
async def test_selection_on_no_device_goes_with_a_re_send_only(
    hass: HomeAssistant,
    virtual_light_behavior_variant,
    drops: int,
    selects: int,
    targets: list,
) -> None:
    """A real light that was off sends neither the selection nor a turn-on; the lit
    one coming back off gets both."""
    selected = _plain_select(hass)
    bulbs = await _bulbs(hass)
    await setup_entries(
        hass,
        _regular(turn_on_selection_entities=[SELECT], turn_on_selection_option="b"),
    )
    await _call(hass, "turn_on", R1, brightness=200)
    await _drop(hass, bulbs[drops])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[drops], on=False)

    assert len(selected) == selects
    assert _sent(calls) == (targets, [])
    assert _lit(hass) == [R1]


class _GateSelect(RealSelect):
    """A registered select whose call waits until released."""

    def __init__(self) -> None:
        super().__init__("theme")
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()
        self.selected = 0

    async def async_select_option(self, option: str) -> None:
        self.selected += 1
        self.started.set()
        await self.release.wait()
        await super().async_select_option(option)


async def _lit_room_with_select(
    hass: HomeAssistant, device_of: str | None, **settings
) -> tuple[list[RealLight], _GateSelect]:
    """Three real lights at 200; the light's select is on the device of one."""
    bulbs = await _bulbs(hass)
    select = _GateSelect()
    await add_real(hass, select)
    if device_of is not None:
        entry = MockConfigEntry(domain="wled")
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, identifiers={("wled", "strip")}
        )
        for entity_id in (device_of, SELECT):
            er.async_get(hass).async_update_entity(entity_id, device_id=device.id)
    await setup_entries(
        hass,
        _regular(
            turn_on_selection_entities=[SELECT],
            turn_on_selection_option="Bright",
            **settings,
        ),
    )
    await _call(hass, "turn_on", OUTER, brightness=200)
    select.selected = 0
    return bulbs, select


@pytest.mark.parametrize(
    ("device_of", "gone", "selects", "targets"),
    [
        (R1, [1], 0, [[R2]]),
        (R1, [0], 1, [[R1]]),
        (R1, [0, 1, 2], 1, [REALS]),
        (R3, [0, 1], 0, [[R1, R2]]),
        (None, [0, 1, 2], 1, [REALS]),
    ],
)
async def test_selection_goes_to_the_device_of_a_real_light_that_came_back(
    hass: HomeAssistant,
    virtual_light_behavior_variant,
    device_of: str | None,
    gone: list[int],
    selects: int,
    targets: list,
) -> None:
    """The selection is applied only when its select is on the device of a
    real light that came back, or on no device. Those that come back together get
    one select call and one command."""
    bulbs, select = await _lit_room_with_select(hass, device_of)
    await _drop(hass, *(bulbs[index] for index in gone))
    calls = record_service_calls(hass)

    await _back(hass, *(bulbs[index] for index in gone), on=False)

    assert select.selected == selects
    assert _sent(calls) == (targets, [])
    assert _lit(hass) == REALS


async def test_real_light_back_during_anothers_select_call_joins_its_re_send(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """The re-send waiting for its select call takes the real light that comes back
    meanwhile, so it is not left off."""
    bulbs, select = await _lit_room_with_select(hass, R1)
    await _drop(hass, bulbs[0], bulbs[1])
    calls = record_service_calls(hass)
    select.started.clear()
    select.release.clear()

    bulbs[0]._attr_available = True
    bulbs[0]._attr_is_on = False
    bulbs[0].async_write_ha_state()
    await asyncio.wait_for(select.started.wait(), 2)
    bulbs[1]._attr_available = True
    bulbs[1]._attr_is_on = False
    bulbs[1].async_write_ha_state()
    for _ in range(10):
        await asyncio.sleep(0)
    assert _sent(calls) == ([], [])
    select.release.set()
    await settle(hass)

    assert select.selected == 1
    assert _sent(calls) == ([[R1, R2]], [])
    assert _lit(hass) == REALS


async def _spin() -> None:
    """Let the loop run while a select call is held, which settle would wait for."""
    for _ in range(10):
        await asyncio.sleep(0)


async def _re_send_waiting(
    hass: HomeAssistant,
) -> tuple[list[RealLight], _GateSelect]:
    """R2 is off by hand, and the re-send to R1, back off, waits for its select call."""
    hass.states.async_set(HOLD, "off")
    bulbs, select = await _lit_room_with_select(
        hass,
        R1,
        timeout=5,
        warn_duration=60,
        warn_brightness=30,
        keep_on_entities=[HOLD],
    )
    await _by_hand(hass, bulbs[1], on=False)
    await _drop(hass, bulbs[0])
    select.started.clear()
    select.release.clear()
    bulbs[0]._attr_available = True
    bulbs[0]._attr_is_on = False
    bulbs[0].async_write_ha_state()
    await asyncio.wait_for(select.started.wait(), 2)
    return bulbs, select


async def _timer_runs_out(hass: HomeAssistant, freezer) -> None:
    freezer.tick(timedelta(seconds=6))
    async_fire_time_changed(hass)
    await _spin()
    assert _attrs(hass)["molight_state"] == STATE_WARN


@pytest.mark.regular_virtual_light_only
async def test_warning_during_a_re_sends_select_call_leaves_a_light_off_by_hand_off(
    hass: HomeAssistant, freezer
) -> None:
    """A warning that starts while a re-send to another real light waits for its
    select call does not light the one that was off by hand."""
    _, select = await _re_send_waiting(hass)

    await _timer_runs_out(hass, freezer)

    assert R2 not in _lit(hass)
    select.release.set()
    await settle(hass)
    assert R2 not in _lit(hass)


@pytest.mark.regular_virtual_light_only
async def test_look_sent_again_after_a_select_call_leaves_a_light_off_by_hand_off(
    hass: HomeAssistant, freezer
) -> None:
    """A warning restored while a replaced re-send's select call runs leaves out
    the real light that was off by hand, and so does the look sent again after."""
    bulbs, select = await _re_send_waiting(hass)
    # A dim by hand replaces the re-send, and its timer runs out.
    bulbs[2]._attr_brightness = 120
    bulbs[2].async_write_ha_state()
    await _spin()
    await _timer_runs_out(hass, freezer)
    hass.states.async_set(HOLD, "on")
    await _spin()
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE
    assert R2 not in _lit(hass)

    select.release.set()
    await settle(hass)

    assert R2 not in _lit(hass)


# ---------------------------------------------------------------------------
# A real light that flickers as it comes back
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "was_on", "reports", "ends_on", "sent"),
    [
        ("regular", True, "off on", True, ([[R2]], [])),
        ("regular", True, "on off", False, ([], [])),
        ("regular", False, "off on", True, ([], [])),
        ("regular", False, "on off", False, ([], [])),
        ("follow_inside", True, "off on", True, ([[R2]], [])),
        ("follow_inside", True, "on off", True, ([[R2]], [])),
        ("follow_inside", False, "off on", True, ([[R2]], [])),
        ("follow_inside", False, "on off", True, ([[R2]], [])),
        ("follow_outside", True, "off on", True, ([[R2]], [])),
        ("follow_outside", True, "on off", False, ([], [])),
        ("follow_outside", False, "off on", False, ([], [[R2]])),
        ("follow_outside", False, "on off", False, ([], [[R2]])),
        ("standby", True, "off on", True, ([[R2]], [])),
        ("standby", True, "on off", True, ([[R2]], [])),
        ("standby", False, "off on", True, ([[R2]], [])),
        ("standby", False, "on off", True, ([[R2]], [])),
    ],
)
async def test_real_light_that_reports_twice_as_it_comes_back(
    hass: HomeAssistant,
    mode: str,
    was_on: bool,
    reports: str,
    ends_on: bool,
    sent: tuple,
) -> None:
    """Off then on is judged as if the real light had come back on; on then off is
    a change like any other. No other one is commanded either way."""
    hass.states.async_set(WINDOW, "off")
    hass.states.async_set(SETTINGS, "on")
    bulbs = await _bulbs(hass)
    entry = {"regular": _regular, "standby": _standby}.get(mode, _follow)()
    await setup_entries(hass, entry)
    await settle(hass)
    if mode == "regular":
        await _call(hass, "turn_on", OUTER, brightness=200)
    elif mode == "follow_inside":
        hass.states.async_set(WINDOW, "on", {"current_window_start": "m1"})
        await settle(hass)
    elif mode == "follow_outside":
        await _by_hand(hass, bulbs[0], on=True, brightness=200)
    if mode == "follow_outside":
        if was_on:
            await _by_hand(hass, bulbs[1], on=True, brightness=200)
    elif not was_on:
        await _by_hand(hass, bulbs[1], on=False)
    others = [bulbs[0].is_on, bulbs[2].is_on]
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    bulbs[1]._attr_available = True
    for report in reports.split():
        bulbs[1]._attr_is_on = report == "on"
        bulbs[1].async_write_ha_state()
    await settle(hass)

    assert _sent(calls) == sent
    assert bulbs[1].is_on is ends_on
    assert [bulbs[0].is_on, bulbs[2].is_on] == others
    assert hass.states.get(OUTER).state == "on"


async def test_real_light_that_drops_out_again_at_once_gets_one_command(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """Off, unavailable and off again in one moment is one real light to light."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    for available in (True, False, True):
        bulbs[1]._attr_available = available
        bulbs[1]._attr_is_on = False
        bulbs[1].async_write_ha_state()
    await settle(hass)

    assert _sent(calls) == ([[R2]], [])
    assert _lit(hass) == REALS


async def test_real_light_back_as_the_others_are_switched_off_stays_off(
    hass: HomeAssistant, virtual_light_behavior_variant
) -> None:
    """The light went off before the real light's turn-on was sent: it is dropped."""
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _regular())
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    bulbs[1]._attr_available = True
    for bulb in (bulbs[1], bulbs[0], bulbs[2]):
        bulb._attr_is_on = False
        bulb.async_write_ha_state()
    await settle(hass)

    assert calls == []
    assert _lit(hass) == []
    assert hass.states.get(OUTER).state == "off"


@pytest.mark.regular_virtual_light_only
async def test_follow_real_light_boots_lit_while_the_schedule_is_unavailable(
    hass: HomeAssistant,
) -> None:
    """With no schedule to judge it by, a real light that comes back on is taken
    as any light's would be: the light turns on with a fresh timer."""
    hass.states.async_set(WINDOW, "off")
    bulbs = await _bulbs(hass)
    await setup_entries(hass, _follow())
    hass.states.async_set(WINDOW, "unavailable")
    await _drop(hass, bulbs[1])
    calls = record_service_calls(hass)

    await _back(hass, bulbs[1], on=True)

    assert calls == []
    assert _lit(hass) == [R2]
    assert _attrs(hass)["molight_state"] == STATE_ACTIVE


# ---------------------------------------------------------------------------
# A wrapped virtual light
# ---------------------------------------------------------------------------


async def _wrapped(
    hass: HomeAssistant, outer: MockConfigEntry, **inner_1
) -> tuple[list[RealLight], list[MockConfigEntry]]:
    """Three bulbs, an inner light over each and the outer light over those."""
    bulbs = await _bulbs(hass)
    inners = [
        make_light_entry(
            name=f"Inner {n}",
            lights=[REALS[n - 1]],
            **{"timeout": 600, **(inner_1 if n == 1 else {})},
        )
        for n in (1, 2, 3)
    ]
    await setup_entries(hass, *inners, outer)
    await settle(hass)
    return bulbs, inners


async def _reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)


async def _unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await settle(hass)


async def _load(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)


@pytest.mark.parametrize(
    ("window", "by_hand", "lit", "state"),
    [
        ("on", ("turn_off", I2), [R1, R3], STATE_SCHEDULED),
        ("on", ("turn_off", OUTER), [], STATE_IDLE),
        ("off", ("turn_on", I1), [R1], STATE_ACTIVE),
    ],
)
async def test_follow_wrapped_light_that_is_off_reloads_and_nothing_happens(
    hass: HomeAssistant, window: str, by_hand: tuple, lit: list, state: str
) -> None:
    """A follow window does not light a wrapped light that was turned off,
    nor turn off one that was turned on outside it, when another reloads."""
    hass.states.async_set(WINDOW, "off")
    _, inners = await _wrapped(hass, _follow(INNERS))
    if window == "on":
        hass.states.async_set(WINDOW, "on", {"current_window_start": "m1"})
        await settle(hass)
    await _call(hass, *by_hand)
    manual_off = _attrs(hass)["last_off_manual"]
    calls = record_service_calls(hass)

    await _reload(hass, inners[1])

    assert calls == []
    assert _lit(hass) == lit
    assert _attrs(hass)["molight_state"] == state
    assert _attrs(hass)["last_off_manual"] == manual_off


async def test_standby_wrapped_light_turned_off_stays_off_when_it_reloads(
    hass: HomeAssistant,
) -> None:
    """Standby is not sent again to a wrapped light that was turned off."""
    hass.states.async_set(SETTINGS, "on")
    _, inners = await _wrapped(hass, _standby(INNERS))
    assert _attrs(hass)["molight_state"] == STATE_STANDBY
    await _call(hass, "turn_off", I2)
    calls = record_service_calls(hass)

    await _reload(hass, inners[1])

    assert calls == []
    assert _lit(hass) == [R1, R3]
    assert _attrs(hass)["molight_state"] == STATE_STANDBY


async def test_wrapped_light_that_is_on_reloads_and_nothing_happens(
    hass: HomeAssistant,
) -> None:
    """The lit wrapped light comes back on: mirrored, nothing sent."""
    _, inners = await _wrapped(hass, _regular(INNERS, timeout=None))
    await _call(hass, "turn_on", I1, brightness=200)
    calls = record_service_calls(hass)

    await _reload(hass, inners[0])

    assert calls == []
    assert _lit(hass) == [R1]
    assert _attrs(hass)["brightness"] == 200


async def test_only_lit_wrapped_light_comes_back_off_and_the_light_goes_off(
    hass: HomeAssistant,
) -> None:
    """Its bulb was switched off while it was unloaded. That is the wrapped
    light's own doing here: no manual off, and nothing is lit again."""
    bulbs, inners = await _wrapped(hass, _regular(INNERS, timeout=None))
    await _call(hass, "turn_on", I2, brightness=200)
    await _unload(hass, inners[1])
    await _by_hand(hass, bulbs[1], on=False)
    calls = record_service_calls(hass)

    await _load(hass, inners[1])

    assert calls == []
    assert _lit(hass) == []
    assert hass.states.get(OUTER).state == "off"
    assert _attrs(hass)["last_off_manual"] is None


async def test_bulb_switched_on_while_its_wrapped_light_was_unloaded(
    hass: HomeAssistant,
) -> None:
    """The wrapped light comes back on: the light turns on, as the wrapped
    light's own doing, and nothing is sent."""
    bulbs, inners = await _wrapped(hass, _regular(INNERS, timeout=None))
    await _unload(hass, inners[1])
    await _by_hand(hass, bulbs[1], on=True, brightness=50)
    calls = record_service_calls(hass)

    await _load(hass, inners[1])

    assert calls == []
    assert _lit(hass) == [R2]
    assert hass.states.get(OUTER).state == "on"
    assert _attrs(hass)["last_on_physical"] is None


@pytest.mark.parametrize("missed", ["turn_off", "window_end"])
async def test_turn_off_sent_while_a_wrapped_light_was_unloaded_is_sent_again(
    hass: HomeAssistant, missed: str
) -> None:
    """The wrapped light comes back on, having missed the turn-off or the
    window's end: it is turned off, and the light does not turn on."""
    hass.states.async_set(WINDOW, "off")
    outer = _regular(INNERS, timeout=None) if missed == "turn_off" else _follow(INNERS)
    _, inners = await _wrapped(hass, outer)
    if missed == "turn_off":
        await _call(hass, "turn_on", OUTER, brightness=200)
    else:
        hass.states.async_set(WINDOW, "on", {"current_window_start": "m1"})
        await settle(hass)
    assert _lit(hass) == REALS
    await _unload(hass, inners[1])
    if missed == "turn_off":
        await _call(hass, "turn_off", OUTER)
    else:
        hass.states.async_set(WINDOW, "off")
        await settle(hass)
    assert _lit(hass) == [R2]
    calls = record_service_calls(hass)

    await _load(hass, inners[1])

    assert _sent(calls) == ([], [[I2], [R2]])
    assert _lit(hass) == []
    assert hass.states.get(OUTER).state == "off"
    assert _attrs(hass)["last_on_physical"] is None


@pytest.mark.parametrize("missed", ["turn_on", "window_start"])
async def test_turn_on_sent_while_a_wrapped_light_was_unloaded_is_sent_again(
    hass: HomeAssistant, missed: str
) -> None:
    """The wrapped light comes back off, having missed the turn-on or the
    window's start: it alone is turned on."""
    hass.states.async_set(WINDOW, "off")
    outer = _regular(INNERS, timeout=None) if missed == "turn_on" else _follow(INNERS)
    _, inners = await _wrapped(hass, outer)
    await _unload(hass, inners[1])
    if missed == "turn_on":
        await _call(hass, "turn_on", OUTER, brightness=200)
    else:
        hass.states.async_set(WINDOW, "on", {"current_window_start": "m1"})
        await settle(hass)
    assert _lit(hass) == [R1, R3]
    calls = record_service_calls(hass)

    await _load(hass, inners[1])

    assert _sent(calls) == ([[I2], [R2]], [])
    assert _lit(hass) == REALS
    assert _attrs(hass)["last_on_physical"] is None


async def test_wrapped_light_does_not_owe_a_turn_on_from_an_ended_on_period(
    hass: HomeAssistant,
) -> None:
    """The bulbs were switched off by hand before the wrapped light that
    missed the turn-on was back: one switched on later does not light it."""
    bulbs, inners = await _wrapped(hass, _regular(INNERS))
    await _unload(hass, inners[1])
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _by_hand(hass, bulbs[0], on=False)
    await _by_hand(hass, bulbs[2], on=False)
    assert hass.states.get(OUTER).state == "off"
    await _by_hand(hass, bulbs[0], on=True)
    calls = record_service_calls(hass)

    await _load(hass, inners[1])

    assert calls == []
    assert _lit(hass) == [R1]


async def test_wrapped_light_is_not_turned_off_once_the_light_is_on_again(
    hass: HomeAssistant,
) -> None:
    """It missed a turn-off, but a bulb switched on since has the light on."""
    bulbs, inners = await _wrapped(hass, _regular(INNERS))
    await _call(hass, "turn_on", OUTER, brightness=200)
    await _unload(hass, inners[1])
    await _call(hass, "turn_off", OUTER)
    await _by_hand(hass, bulbs[0], on=True)
    calls = record_service_calls(hass)

    await _load(hass, inners[1])

    assert calls == []
    assert _lit(hass) == [R1, R2]


@pytest.mark.parametrize("ticks", [True, False])
@pytest.mark.parametrize("redundant", ["turn_on", "turn_off"])
async def test_redundant_command_leaves_a_wrapped_light_as_switched_since(
    hass: HomeAssistant, freezer, redundant: str, ticks: bool
) -> None:
    """A turn-on of wrapped lights that are on, then a bulb switched off; or
    a turn-off of ones that are off, then a bulb switched on. Reloading that
    wrapped light sends nothing, also when the clock stood still, so that the
    redundant command changed no timestamp of the wrapped lights."""
    bulbs, inners = await _wrapped(hass, _regular(INNERS))
    on = redundant == "turn_on"
    if on:
        await _call(hass, "turn_on", OUTER, brightness=200)
    if ticks:
        await _tick(hass, freezer, 2)
    await _call(hass, redundant, OUTER)
    if ticks:
        await _tick(hass, freezer, 2)
    await _by_hand(hass, bulbs[1], on=not on)
    calls = record_service_calls(hass)

    await _reload(hass, inners[1])

    assert calls == []
    assert _lit(hass) == ([R1, R3] if on else [R2])


async def test_wrapped_light_that_is_off_reloads_during_the_outer_warn_stage(
    hass: HomeAssistant, freezer
) -> None:
    """The stage is not sent to it, and the warning runs on."""
    _, inners = await _wrapped(
        hass,
        make_light_entry(
            name="Outer",
            lights=INNERS,
            timeout=60,
            warn_duration=60,
            warn_brightness=30,
        ),
    )
    await _call(hass, "turn_on", I1, brightness=200)
    await _tick(hass, freezer, 61)
    assert _attrs(hass)["molight_state"] == STATE_WARN
    calls = record_service_calls(hass)

    await _reload(hass, inners[1])

    assert calls == []
    assert _lit(hass) == [R1]
    assert _attrs(hass)["molight_state"] == STATE_WARN


async def test_wrapped_light_that_is_off_reloads_without_the_selection(
    hass: HomeAssistant,
) -> None:
    """Neither the select call nor a turn-on is sent."""
    selected = _plain_select(hass)
    _, inners = await _wrapped(
        hass,
        _regular(
            INNERS,
            timeout=None,
            turn_on_selection_entities=[SELECT],
            turn_on_selection_option="b",
        ),
    )
    await _call(hass, "turn_on", I1, brightness=200)
    calls = record_service_calls(hass)

    await _reload(hass, inners[1])

    assert selected == []
    assert calls == []
    assert _lit(hass) == [R1]


@pytest.mark.parametrize("standby", [False, True])
@pytest.mark.parametrize("turned_off", [True, False])
async def test_wrapped_scheduled_light_reloads(
    hass: HomeAssistant, standby: bool, turned_off: bool
) -> None:
    """A wrapped Virtual Scheduled Light comes back as it was: off, or at
    its own standby, which it sends to its bulb itself."""
    hass.states.async_set(SETTINGS, "on", {"current_window_start": "m1"})
    await _bulbs(hass)
    inside = {CONF_TURN_OFF_TIMEOUT: 600}
    if standby:
        inside[CONF_STANDBY_BRIGHTNESS] = 20
    inners = [
        make_light_entry(name="Inner 1", lights=[R1], timeout=600),
        make_scheduled_light_entry(name="Inner 2", lights=[R2], inside=inside),
        make_light_entry(name="Inner 3", lights=[R3], timeout=600),
    ]
    await setup_entries(hass, *inners, _regular(INNERS, timeout=None))
    await settle(hass)
    await _call(hass, "turn_on", I1, brightness=200)
    if turned_off:
        await _call(hass, "turn_off", I2)
    at_standby = standby and not turned_off
    assert _lit(hass) == ([R1, R2] if at_standby else [R1])
    calls = record_service_calls(hass)

    await _reload(hass, inners[1])

    assert _sent(calls) == ([[R2]] if at_standby else [], [])
    assert _lit(hass) == ([R1, R2] if at_standby else [R1])
    assert hass.states.get(OUTER).state == "on"


@pytest.mark.parametrize("reloaded", ["mid_a", "inner_2", "inner_1", "mid_b"])
async def test_three_levels_of_wrapping(hass: HomeAssistant, reloaded: str) -> None:
    """Reloading a middle or an innermost light, lit or off, sends nothing."""
    await _bulbs(hass)
    entries = {
        f"inner_{n}": make_light_entry(
            name=f"Inner {n}", lights=[REALS[n - 1]], timeout=600
        )
        for n in (1, 2, 3)
    }
    entries["mid_a"] = make_light_entry(name="Mid A", lights=[I1, I2], timeout=None)
    entries["mid_b"] = make_light_entry(name="Mid B", lights=[I3], timeout=None)
    outer = _regular(["light.mid_a", "light.mid_b"], timeout=None)
    await setup_entries(hass, *entries.values(), outer)
    await settle(hass)
    await _call(hass, "turn_on", I1, brightness=200)
    calls = record_service_calls(hass)

    await _reload(hass, entries[reloaded])

    assert calls == []
    assert _lit(hass) == [R1]
    assert _lit(hass, ["light.mid_a", "light.mid_b", OUTER]) == ["light.mid_a", OUTER]


async def test_wrapped_light_reloaded_in_its_own_blink_off_stage(
    hass: HomeAssistant, freezer
) -> None:
    """It comes back off, as its own restart rule has it, and the light goes
    off with it: no manual off, and nothing is lit again."""
    _, inners = await _wrapped(
        hass,
        _regular(INNERS, timeout=None),
        timeout=60,
        effect_duration=30,
        effect_brightness=0,
    )
    await _call(hass, "turn_on", I1, brightness=200)
    await _tick(hass, freezer, 61)
    assert _attrs(hass, I1)["molight_state"] == STATE_EFFECT
    calls = record_service_calls(hass)

    await _reload(hass, inners[0])

    assert calls == []
    assert _lit(hass, [*REALS, *INNERS, OUTER]) == []
    assert _attrs(hass)["last_off_manual"] is None


async def test_wrapped_light_reloaded_in_its_own_warn_stage(
    hass: HomeAssistant, freezer
) -> None:
    """It restores its own bulb; the light wrapping it sends nothing."""
    bulbs, inners = await _wrapped(
        hass,
        _regular(INNERS, timeout=None),
        timeout=60,
        warn_duration=30,
        warn_brightness=20,
    )
    await _call(hass, "turn_on", I1, brightness=200)
    await _tick(hass, freezer, 61)
    assert _attrs(hass, I1)["molight_state"] == STATE_WARN
    calls = record_service_calls(hass)

    await _reload(hass, inners[0])

    assert _sent(calls) == ([[R1]], [])
    assert bulbs[0].brightness == 200
    assert _lit(hass) == [R1]
    assert hass.states.get(OUTER).state == "on"


@pytest.mark.parametrize(("reloaded", "lit"), [(1, [R3]), (2, [R1, R3])])
async def test_wrapped_light_reloads_while_a_wrapped_turn_on_waits_for_its_select(
    hass: HomeAssistant, reloaded: int, lit: list
) -> None:
    """Inner 1's own turn-on waits for its select call. Reloading it drops
    that turn-on; reloading another leaves it to finish. The outer light
    sends nothing either way."""
    hass.states.async_set(SELECT, "a", {"options": ["a", "b"]})
    started, release = asyncio.Event(), asyncio.Event()

    async def _select(call) -> None:
        started.set()
        await release.wait()

    hass.services.async_register("select", "select_option", _select)
    _, inners = await _wrapped(
        hass,
        _regular(INNERS, timeout=None),
        turn_on_selection_entities=[SELECT],
        turn_on_selection_option="b",
    )
    await _call(hass, "turn_on", I3, brightness=90)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": I1, "brightness": 200}
    )
    await asyncio.wait_for(started.wait(), 2)
    calls = record_service_calls(hass)

    assert await hass.config_entries.async_reload(inners[reloaded - 1].entry_id)
    for _ in range(20):
        await asyncio.sleep(0)
    release.set()
    await settle(hass)

    assert [
        targets for targets in light_targets(calls, "turn_on") if targets[0] in INNERS
    ] == []
    assert _lit(hass) == lit
    assert hass.states.get(OUTER).state == "on"


@pytest.mark.parametrize(("which", "lit"), [(1, [R1, R3]), (0, [R1, R3])])
async def test_wrapped_light_whose_entry_is_disabled_and_enabled_again(
    hass: HomeAssistant, which: int, lit: list
) -> None:
    """Off or lit, it comes back as its bulb is and nothing is sent."""
    _, inners = await _wrapped(hass, _regular(INNERS, timeout=None))
    await _call(hass, "turn_on", I1, brightness=200)
    await _call(hass, "turn_on", I3, brightness=90)
    calls = record_service_calls(hass)

    await hass.config_entries.async_set_disabled_by(
        inners[which].entry_id, ConfigEntryDisabler.USER
    )
    await settle(hass)
    await hass.config_entries.async_set_disabled_by(inners[which].entry_id, None)
    await settle(hass)

    assert calls == []
    assert _lit(hass) == lit
    assert hass.states.get(OUTER).state == "on"


@pytest.mark.parametrize("renamed", [I2, I1])
async def test_wrapped_light_whose_entity_id_changes(
    hass: HomeAssistant, renamed: str
) -> None:
    """Off or lit, the wrapped light under its new entity ID is sent nothing."""
    await _wrapped(hass, _regular(INNERS, timeout=None))
    await _call(hass, "turn_on", I1, brightness=200)
    await _call(hass, "turn_on", I3, brightness=90)
    calls = record_service_calls(hass)

    await change_entity_id(hass, renamed, "light.renamed")
    await settle(hass)

    assert _sent(calls) == ([], [])
    assert _lit(hass) == [R1, R3]
    assert hass.states.get(OUTER).state == "on"


@pytest.mark.parametrize("reloaded", ["group", "inner"])
@pytest.mark.parametrize("lit_in_group", [None, I1, "light.bulb"])
async def test_light_group_that_contains_a_virtual_light_reloads(
    hass: HomeAssistant, reloaded: str, lit_in_group: str | None
) -> None:
    """The group, or the virtual light in it, comes back as it was and
    nothing is sent, also with nothing in the group lit."""
    await add_real(hass, RealLight("real_1"), RealLight("bulb"), RealLight("real_3"))
    inner = make_light_entry(name="Inner 1", lights=[R1], timeout=600)
    room = MockConfigEntry(
        domain="group",
        title="Room",
        options={
            "group_type": "light",
            "name": "Room",
            "entities": ["light.bulb"],
            "hide_members": False,
        },
    )
    await setup_entries(hass, inner, room)
    await setup_entries(hass, _regular(["light.room", R3], timeout=None))
    hass.config_entries.async_update_entry(
        room, options={**room.options, "entities": [I1, "light.bulb"]}
    )
    await _reload(hass, room)
    await _call(hass, "turn_on", R3, brightness=90)
    if lit_in_group:
        await _call(hass, "turn_on", lit_in_group, brightness=200)
    everything = [R1, "light.bulb", R3, I1, "light.room", OUTER]
    lit = _lit(hass, everything)
    calls = record_service_calls(hass)

    await _reload(hass, room if reloaded == "group" else inner)

    assert calls == []
    assert _lit(hass, everything) == lit
