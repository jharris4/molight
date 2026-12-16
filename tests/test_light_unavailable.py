"""Unavailability tests for virtual lights.

Each entity the light watches (real lights, occupancy, illuminance,
schedule) can drop to unavailable/unknown at any time, e.g. a Zigbee
device falling off the mesh or an integration reloading. Being briefly
unavailable is never a state change, and recovery state changes must behave like
fresh events.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from homeassistant.const import (
    ATTR_RESTORED,
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STARTED,
)
from homeassistant.core import Context, CoreState, ServiceCall, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_MAINTAIN_SENSORS,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_SOURCE,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    DOMAIN,
    DOOR_MODE_OPEN_CLOSE,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_SCHEDULE,
    EVENT_TURNED_OFF,
    ILLUMINANCE_MODE_CONTROL,
    ILLUMINANCE_MODE_GATE_ONLY,
    REASON_REJECTED,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_TURN_OFF,
    STATE_ACTIVE,
    STATE_COUNTDOWN,
    STATE_EFFECT,
    STATE_IDLE,
    STATE_OCCUPIED,
    STATE_SCHEDULED,
    STATE_WARN,
)
from tests.conftest import (
    light_targets,
    make_light_entry,
    make_scheduled_light_entry,
    record_service_calls,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import record_events
from tests.real_entities import change_entity_id

pytestmark = pytest.mark.usefixtures("virtual_light_behavior_variant")

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

OCC = "binary_sensor.occ"
DOOR = "binary_sensor.door"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
REAL = "light.real_1"
REAL2 = "light.real_2"
VIRTUAL = "light.matrix_light"
EVENTS = "event.matrix_light_events"
KEEP_ON = "input_boolean.keep_on"
MARKER = "2026-07-02T21:00:00+00:00"


def _state(hass: HomeAssistant):
    return hass.states.get(VIRTUAL)


def _record_calls(hass: HomeAssistant) -> list[dict]:
    calls: list[dict] = []

    @callback
    def _record(event) -> None:
        calls.append(event.data)

    hass.bus.async_listen(EVENT_CALL_SERVICE, _record)
    return calls


def _real_calls(calls: list[dict], service: str) -> list[dict]:
    return [
        d["service_data"]
        for d in calls
        if d["domain"] == "light"
        and d["service"] == service
        and REAL in d["service_data"].get("entity_id", [])
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["unavailable", "unknown"])
async def test_real_light_briefly_unavailable_and_back(
    hass: HomeAssistant, bad: str
) -> None:
    """A real light going unavailable is not an 'off'; coming back 'on' re-adopts it."""
    await setup_entries(hass, make_light_entry())

    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_set(REAL, bad)
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE

    # Recovery to on is treated like a physical turn-on (still ACTIVE).
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    # A real off afterwards releases the light as usual.
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
async def test_real_light_recovery_keeps_running_timer(
    hass: HomeAssistant, freezer
) -> None:
    """A member briefly unavailable mid-countdown must not win a fresh timer.

    Regression: unavailable → on used to be handled as a physical turn-on,
    replacing an occupancy-anchored timer with a fresh ACTIVE timer: a
    bulb that briefly drops off the mesh every few minutes never turned off.
    """
    await setup_entries(hass, make_light_entry(occupancy=OCC, timeout=60))

    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_COUNTDOWN

    # 30s into the 60s timer the bulb drops off the mesh and rejoins.
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_COUNTDOWN

    # The original timer finishes on schedule: 31s later, not 60s.
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
async def test_real_light_recovery_mirrors_brightness(hass: HomeAssistant) -> None:
    """The recovery adoption still mirrors the member's brightness."""
    await setup_entries(hass, make_light_entry())

    hass.states.async_set(REAL, "on", {"brightness": 200})
    await settle(hass)
    assert _state(hass).attributes["brightness"] == 200

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    hass.states.async_set(REAL, "on", {"brightness": 120})
    await settle(hass)
    state = _state(hass)
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert state.attributes["brightness"] == 120


@pytest.mark.asyncio
async def test_real_light_recovery_mirrors_color(hass: HomeAssistant) -> None:
    """A recovered member's color is mirrored without restarting its timer."""
    original = {
        "supported_color_modes": ["hs"],
        "color_mode": "hs",
        "hs_color": [30, 40],
        "brightness": 200,
    }
    recovered = {
        **original,
        "hs_color": [120, 60],
        "brightness": 120,
    }
    await setup_entries(hass, make_light_entry())

    hass.states.async_set(REAL, "on", original)
    await settle(hass)
    assert tuple(_state(hass).attributes["hs_color"]) == (30.0, 40.0)

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    hass.states.async_set(REAL, "on", recovered)
    await settle(hass)
    state = _state(hass)
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert state.attributes["brightness"] == 120
    assert tuple(state.attributes["hs_color"]) == (120.0, 60.0)


_NOT_LOADED = [None, "unavailable", "unknown", "restored"]
_BRIGHTNESS = {"occupancy": 102, "virtual": 200, "door": 102}


async def _light_up(
    hass: HomeAssistant, trigger: str, member: str | None, **kwargs
) -> list[dict]:
    """Light the room by trigger while the real light has not reported yet."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(DOOR, "off")
    if member == "restored":
        hass.states.async_set(REAL, "unavailable", {ATTR_RESTORED: True})
    elif member:
        hass.states.async_set(REAL, member)
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, door=DOOR, auto_on_brightness=40, **kwargs),
    )
    await settle(hass)
    calls = _record_calls(hass)
    if trigger == "virtual":
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": VIRTUAL, "brightness": 200}, blocking=True
        )
    else:
        hass.states.async_set(OCC if trigger == "occupancy" else DOOR, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["occupancy", "virtual", "door"])
@pytest.mark.parametrize("member", _NOT_LOADED)
@pytest.mark.parametrize("report", [{}, {"brightness": 0}], ids=["off", "on_at_0"])
async def test_real_light_reporting_in_off_while_on_is_sent_its_settings(
    hass: HomeAssistant, freezer, trigger: str, member: str | None, report: dict
) -> None:
    """A real light that loads, or comes back, as off while the light is on
    missed its command: it is sent the light's settings again, nothing is
    recorded as a manual off, and the running timer carries on."""
    calls = await _light_up(hass, trigger, member)
    calls.clear()
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)

    hass.states.async_set(REAL, "on" if report else "off", report)
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == (
        STATE_OCCUPIED if trigger == "occupancy" else STATE_ACTIVE
    )
    assert state.attributes["last_off_manual"] is None
    assert [c["brightness"] for c in _real_calls(calls, "turn_on")] == [
        _BRIGHTNESS[trigger]
    ]
    if trigger == "occupancy":
        return
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.parametrize("member", _NOT_LOADED)
async def test_real_light_reporting_in_off_while_off_sends_nothing(
    hass: HomeAssistant, member: str | None
) -> None:
    """A real light reporting in as off while the light is off changes nothing."""
    hass.states.async_set(OCC, "off")
    if member == "restored":
        hass.states.async_set(REAL, "unavailable", {ATTR_RESTORED: True})
    elif member:
        hass.states.async_set(REAL, member)
    await setup_entries(hass, make_light_entry(occupancy=OCC))
    await settle(hass)
    calls = _record_calls(hass)

    hass.states.async_set(REAL, "off")
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["last_off_manual"] is None
    assert [c for c in calls if c["domain"] == "light"] == []


@pytest.mark.asyncio
async def test_one_of_two_real_lights_reporting_in_off_is_turned_on_again(
    hass: HomeAssistant,
) -> None:
    """A member that comes back off beside one still on gets the settings
    again, and it alone."""
    calls = _record_calls(hass)
    await setup_entries(hass, make_light_entry(lights=[REAL, REAL2]))
    hass.states.async_set(REAL, "on", {"brightness": 150})
    hass.states.async_set(REAL2, "on", {"brightness": 150})
    await settle(hass)

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, "off")
    await settle(hass)

    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE
    on_calls = _real_calls(calls, "turn_on")
    assert len(on_calls) == 1
    assert on_calls[0]["entity_id"] == [REAL]
    assert on_calls[0]["brightness"] == 150


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("effect_brightness", "sent"), [(30, 76), (0, None)], ids=["dim", "blink_off"]
)
async def test_real_light_reporting_in_off_mid_warning_gets_the_stage(
    hass: HomeAssistant, freezer, effect_brightness: int, sent: int | None
) -> None:
    """Mid-warning the stage's settings are sent again, and the warning runs
    on; a stage that blinks the lights off has nothing to send."""
    calls = await _light_up(
        hass,
        "virtual",
        "off",
        effect_duration=20,
        effect_brightness=effect_brightness,
        warn_duration=20,
    )
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_EFFECT
    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()

    hass.states.async_set(REAL, "off")
    await settle(hass)

    assert _state(hass).attributes["molight_state"] == STATE_EFFECT
    assert _state(hass).attributes["last_off_manual"] is None
    assert [c["brightness"] for c in _real_calls(calls, "turn_on")] == (
        [sent] if sent else []
    )
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_WARN


class _MemberLight:
    """A light service standing in for a member's integration.

    It lights the members named under the call's context, as a bulb answers,
    then fails as told. A call to the virtual light itself still reaches
    Home Assistant's own handler.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        service: str,
        *,
        error: Exception | None = None,
        lit: tuple[str, ...] = (),
    ) -> None:
        self._hass = hass
        self._lit = lit
        self._original = hass.services.async_services_for_domain("light")[service]
        self.error = error
        hass.services.async_register(
            "light", service, self._handle, schema=self._original.schema
        )

    async def _handle(self, call: ServiceCall) -> None:
        if VIRTUAL in call.data["entity_id"]:
            await self._original.job.target(call)
            return
        params = call.data.get("params", call.data)
        for entity_id in self._lit:
            self._hass.states.async_set(
                entity_id,
                "on",
                {"brightness": params.get("brightness")},
                context=call.context,
            )
        if self.error is not None:
            raise self.error


_OFFLINE = HomeAssistantError("device offline")


async def _trigger(hass: HomeAssistant, trigger: str) -> None:
    if trigger == "virtual":
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": VIRTUAL, "brightness": 200}, blocking=True
        )
    else:
        hass.states.async_set(OCC if trigger == "occupancy" else DOOR, "on")
    await settle(hass)


@pytest.mark.asyncio
@pytest.mark.parametrize("trigger", ["occupancy", "virtual", "door"])
@pytest.mark.allow_warning_log
async def test_failed_turn_on_does_not_leave_the_light_on_with_nothing_lit(
    hass: HomeAssistant, caplog, trigger: str
) -> None:
    """A member whose integration raises at a turn-on was not lit: the light
    reports off and idle, not on over a dark room, with the off recorded as
    rejected, and the next trigger sends the turn-on again."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(DOOR, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, door=DOOR, auto_on_brightness=40)
    )
    await settle(hass)
    calls = _record_calls(hass)
    records = record_events(hass, EVENTS)
    member = _MemberLight(hass, "turn_on", error=_OFFLINE)

    await _trigger(hass, trigger)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["last_off_manual"] is None
    assert [r["reason"] for r in records if r["event_type"] == EVENT_TURNED_OFF] == [
        REASON_REJECTED
    ]
    assert [c["brightness"] for c in _real_calls(calls, "turn_on")] == [
        _BRIGHTNESS[trigger]
    ]
    assert f"Unable to turn on {REAL}" in caplog.text

    member.error = None
    if trigger != "virtual":
        hass.states.async_set(OCC if trigger == "occupancy" else DOOR, "off")
        await settle(hass)
    await _trigger(hass, trigger)
    await settle(hass)

    assert _state(hass).state == "on"
    assert [c["brightness"] for c in _real_calls(calls, "turn_on")] == [
        _BRIGHTNESS[trigger]
    ] * 2


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_turn_on_that_lit_one_member_leaves_the_light_on(
    hass: HomeAssistant, caplog
) -> None:
    """A turn-on that lit one member before failing for another leaves the
    light on; the member still off is no longer taken to be answering."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    hass.states.async_set(REAL2, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, lights=[REAL, REAL2], auto_on_brightness=40),
    )
    await settle(hass)
    _MemberLight(hass, "turn_on", error=_OFFLINE, lit=(REAL2,))

    hass.states.async_set(OCC, "on")
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED
    assert state.attributes["brightness"] == 102
    assert f"Unable to turn on {REAL}, {REAL2}" in caplog.text

    # The lit member turned off physically leaves nothing lit: an off.
    hass.states.async_set(REAL2, "off")
    await settle(hass)
    assert _state(hass).state == "off"


class _SlowAndBrokenMembers(_MemberLight):
    """A call that one member's integration rejects at once while another took it.

    Home Assistant raises for the whole call; the member that took the
    command reports its new state later, through answer().
    """

    def __init__(self, hass: HomeAssistant, service: str, *, slow: str) -> None:
        super().__init__(hass, service, error=_OFFLINE)
        self._slow = slow
        self._on = service == "turn_on"
        self.pending: tuple[int | None, Context] | None = None

    async def _handle(self, call: ServiceCall) -> None:
        if VIRTUAL in call.data["entity_id"]:
            await self._original.job.target(call)
            return
        params = call.data.get("params", call.data)
        self.pending = (params.get("brightness"), call.context)
        raise _OFFLINE

    def answer(self) -> None:
        assert self.pending is not None
        brightness, context = self.pending
        self._hass.states.async_set(
            self._slow,
            "on" if self._on else "off",
            {"brightness": brightness} if self._on else {},
            context=context,
        )


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_slow_member_answering_after_another_raised_keeps_the_light_on(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """A member that took the turn-on that another member's integration rejected
    reports on a moment later: that is its reply, not a physical turn-on,
    and the judgment of the failure waits for it."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    hass.states.async_set(REAL2, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, lights=[REAL, REAL2], auto_on_brightness=40),
    )
    await settle(hass)
    member = _SlowAndBrokenMembers(hass, "turn_on", slow=REAL)

    hass.states.async_set(OCC, "on")
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED
    assert f"Unable to turn on {REAL}, {REAL2}" in caplog.text

    member.answer()
    await settle(hass)
    state = _state(hass)
    assert state.attributes["molight_state"] == STATE_OCCUPIED
    assert state.attributes["last_on_physical"] is None
    assert state.attributes["brightness"] == 102

    freezer.tick(timedelta(seconds=4))
    async_fire_time_changed(hass)
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED
    assert state.attributes["last_on_physical"] is None


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_group_turn_on_nobody_answers_goes_idle_once_settled(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """A rejected turn-on to several members is judged once a slow reply
    would have settled: with nothing lit by then, the light goes idle."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    hass.states.async_set(REAL2, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, lights=[REAL, REAL2], auto_on_brightness=40),
    )
    await settle(hass)
    _MemberLight(hass, "turn_on", error=_OFFLINE)

    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "on"  # a member may still answer
    assert f"Unable to turn on {REAL}, {REAL2}" in caplog.text

    freezer.tick(timedelta(seconds=4))
    async_fire_time_changed(hass)
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["last_off_manual"] is None


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_slow_member_answering_after_another_rejected_the_turn_off_keeps_it_off(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """The mirror: the lit member took the timer's turn-off that an off
    member's integration rejected, and reports off a moment later. The
    light does not come back on meanwhile, and the off is its own."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    hass.states.async_set(REAL2, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, lights=[REAL, REAL2], auto_on_brightness=40),
    )
    await settle(hass)
    _MemberLight(hass, "turn_on", lit=(REAL,))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    member = _SlowAndBrokenMembers(hass, "turn_off", slow=REAL)

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert f"Unable to turn off {REAL}, {REAL2}" in caplog.text

    member.answer()
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["last_off_manual"] is None

    freezer.tick(timedelta(seconds=4))
    async_fire_time_changed(hass)
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["last_off_manual"] is None


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_stage_turn_on_with_nothing_lit_ends_the_on_period(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """A warn stage whose turn-on fails while no member is lit ends the
    on-period instead of leaving the light on over a dark room."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            occupancy=OCC, auto_on_brightness=40, warn_duration=20, warn_brightness=50
        ),
    )
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    _MemberLight(hass, "turn_on", error=_OFFLINE)

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert f"Unable to turn on {REAL}" in caplog.text


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_turn_off_leaves_the_light_reporting_on_until_sent_again(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """A member whose integration raises at the timer's turn-off is still
    lit: the light reports on, not off over a lit room, and sends the off
    again after another timeout."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, auto_on_brightness=40))
    await settle(hass)
    _MemberLight(hass, "turn_on", lit=(REAL,))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    calls = _record_calls(hass)
    member = _MemberLight(hass, "turn_off", error=_OFFLINE)

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert state.attributes["brightness"] == 102
    assert state.attributes["last_off_manual"] is None
    assert len(_real_calls(calls, "turn_off")) == 1
    assert f"Unable to turn off {REAL}" in caplog.text

    member.error = None
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)

    assert _state(hass).state == "off"
    assert len(_real_calls(calls, "turn_off")) == 2


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_manual_turn_off_leaves_the_light_reporting_on(
    hass: HomeAssistant, caplog
) -> None:
    """A turn-off through this entity that a member's integration rejects
    leaves that member lit: the light reports on again."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, auto_on_brightness=40))
    await settle(hass)
    _MemberLight(hass, "turn_on", lit=(REAL,))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    calls = _record_calls(hass)
    member = _MemberLight(hass, "turn_off", error=_OFFLINE)

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert len(_real_calls(calls, "turn_off")) == 1
    assert f"Unable to turn off {REAL}" in caplog.text

    member.error = None
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)

    assert _state(hass).state == "off"
    assert len(_real_calls(calls, "turn_off")) == 2


class _MemberLightOff(_MemberLight):
    """A turn-off that the members named answer under the call's context."""

    async def _handle(self, call: ServiceCall) -> None:
        if VIRTUAL in call.data["entity_id"]:
            await self._original.job.target(call)
            return
        for entity_id in self._lit:
            self._hass.states.async_set(entity_id, "off", context=call.context)


async def _two_lights(hass: HomeAssistant, second: str) -> None:
    """Set up a light with two members, the second in the state given."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    hass.states.async_set(REAL2, second)
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, lights=[REAL, REAL2], auto_on_brightness=40),
    )
    await settle(hass)


async def _tick(hass: HomeAssistant, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await settle(hass)


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_turn_off_is_judged_while_an_unavailable_member_never_answers(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """The turn-on that an unavailable member never answers does not hold up the
    judgment of a failed turn-off: the light reports on over the lit member."""
    await _two_lights(hass, "unavailable")
    _MemberLight(hass, "turn_on", lit=(REAL,))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    _MemberLight(hass, "turn_off", error=_OFFLINE)

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    await _tick(hass, freezer, 4)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert f"Unable to turn off {REAL}, {REAL2}" in caplog.text


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_turn_on_is_judged_after_an_off_to_an_unavailable_member(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """The timer's off that an unavailable member never answers does not hold up
    the judgment of a failed turn-on: the light goes idle over a dark room."""
    await _two_lights(hass, "unavailable")
    _MemberLight(hass, "turn_on", lit=(REAL,))
    _MemberLightOff(hass, "turn_off", lit=(REAL,))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    await _tick(hass, freezer, 61)
    assert _state(hass).state == "off"
    await _tick(hass, freezer, 10)
    records = record_events(hass, EVENTS)
    _MemberLight(hass, "turn_on", error=_OFFLINE)

    hass.states.async_set(OCC, "on")
    await settle(hass)
    await _tick(hass, freezer, 4)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert [r["reason"] for r in records if r["event_type"] == EVENT_TURNED_OFF] == [
        REASON_REJECTED
    ]
    assert f"Unable to turn on {REAL}, {REAL2}" in caplog.text


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_failed_turn_off_is_judged_while_an_on_off_member_shows_no_brightness(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """An on/off-only member lit by a turn-on with a brightness has nothing more
    to report, so it does not hold up the judgment of a failed turn-off."""
    await _two_lights(hass, "off")

    async def _turn_on(call: ServiceCall) -> None:
        brightness = {"brightness": call.data.get("brightness")}
        hass.states.async_set(REAL, "on", brightness, context=call.context)
        hass.states.async_set(REAL2, "on", {}, context=call.context)

    hass.services.async_register("light", "turn_on", _turn_on)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    _MemberLight(hass, "turn_off", error=_OFFLINE)

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    await _tick(hass, freezer, 4)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert f"Unable to turn off {REAL}, {REAL2}" in caplog.text


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_two_failed_turn_ons_in_a_row_are_judged(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """A second turn-on sent before the first failure is judged stands until
    its own judgment, which then finds nothing else awaited: the light goes idle."""
    await _two_lights(hass, "off")
    records = record_events(hass, EVENTS)
    _MemberLight(hass, "turn_on", error=_OFFLINE)

    hass.states.async_set(OCC, "on")
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL, "brightness": 200}, blocking=True
    )
    await settle(hass)
    assert caplog.text.count(f"Unable to turn on {REAL}, {REAL2}") == 2

    await _tick(hass, freezer, 2)  # the first judgment
    assert _state(hass).state == "on"

    await _tick(hass, freezer, 1)  # the second judgment
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert [r["reason"] for r in records if r["event_type"] == EVENT_TURNED_OFF] == [
        REASON_REJECTED
    ]


@pytest.mark.asyncio
@pytest.mark.allow_warning_log
async def test_two_failed_turn_offs_in_a_row_are_judged(
    hass: HomeAssistant, freezer, caplog
) -> None:
    """The mirror: after two failed turn-offs the light reports on again over
    the members still lit, once the second is judged."""
    await _two_lights(hass, "off")
    _MemberLight(hass, "turn_on", lit=(REAL, REAL2))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(OCC, "off")
    await settle(hass)
    _MemberLight(hass, "turn_off", error=_OFFLINE)

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert caplog.text.count(f"Unable to turn off {REAL}, {REAL2}") == 2

    await _tick(hass, freezer, 2)  # the first judgment
    assert _state(hass).state == "off"

    await _tick(hass, freezer, 1)  # the second judgment
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE


@pytest.mark.asyncio
async def test_occupancy_briefly_unavailable_keeps_occupied(
    hass: HomeAssistant, freezer
) -> None:
    """Occupancy going unavailable must not start the timer."""
    await setup_entries(hass, make_light_entry(occupancy=OCC))

    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    # Being briefly unavailable started no timer.
    freezer.tick(timedelta(seconds=300))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "on"

    # Recovery straight to off starts the timer as a real clear.
    hass.states.async_set(OCC, "off")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_COUNTDOWN

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
async def test_occupancy_recovers_directly_to_on(hass: HomeAssistant) -> None:
    """unavailable → on is a real occupancy trigger."""
    hass.states.async_set(OCC, "unavailable")
    await setup_entries(hass, make_light_entry(occupancy=OCC))

    hass.states.async_set(OCC, "on")
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["unavailable", "unknown"])
async def test_occupancy_briefly_unavailable_respects_manual_off(
    hass: HomeAssistant, bad: str
) -> None:
    """on → outage → on is no new visit: a manual off stands."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    calls = _record_calls(hass)
    hass.states.async_set(OCC, bad)
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)

    assert _real_calls(calls, "turn_on") == []
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE

    # A real clear and return is a new visit again.
    hass.states.async_set(OCC, "off")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
async def test_occupancy_seen_on_at_startup_briefly_unavailable_respects_manual_off(
    hass: HomeAssistant,
) -> None:
    """The value seeded at startup counts as known, not only observed edges."""
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC))
    await settle(hass)
    assert _state(hass).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
async def test_occupancy_outage_spanning_a_clear_is_a_new_occupancy(
    hass: HomeAssistant,
) -> None:
    """off → outage → on differs from the last known value, so it triggers."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC))

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
async def test_occupancy_recovery_adopts_light_turned_on_during_outage(
    hass: HomeAssistant, freezer
) -> None:
    """A light lit manually during the outage is held once occupancy is back."""
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC))
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE
    last_on_occupancy = _state(hass).attributes["last_on_occupancy"]

    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED
    # Adopted, not lit by occupancy.
    assert _state(hass).attributes["last_on_occupancy"] == last_on_occupancy

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
async def test_occupancy_recovery_applies_dark_that_fell_during_outage(
    hass: HomeAssistant, freezer
) -> None:
    """Illuminance going dark during the outage read the sensor as clear; the
    recovery to still-occupied applies that start instead of passing as a replay."""
    hass.states.async_set(ILLUM, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, illuminance=ILLUM))
    await settle(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(ILLUM, "off")
    await settle(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
async def test_occupancy_recovery_applies_a_window_started_during_outage(
    hass: HomeAssistant, freezer, mode: str
) -> None:
    """A gate window starting during the outage read the sensor as clear."""
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, schedule=SCHED, schedule_mode=mode)
    )
    await settle(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_occupancy_recovery_applies_a_settings_switch_during_outage(
    hass: HomeAssistant, freezer
) -> None:
    """A Virtual Scheduled Light switching to settings without the bright gate while
    occupancy is unavailable lights the room once the sensor is back."""
    hass.states.async_set("binary_sensor.settings_schedule", "off")
    hass.states.async_set(ILLUM, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            outside={
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_OCCUPANCY_SENSOR: OCC,
                CONF_ILLUMINANCE_SENSOR: ILLUM,
            },
            inside={CONF_TURN_OFF_TIMEOUT: 60, CONF_OCCUPANCY_SENSOR: OCC},
        ),
    )
    await settle(hass)
    assert hass.states.get("light.scheduled_light").state == "off"

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set("binary_sensor.settings_schedule", "on")
    await settle(hass)
    assert hass.states.get("light.scheduled_light").state == "off"

    hass.states.async_set(OCC, "on")
    await settle(hass)
    state = hass.states.get("light.scheduled_light")
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
async def test_occupancy_briefly_unavailable_after_a_gate_lift_keeps_manual_off(
    hass: HomeAssistant, freezer
) -> None:
    """A gate that lifted before the outage is not applied on recovery."""
    hass.states.async_set(ILLUM, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, illuminance=ILLUM))
    hass.states.async_set(ILLUM, "off")
    await settle(hass)
    assert _state(hass).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


async def _turn_off_by(hass: HomeAssistant, off_via: str) -> None:
    if off_via == "virtual":
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.parametrize("off_via", ["virtual", "physical"])
async def test_occupancy_recovery_respects_a_manual_off_after_the_gate_lifted(
    hass: HomeAssistant, freezer, off_via: str
) -> None:
    """A light turned off manually after the gate lifted stays off on recovery."""
    hass.states.async_set(ILLUM, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, illuminance=ILLUM))
    await settle(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(ILLUM, "off")
    await settle(hass)
    assert _state(hass).state == "off"

    freezer.tick(timedelta(seconds=5))
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    await _turn_off_by(hass, off_via)

    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
async def test_occupancy_recovery_applies_a_gate_lifted_after_a_manual_off(
    hass: HomeAssistant, freezer
) -> None:
    """A manual off before the gate lifted does not stand in for the start."""
    hass.states.async_set(ILLUM, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC, illuminance=ILLUM))
    await settle(hass)

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    await _turn_off_by(hass, "virtual")

    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(ILLUM, "off")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
async def test_occupancy_briefly_unavailable_keeps_occupied_light_untouched(
    hass: HomeAssistant,
) -> None:
    """An occupied light sees no command and no new attribution on recovery."""
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(occupancy=OCC))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    before = _state(hass)

    calls = _record_calls(hass)
    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)

    assert _real_calls(calls, "turn_on") == []
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED
    assert (
        _state(hass).attributes["last_on_occupancy"]
        == before.attributes["last_on_occupancy"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("manual_off", [False, True])
async def test_occupancy_sensor_reload_changes_nothing(
    hass: HomeAssistant, manual_off: bool
) -> None:
    """Editing a Virtual Occupancy Sensor's options reloads it; no light reacts."""
    hass.states.async_set("binary_sensor.motion_1", "off")
    hass.states.async_set(REAL, "off")
    occupancy = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Chain Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    light = make_light_entry(occupancy="binary_sensor.chain_occupancy")
    await setup_entries(hass, occupancy, light)
    hass.states.async_set("binary_sensor.motion_1", "on")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    if manual_off:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        hass.states.async_set(REAL, "off")
        await settle(hass)
    before = (_state(hass).state, _state(hass).attributes["molight_state"])

    calls = _record_calls(hass)
    assert await hass.config_entries.async_reload(occupancy.entry_id)
    await settle(hass)

    assert hass.states.get("binary_sensor.chain_occupancy").state == "on"
    assert (_state(hass).state, _state(hass).attributes["molight_state"]) == before
    assert _real_calls(calls, "turn_on") == []
    assert _real_calls(calls, "turn_off") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("holder", ["trigger", "maintain"])
@pytest.mark.parametrize("manual_off", [False, True])
async def test_combined_occupancy_sensor_reload_changes_nothing(
    hass: HomeAssistant, holder: str, manual_off: bool
) -> None:
    """Reloading the combined sensor a light uses does not turn the light on again."""
    trigger, maintain = "binary_sensor.trig", "binary_sensor.maint"
    hass.states.async_set(trigger, "off")
    hass.states.async_set(maintain, "off")
    hass.states.async_set(REAL, "off")
    room = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Room",
            CONF_TRIGGER_SENSORS: [trigger],
            CONF_MAINTAIN_SENSORS: [maintain],
        },
    )
    await setup_entries(hass, room, make_light_entry(occupancy="binary_sensor.room"))
    hass.states.async_set(maintain, "on")
    hass.states.async_set(trigger, "on")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    hass.states.async_set(trigger if holder == "maintain" else maintain, "off")
    await settle(hass)
    assert hass.states.get("binary_sensor.room").state == "on"
    if manual_off:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        hass.states.async_set(REAL, "off")
        await settle(hass)
    before = (_state(hass).state, _state(hass).attributes["molight_state"])

    calls = _record_calls(hass)
    assert await hass.config_entries.async_reload(room.entry_id)
    await settle(hass)

    assert hass.states.get("binary_sensor.room").state == "on"
    assert (_state(hass).state, _state(hass).attributes["molight_state"]) == before
    assert _real_calls(calls, "turn_on") == []
    assert _real_calls(calls, "turn_off") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("holder", ["trigger", "maintain"])
@pytest.mark.parametrize("manual_off", [False, True])
async def test_combined_occupancy_constituent_reload_changes_nothing(
    hass: HomeAssistant, holder: str, manual_off: bool
) -> None:
    """Reloading the constituent that holds the room occupied moves no light."""
    hass.states.async_set("binary_sensor.motion_t", "off")
    hass.states.async_set("binary_sensor.motion_m", "off")
    hass.states.async_set(REAL, "off")
    constituents = {
        role: MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
                CONF_NAME: name,
                CONF_OCCUPANCY_SOURCE: source,
                CONF_OCCUPANCY_TIMEOUT: 45,
            },
        )
        for role, name, source in (
            ("trigger", "Trig", "binary_sensor.motion_t"),
            ("maintain", "Maint", "binary_sensor.motion_m"),
        )
    }
    room = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Room",
            CONF_TRIGGER_SENSORS: ["binary_sensor.trig"],
            CONF_MAINTAIN_SENSORS: ["binary_sensor.maint"],
        },
    )
    await setup_entries(
        hass,
        *constituents.values(),
        room,
        make_light_entry(occupancy="binary_sensor.room"),
    )
    hass.states.async_set("binary_sensor.motion_m", "on")
    hass.states.async_set("binary_sensor.motion_t", "on")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    hass.states.async_set(
        "binary_sensor.motion_t" if holder == "maintain" else "binary_sensor.motion_m",
        "off",
    )
    await settle(hass)
    if manual_off:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        hass.states.async_set(REAL, "off")
        await settle(hass)
    before = (_state(hass).state, _state(hass).attributes["molight_state"])

    calls = _record_calls(hass)
    assert await hass.config_entries.async_reload(constituents[holder].entry_id)
    await settle(hass)

    assert hass.states.get("binary_sensor.room").state == "on"
    assert (_state(hass).state, _state(hass).attributes["molight_state"]) == before
    assert _real_calls(calls, "turn_on") == []
    assert _real_calls(calls, "turn_off") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("same_sensor", [True, False])
async def test_occupancy_outage_across_a_settings_switch(
    hass: HomeAssistant, same_sensor: bool
) -> None:
    """Switching settings re-checks standing occupancy, so a sensor unreadable
    at the switch lights the room on its return: a shared sensor's return is a
    replay that applies the switch it missed, and the other settings' sensor is
    seen for the first time."""
    settings_schedule = "binary_sensor.settings_schedule"
    scheduled = "light.scheduled_light"
    other = "binary_sensor.other_occ"
    hass.states.async_set(settings_schedule, "off")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(other, "unavailable")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            schedule=settings_schedule,
            outside={CONF_TURN_OFF_TIMEOUT: 60, CONF_OCCUPANCY_SENSOR: OCC},
            inside={
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_OCCUPANCY_SENSOR: OCC if same_sensor else other,
            },
        ),
    )
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert hass.states.get(scheduled).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": scheduled}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    hass.states.async_set(OCC, "unavailable")
    await settle(hass)
    hass.states.async_set(settings_schedule, "on")
    await settle(hass)
    assert hass.states.get(scheduled).state == "off"

    hass.states.async_set(OCC if same_sensor else other, "on")
    await settle(hass)
    assert hass.states.get(scheduled).state == "on"


@pytest.mark.asyncio
async def test_illuminance_briefly_unavailable_holds_state(hass: HomeAssistant) -> None:
    """Illuminance going unavailable changes nothing; recovery acts on the value."""
    hass.states.async_set(ILLUM, "off")  # dark
    await setup_entries(hass, make_light_entry(occupancy=OCC, illuminance=ILLUM))

    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    hass.states.async_set(ILLUM, "unavailable")
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED

    # Recovery straight to bright forces the lights off (control mode).
    hass.states.async_set(ILLUM, "on")
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_schedule_briefly_unavailable_keeps_window(hass: HomeAssistant) -> None:
    """A follow-mode schedule going unavailable mid-window keeps the lights on."""
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_SCHEDULED

    # Recovery straight to off applies the window end.
    hass.states.async_set(SCHED, "off")
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_schedule_briefly_unavailable_respects_manual_off(
    hass: HomeAssistant,
) -> None:
    """A schedule briefly unavailable mid-window must not undo a manual off.

    The window was already applied; coming back to 'on' with the same
    current_window_start is not a new window start, so a manual off in
    between stands (mirroring the restart-seed behavior).
    """
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    # Manual off mid-window: respected.
    await hass.services.async_call("light", "turn_off", {"entity_id": VIRTUAL})
    await settle(hass)
    assert _state(hass).state == "off"

    # The schedule sensor is briefly unavailable inside the same window.
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [
        SCHEDULE_MODE_FOLLOW,
        SCHEDULE_MODE_GATE_TURN_OFF,
        SCHEDULE_MODE_GATE_SWITCH,
        SCHEDULE_MODE_GATE_KEEP,
    ],
)
@pytest.mark.parametrize("bad", ["unavailable", "unknown"])
async def test_schedule_briefly_unavailable_outside_window_keeps_manual_light(
    hass: HomeAssistant, freezer, mode: str, bad: str
) -> None:
    """Outside any window, off → outage → off is not a window end."""
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(schedule=SCHED, schedule_mode=mode))

    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    freezer.tick(timedelta(seconds=40))
    async_fire_time_changed(hass)
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, bad)
    await settle(hass)
    hass.states.async_set(SCHED, "off")
    await settle(hass)

    assert _real_calls(calls, "turn_off") == []
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    # The timer of the virtual turn-on was not restarted either.
    freezer.tick(timedelta(seconds=21))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("bad", ["unavailable", "unknown"])
async def test_schedule_without_marker_briefly_unavailable_respects_manual_off(
    hass: HomeAssistant, bad: str
) -> None:
    """A schedule without a window marker: on → outage → on is no start."""
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    calls = _record_calls(hass)
    hass.states.async_set(SCHED, bad)
    await settle(hass)
    hass.states.async_set(SCHED, "on")
    await settle(hass)

    assert _real_calls(calls, "turn_on") == []
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_schedule_without_marker_recovery_readopts_light_turned_on_again(
    hass: HomeAssistant, freezer
) -> None:
    """A light turned on during the outage is owned by the window again."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)

    hass.states.async_set(REAL, "off")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_schedule_outage_spanning_a_window_end_applies_it(
    hass: HomeAssistant,
) -> None:
    """A new window's marker after the outage is a start, not a replay."""
    later = "2026-07-03T21:00:00+00:00"
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    hass.states.async_set(SCHED, "on", {"current_window_start": later})
    await settle(hass)

    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED
    assert _state(hass).attributes["schedule_window_start"] == later


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
@pytest.mark.parametrize("bad", ["unavailable", "unknown"])
async def test_gate_briefly_unavailable_inside_window_respects_manual_off(
    hass: HomeAssistant, mode: str, bad: str
) -> None:
    """Inside the window, on → outage → on must not turn the light on again in
    an occupied room."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(occupancy=OCC, schedule=SCHED, schedule_mode=mode)
    )
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    calls = _record_calls(hass)
    hass.states.async_set(SCHED, bad)
    await settle(hass)
    hass.states.async_set(SCHED, "on")
    await settle(hass)

    assert _real_calls(calls, "turn_on") == []
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
@pytest.mark.parametrize("trigger", ["occupancy", "door"])
async def test_gate_recovery_applies_a_start_the_outage_blocked(
    hass: HomeAssistant, freezer, mode: str, trigger: str
) -> None:
    """Occupancy or a door opening during the outage lights the room after it."""
    door = "binary_sensor.door"
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(door, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            occupancy=OCC,
            door=door,
            door_mode=DOOR_MODE_OPEN_CLOSE,
            schedule=SCHED,
            schedule_mode=mode,
        ),
    )

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(OCC if trigger == "occupancy" else door, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("trigger", ["occupancy", "door"])
async def test_gate_recovery_respects_a_manual_off_after_the_blocked_start(
    hass: HomeAssistant, freezer, trigger: str
) -> None:
    """A light turned off manually after the blocked start stays off."""
    door = "binary_sensor.door"
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(door, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            occupancy=OCC,
            door=door,
            door_mode=DOOR_MODE_OPEN_CLOSE,
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        ),
    )

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(OCC if trigger == "occupancy" else door, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    freezer.tick(timedelta(seconds=5))
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    freezer.tick(timedelta(seconds=5))
    await _turn_off_by(hass, "virtual")

    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_briefly_unavailable_with_door_standing_open_respects_manual_off(
    hass: HomeAssistant,
) -> None:
    """A door open since before the outage does not turn the light on again."""
    door = "binary_sensor.door"
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(door, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            door=door,
            door_mode=DOOR_MODE_OPEN_CLOSE,
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
        ),
    )
    hass.states.async_set(door, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_recovery_adopts_light_turned_on_during_outage(
    hass: HomeAssistant, freezer
) -> None:
    """A light lit manually during the outage is held by occupancy after it."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            occupancy=OCC, schedule=SCHED, schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF
        ),
    )
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_schedule_outage_is_not_window_end_on_hold_release(
    hass: HomeAssistant,
) -> None:
    """Releasing an auto-off hold during an outage keeps the applied window."""
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    hass.states.async_set(KEEP_ON, "on")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_FOLLOW,
            keep_on_entities=[KEEP_ON],
        ),
    )
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    hass.states.async_set(SCHED, "unavailable")
    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_manual_off_during_outage_forgets_a_window_that_ended_under_hold(
    hass: HomeAssistant,
) -> None:
    """A pending schedule end off is forgotten once the light is off, even when
    the off came while the schedule was unavailable: a later virtual on is not
    turned off when the hold releases."""
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    hass.states.async_set(KEEP_ON, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_FOLLOW,
            keep_on_entities=[KEEP_ON],
        ),
    )
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(SCHED, "off")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["schedule_window_start"] == MARKER

    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)
    hass.states.async_set(SCHED, "off")
    await settle(hass)
    assert _state(hass).attributes["schedule_window_start"] is None

    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_and_turn_off_outage_does_not_force_off_on_hold_release(
    hass: HomeAssistant,
) -> None:
    """An unavailable Gate and turn off schedule blocks new starts without forcing an
    on light off."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(KEEP_ON, "on")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
            keep_on_entities=[KEEP_ON],
        ),
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)

    hass.states.async_set(SCHED, "unavailable")
    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
async def test_gate_outage_preserves_on_light_but_blocks_new_turn_on(
    hass: HomeAssistant, mode: str
) -> None:
    """Every gate mode fails closed without treating an outage as a boundary."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(OCC, "off")
    await setup_entries(
        hass,
        make_light_entry(occupancy=OCC, schedule=SCHED, schedule_mode=mode),
    )

    # An already-on light is left in its running state when the gate vanishes.
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    # Once off, the unreadable gate blocks a fresh occupancy turn-on.
    hass.states.async_set(REAL, "off")
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "off"
    assert _state(hass).attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
async def test_source_dropout_releases_light_via_virtual_occupancy(
    hass: HomeAssistant, freezer
) -> None:
    """End-to-end: a dead motion sensor no longer holds the lights on forever.

    The virtual occupancy sensor clears itself after its clear-after-unavailable
    timeout (default 60s), and because the clear is not flagged as a false
    detection, the light runs its turn-off timer (anchored to the dropout
    moment) instead of the off delay.
    """
    occupancy = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Chain Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
    )
    light = make_light_entry(occupancy="binary_sensor.chain_occupancy", timeout=300)
    await setup_entries(hass, occupancy, light)

    hass.states.async_set("binary_sensor.motion_1", "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    # The motion sensor falls off the network: nothing happens yet.
    hass.states.async_set("binary_sensor.motion_1", "unavailable")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    # 61s later the virtual occupancy clears itself; the light starts the
    # turn-off timer: the turn-off timeout (300s) anchored to the dropout, so
    # ~239s remain.
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_COUNTDOWN

    # Not the 5s off delay, and not off yet halfway through the timer.
    freezer.tick(timedelta(seconds=120))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "on"

    freezer.tick(timedelta(seconds=120))
    async_fire_time_changed(hass)
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
async def test_unavailable_real_light_counts_as_off(hass: HomeAssistant) -> None:
    """With one light unavailable, the last real off releases the virtual light.

    Pins current behavior: _all_lights_off treats an unavailable light as off,
    so a dead bulb can't hold the virtual light on forever.
    """
    await setup_entries(hass, make_light_entry(lights=[REAL, REAL2]))

    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(REAL2, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_set(REAL2, "unavailable")
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_set(REAL, "off")
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
async def test_registered_light_with_no_state_never_counts_as_off(
    hass: HomeAssistant,
) -> None:
    """A registered member that has not reported a state is not assumed off."""
    registered = er.async_get(hass).async_get_or_create(
        "light", "test", "real2-unique", suggested_object_id="real_2"
    )
    assert registered.entity_id == REAL2
    await setup_entries(hass, make_light_entry(lights=[REAL, REAL2]))

    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    # REAL2 is registered but has no state: its integration has not loaded
    # (yet); turning REAL off must not release the virtual light, since REAL2
    # may well still be lit.
    hass.states.async_set(REAL, "off")
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE


@pytest.mark.asyncio
async def test_deleted_member_light_counts_as_off(hass: HomeAssistant) -> None:
    """A member gone from HA entirely no longer pins the virtual light on.

    A deleted entity loses both its state and its registry entry, and can
    never report again; treating it as "maybe still on" would keep the
    virtual light from ever reaching IDLE on physical offs.
    """
    await setup_entries(hass, make_light_entry(lights=[REAL, REAL2]))

    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(REAL2, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_remove(REAL2)
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_set(REAL, "off")
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_schedule_recovery_readopts_light_physically_turned_on_again(
    hass: HomeAssistant, freezer
) -> None:
    """Coming back from unavailable mid-window re-adopts a light that was cycled
    during the outage.

    While the schedule was unavailable the real light was switched off and
    back on, leaving the machine ACTIVE with a timer. Recovery to the same
    window re-enters SCHEDULED and cancels that timer, so the light stays on
    until the window ends.
    """
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    hass.states.async_set(REAL, "on")  # the real light confirms the turn-on
    await settle(hass)
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)

    # The light is cycled physically during the outage: off, then on again.
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_IDLE
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    # Recovery inside the same window re-adopts it: SCHEDULED, timer gone.
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "on"


@pytest.mark.asyncio
async def test_illuminance_recovery_to_same_bright_keeps_manual_light(
    hass: HomeAssistant,
) -> None:
    """A bright sensor briefly unavailable must not replay the bright edge.

    A virtual turn-on while steadily bright stands (control mode only forces
    off on the bright edge); the sensor coming back to the same value is not
    that edge. The sensor holds through its source's outages, so it is only
    briefly unavailable here as a placeholder while its entry reloads.
    """
    illum = "binary_sensor.illum"
    hass.states.async_set(illum, "on")  # bright
    entry = make_light_entry(illuminance=illum)
    await setup_entries(hass, entry)

    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "on"

    hass.states.async_set(illum, "unavailable", {ATTR_RESTORED: True})
    await settle(hass)
    hass.states.async_set(illum, "on")
    await settle(hass)
    assert hass.states.get(VIRTUAL).state == "on"


# ---------------------------------------------------------------------------
# Follow mode: a member back from unavailable is matched to the schedule
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("booted", ["off", "on"])
async def test_follow_member_recovery_mid_window_reasserts_window(
    hass: HomeAssistant, booted: str
) -> None:
    """A member back from unavailable mid-window is turned on again with the
    scheduled settings.

    Whatever it boots into (off, or lit at its own defaults) is not a
    person's change: the window still owns the lights, so the auto-on brightness
    is re-sent and the machine stays SCHEDULED.
    """
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_FOLLOW,
            auto_on_brightness=40,  # 40% → 102 of 255
        ),
    )
    await settle(hass)
    hass.states.async_set(REAL, "on", {"brightness": 102})
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, booted, {"brightness": 255} if booted == "on" else {})
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_SCHEDULED
    assert state.attributes["brightness"] == 102
    assert [c["brightness"] for c in _real_calls(calls, "turn_on")] == [102]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_member_recovers_lit_outside_window_is_turned_off(
    hass: HomeAssistant, freezer
) -> None:
    """A member booting lit outside the window is turned straight off.

    Regression: unavailable → on used to be read as a physical turn-on and ran
    a fresh timer, so a strip that turns its LEDs on at boot lit the room until
    the timer (or someone) turned it off.
    """
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, "on")
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert len(_real_calls(calls, "turn_off")) == 1
    assert _real_calls(calls, "turn_on") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_member_comes_back_off_outside_window_sends_nothing(
    hass: HomeAssistant,
) -> None:
    """A member that comes back off outside the window already matches: no command."""
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, "off")
    await settle(hass)

    assert _state(hass).state == "off"
    assert _real_calls(calls, "turn_on") == []
    assert _real_calls(calls, "turn_off") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_virtual_on_outside_window_survives_a_member_reboot(
    hass: HomeAssistant,
) -> None:
    """A virtual turn-on outside the window survives a member coming back
    from unavailable: the member was sent a turn-on, so it is no boot-lit strip."""
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_manual_off_mid_window_survives_a_member_reboot(
    hass: HomeAssistant,
) -> None:
    """A manual off mid-window survives a member that comes back from
    unavailable as off, as it does the schedule being briefly unavailable."""
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)

    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_IDLE

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    hass.states.async_set(REAL, "off")
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


async def _start_with_unreadable_member(
    hass: HomeAssistant, boot: str, restored_light: State | None
) -> None:
    """Start HA with the member unreadable: absent, or the registry's
    restored-unavailable placeholder."""
    if restored_light is not None:
        mock_restore_cache(hass, [restored_light])
    if boot == "placeholder":
        hass.states.async_set(REAL, "unavailable", {ATTR_RESTORED: True})
    hass.set_state(CoreState.starting)
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle(hass)


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("boot", ["placeholder", "absent"])
async def test_follow_unreadable_member_at_startup_keeps_manual_off(
    hass: HomeAssistant, boot: str
) -> None:
    """An unreadable member at startup is not a member back from unavailable:
    the manual off that the seed respected survives the member's first real
    state."""
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await _start_with_unreadable_member(
        hass, boot, State(VIRTUAL, "off", {"schedule_window_start": MARKER})
    )
    assert _state(hass).state == "off"

    hass.states.async_set(REAL, "off")
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["schedule_window_start"] == MARKER
    assert _real_calls(calls, "turn_on") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("boot", ["placeholder", "absent"])
async def test_follow_unreadable_member_at_startup_is_adopted_outside_window(
    hass: HomeAssistant, boot: str
) -> None:
    """A member that first reports lit outside the window after startup is
    adopted with a timer, as the startup seed would have done."""
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "off")
    await _start_with_unreadable_member(hass, boot, None)
    assert _state(hass).state == "off"

    hass.states.async_set(REAL, "on")
    await settle(hass)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE
    assert _real_calls(calls, "turn_off") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("back", ["on", "off"])
async def test_follow_member_back_from_unavailable_after_startup_is_matched(
    hass: HomeAssistant, back: str
) -> None:
    """A member's integration reloading writes the same restored placeholder
    as startup does, but after the member was seen it is a member back from
    unavailable: the window is re-asserted whatever the member comes back as."""
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    calls = _record_calls(hass)
    hass.states.async_set(REAL, "unavailable", {ATTR_RESTORED: True})
    await settle(hass)
    hass.states.async_set(REAL, back)
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_SCHEDULED
    assert len(_real_calls(calls, "turn_on")) == 1


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_wrapped_light_reloaded_off_is_not_turned_on(
    hass: HomeAssistant,
) -> None:
    """A wrapped virtual light whose bulb was switched off is not turned on
    again when its entry reloads: the window does not undo the manual off."""
    inner_entry = make_light_entry(name="Inner", lights=[REAL])
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        inner_entry,
        make_light_entry(
            lights=["light.inner"], schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW
        ),
    )
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED

    calls = _record_calls(hass)
    hass.states.async_set(REAL, "off")
    await settle(hass)
    assert await hass.config_entries.async_reload(inner_entry.entry_id)
    await settle(hass)

    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE
    assert state.attributes["last_off_manual"] is not None
    assert _real_calls(calls, "turn_on") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_one_of_two_members_coming_back_off_is_turned_on_again(
    hass: HomeAssistant,
) -> None:
    """One of two member lights coming back off mid-window is turned on
    again, and it alone: it was on before, so it missed nothing but its boot."""
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass,
        make_light_entry(
            lights=[REAL, REAL2], schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW
        ),
    )
    await settle(hass)
    hass.states.async_set(REAL, "on")
    hass.states.async_set(REAL2, "on")
    await settle(hass)

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, "off")
    await settle(hass)

    assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED
    on_calls = _real_calls(calls, "turn_on")
    assert len(on_calls) == 1
    assert on_calls[0]["entity_id"] == [REAL]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_member_recovery_with_schedule_unavailable_falls_through(
    hass: HomeAssistant,
) -> None:
    """With no valid schedule to follow, a member that comes back off is sent the
    light's settings again, as for any light that is on."""
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "on", {"current_window_start": MARKER})
    await setup_entries(
        hass, make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    )
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)

    hass.states.async_set(SCHED, "unavailable")
    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, "off")
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_SCHEDULED
    assert state.attributes["last_off_manual"] is None
    assert len(_real_calls(calls, "turn_on")) == 1


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_follow_member_recovery_outside_window_respects_hold(
    hass: HomeAssistant,
) -> None:
    """A held light is not turned off by a member back from unavailable outside
    the window."""
    calls = _record_calls(hass)
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(KEEP_ON, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(
            schedule=SCHED,
            schedule_mode=SCHEDULE_MODE_FOLLOW,
            keep_on_entities=[KEEP_ON],
        ),
    )
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    calls.clear()
    hass.states.async_set(REAL, "on")
    await settle(hass)

    assert _state(hass).state == "on"
    assert _real_calls(calls, "turn_off") == []


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_mode_member_recovery_is_unchanged(hass: HomeAssistant) -> None:
    """Gate modes do not own the lights: a boot-lit member is adopted as before."""
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    await setup_entries(
        hass,
        make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF),
    )
    await settle(hass)

    hass.states.async_set(REAL, "unavailable")
    await settle(hass)
    hass.states.async_set(REAL, "on")
    await settle(hass)

    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_ACTIVE


# ---------------------------------------------------------------------------
# A reloading input's placeholder keeps its last known value
# ---------------------------------------------------------------------------

LUX = "sensor.lux"
DAYLIGHT = "binary_sensor.daylight"


def _daylight_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
            CONF_NAME: "Daylight",
            CONF_ILLUMINANCE_SOURCE: LUX,
            CONF_ILLUMINANCE_THRESHOLD: 100,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [ILLUMINANCE_MODE_CONTROL, ILLUMINANCE_MODE_GATE_ONLY])
@pytest.mark.parametrize("trigger", ["occupancy", "door"])
async def test_bright_gate_holds_while_the_illuminance_entry_reloads(
    hass: HomeAssistant, mode: str, trigger: str
) -> None:
    """Presence arriving while a bright illuminance sensor reloads stays gated."""
    hass.states.async_set(LUX, "1000")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(DOOR, "off")
    hass.states.async_set(REAL, "off")
    daylight = _daylight_entry()
    light = make_light_entry(
        occupancy=OCC, door=DOOR, illuminance=DAYLIGHT, illuminance_mode=mode
    )
    await setup_entries(hass, daylight, light)
    assert hass.states.get(DAYLIGHT).state == "on"

    assert await hass.config_entries.async_unload(daylight.entry_id)
    await settle(hass)
    placeholder = hass.states.get(DAYLIGHT)
    assert placeholder.state == "unavailable"
    assert placeholder.attributes[ATTR_RESTORED]
    hass.states.async_set(OCC if trigger == "occupancy" else DOOR, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    assert await hass.config_entries.async_setup(daylight.entry_id)
    await settle(hass)
    assert hass.states.get(DAYLIGHT).state == "on"
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["dark", "removed"])
async def test_illuminance_reload_ending_dark_lights_the_occupied_room(
    hass: HomeAssistant, ending: str
) -> None:
    """A sensor back dark, or removed mid-reload, lifts the gate it had kept."""
    hass.states.async_set(LUX, "1000")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    daylight = _daylight_entry()
    light = make_light_entry(occupancy=OCC, illuminance=DAYLIGHT)
    await setup_entries(hass, daylight, light)

    assert await hass.config_entries.async_unload(daylight.entry_id)
    await settle(hass)
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    if ending == "dark":
        hass.states.async_set(LUX, "5")
        assert await hass.config_entries.async_setup(daylight.entry_id)
    else:
        assert await hass.config_entries.async_remove(daylight.entry_id)
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
async def test_bright_control_ends_an_on_period_held_through_a_reload(
    hass: HomeAssistant,
) -> None:
    """Hold release during an illuminance reload still reads the room bright."""
    hass.states.async_set(LUX, "1000")
    hass.states.async_set(KEEP_ON, "on")
    hass.states.async_set(REAL, "off")
    daylight = _daylight_entry()
    light = make_light_entry(illuminance=DAYLIGHT, keep_on_entities=[KEEP_ON])
    await setup_entries(hass, daylight, light)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert _state(hass).state == "on"

    assert await hass.config_entries.async_unload(daylight.entry_id)
    await settle(hass)
    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)
    assert _state(hass).state == "off"


MOTION = "binary_sensor.motion"
VIRTUAL_OCC = "binary_sensor.virtual_occupancy"


def _virtual_occupancy_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Virtual Occupancy",
            CONF_OCCUPANCY_SOURCE: MOTION,
            CONF_OCCUPANCY_TIMEOUT: 0,
            CONF_FALSE_DETECTION_GRACE: 0,
        },
    )


async def _held_room_loses_sensor(
    hass: HomeAssistant, role: str, how: str
) -> MockConfigEntry:
    """Light a room held by occupancy and maintain occupancy sensors, then make one
    unreadable.

    The door is open and a keep-on entity holds too. Returns the entry of
    the unreadable sensor, a real Virtual Occupancy Sensor.
    """
    hass.states.async_set(MOTION, "on")
    hass.states.async_set(OCC, "on")
    hass.states.async_set(DOOR, "on")
    hass.states.async_set(KEEP_ON, "on")
    hass.states.async_set(REAL, "off")
    sensor = _virtual_occupancy_entry()
    roles = {"occupancy": OCC, "maintain": OCC, role: VIRTUAL_OCC}
    light = make_light_entry(
        **roles, door=DOOR, door_mode=DOOR_MODE_OPEN_CLOSE, keep_on_entities=[KEEP_ON]
    )
    await setup_entries(hass, sensor, light)
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    if how == "reload":
        assert await hass.config_entries.async_unload(sensor.entry_id)
    else:
        hass.states.async_set(VIRTUAL_OCC, how)
    await settle(hass)
    assert hass.states.get(VIRTUAL_OCC).state in ("unavailable", "unknown")
    return sensor


async def _release_other_holds(hass: HomeAssistant, freezer) -> None:
    """Clear every hold but the unreadable sensor's and wait past the timeout."""
    for entity_id in (OCC, DOOR, KEEP_ON):
        hass.states.async_set(entity_id, "off")
        await settle(hass)
        assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED
    freezer.tick(timedelta(seconds=120))
    async_fire_time_changed(hass)
    await settle(hass)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["occupancy", "maintain"])
@pytest.mark.parametrize("how", ["reload", "unavailable", "unknown"])
@pytest.mark.parametrize("back", ["on", "off"])
async def test_unreadable_sensor_keeps_its_hold_while_other_holds_release(
    hass: HomeAssistant, freezer, role: str, how: str, back: str
) -> None:
    """An occupancy or maintain occupancy sensor that reloads or goes unavailable
    keeps its hold.

    The other of the two sensors clearing, the door closing and a keep-on entity
    releasing meanwhile start no timer; what the sensor reports when it
    returns decides.
    """
    sensor = await _held_room_loses_sensor(hass, role, how)
    await _release_other_holds(hass, freezer)
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED

    if how == "reload":
        hass.states.async_set(MOTION, back)
        assert await hass.config_entries.async_setup(sensor.entry_id)
    else:
        hass.states.async_set(VIRTUAL_OCC, back)
    await settle(hass)
    assert hass.states.get(VIRTUAL_OCC).state == back
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == (
        STATE_OCCUPIED if back == "on" else STATE_COUNTDOWN
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["occupancy", "maintain"])
async def test_sensor_removed_mid_reload_releases_its_hold(
    hass: HomeAssistant, freezer, role: str
) -> None:
    """A sensor deleted while unloaded is no outage: the light gets a timer."""
    sensor = await _held_room_loses_sensor(hass, role, "reload")
    hass.states.async_set(REAL, "on")  # the light reloads, and adopts it
    await _release_other_holds(hass, freezer)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    assert await hass.config_entries.async_remove(sensor.entry_id)
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "off"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["occupancy", "maintain"])
async def test_last_known_presence_does_not_adopt_a_light_lit_meanwhile(
    hass: HomeAssistant, role: str
) -> None:
    """Only a hold the sensor had is kept: a later turn-on runs its timer."""
    hass.states.async_set(OCC, "on")
    hass.states.async_set(REAL, "off")
    await setup_entries(hass, make_light_entry(**{role: OCC}))
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(OCC, "unavailable")
    await settle(hass)

    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE


WINDOW_SOURCE = "binary_sensor.window_source"
WINDOW = "binary_sensor.window"


def _window_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Window",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: WINDOW_SOURCE,
        },
    )


async def _occupied_room_loses_gate(
    hass: HomeAssistant, mode: str, how: str, *, window: str = "on"
) -> MockConfigEntry:
    """Hold a schedule-gated room by occupancy, maintain, door and keep-on; drop the
    gate."""
    hass.states.async_set(WINDOW_SOURCE, window)
    for entity_id in (OCC, "binary_sensor.maintain", DOOR, KEEP_ON):
        hass.states.async_set(entity_id, "on")
    hass.states.async_set(REAL, "off")
    schedule = _window_entry()
    light = make_light_entry(
        occupancy=OCC,
        maintain="binary_sensor.maintain",
        door=DOOR,
        door_mode=DOOR_MODE_OPEN_CLOSE,
        keep_on_entities=[KEEP_ON],
        schedule=WINDOW,
        schedule_mode=mode,
    )
    await setup_entries(hass, schedule, light)
    await settle(hass)
    if window == "off":
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
        )
        await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED

    if how == "source":
        hass.states.async_set(WINDOW_SOURCE, "unavailable")
    else:
        assert await hass.config_entries.async_unload(schedule.entry_id)
    await settle(hass)
    assert hass.states.get(WINDOW).state == "unavailable"
    return schedule


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
@pytest.mark.parametrize("how", ["source", "reload"])
async def test_gate_outage_keeps_the_hold_of_an_occupied_room(
    hass: HomeAssistant, freezer, mode: str, how: str
) -> None:
    """Other holds releasing while an active gate is unreadable start no timer.

    The sensor stays occupied throughout: the outage is not the window ending, and
    the window that returns finds the room still lit.
    """
    schedule = await _occupied_room_loses_gate(hass, mode, how)
    for entity_id in ("binary_sensor.maintain", DOOR, KEEP_ON):
        hass.states.async_set(entity_id, "off")
        await settle(hass)
        assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED
    freezer.tick(timedelta(seconds=120))
    async_fire_time_changed(hass)
    await settle(hass)
    assert _state(hass).state == "on"

    if how == "source":
        hass.states.async_set(WINDOW_SOURCE, "on")
    else:
        assert await hass.config_entries.async_setup(schedule.entry_id)
    await settle(hass)
    assert hass.states.get(WINDOW).state == "on"
    state = _state(hass)
    assert state.state == "on"
    assert state.attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_window_that_ended_during_its_outage_turns_the_room_off(
    hass: HomeAssistant,
) -> None:
    """A Gate and turn off schedule back off is a real window end, whoever is in the
    room."""
    await _occupied_room_loses_gate(hass, SCHEDULE_MODE_GATE_TURN_OFF, "source")
    hass.states.async_set(KEEP_ON, "off")
    await settle(hass)
    assert _state(hass).state == "on"

    hass.states.async_set(WINDOW_SOURCE, "off")
    await settle(hass)
    state = _state(hass)
    assert state.state == "off"
    assert state.attributes["molight_state"] == STATE_IDLE


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
async def test_gate_outage_outside_the_window_keeps_occupancy_gated(
    hass: HomeAssistant,
) -> None:
    """Last known outside its window, an unreadable Gate and turn off schedule still
    gates."""
    await _occupied_room_loses_gate(
        hass, SCHEDULE_MODE_GATE_TURN_OFF, "source", window="off"
    )
    hass.states.async_set(KEEP_ON, "off")
    hass.states.async_set(DOOR, "off")
    await settle(hass)
    hass.states.async_set("binary_sensor.maintain", "off")
    await settle(hass)
    assert _state(hass).attributes["molight_state"] == STATE_COUNTDOWN


ROOM = "binary_sensor.room"


async def _visit_sensor(hass: HomeAssistant, kind: str) -> tuple[str, list]:
    """Set up an occupancy sensor of a kind over MOTION, clear.

    Returns its entity ID and the entries to reload it: a Virtual Occupancy
    Sensor, a combined sensor over one, or MOTION itself (no entries).
    """
    hass.states.async_set(MOTION, "off")
    if kind == "raw":
        return MOTION, []
    sensor = _virtual_occupancy_entry()
    if kind == "virtual":
        await setup_entries(hass, sensor)
        return VIRTUAL_OCC, [sensor]
    room = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
            CONF_NAME: "Room",
            CONF_TRIGGER_SENSORS: [VIRTUAL_OCC],
            CONF_MAINTAIN_SENSORS: [],
        },
    )
    await setup_entries(hass, sensor, room)
    return ROOM, [room] if kind == "combined" else [sensor, room]


async def _reload_sensor(hass: HomeAssistant, entries: list) -> None:
    """Reload a visit sensor's entries; a real one goes unavailable and returns."""
    for entry in entries:
        assert await hass.config_entries.async_reload(entry.entry_id)
        await settle(hass)
    if not entries:
        hass.states.async_set(MOTION, "unavailable")
        await settle(hass)
        hass.states.async_set(MOTION, "on")
        await settle(hass)


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
@pytest.mark.parametrize("kind", ["raw", "virtual", "combined", "nested"])
@pytest.mark.parametrize("fresh", [False, True])
async def test_gate_recovery_tells_a_reloaded_visit_from_a_new_one(
    hass: HomeAssistant, freezer, mode: str, kind: str, fresh: bool
) -> None:
    """A sensor reloading during a gate outage is not a visit starting.

    The light was turned off manually during the outage: the visit from before
    it leaves the room dark when the gate returns, however the sensor's
    reload dated its state. A visit that did start meanwhile lights it.
    """
    hass.states.async_set(WINDOW_SOURCE, "on")
    hass.states.async_set(REAL, "off")
    sensor, entries = await _visit_sensor(hass, kind)
    light = make_light_entry(occupancy=sensor, schedule=WINDOW, schedule_mode=mode)
    await setup_entries(hass, _window_entry(), light)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(MOTION, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(WINDOW_SOURCE, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    if fresh:
        freezer.tick(timedelta(seconds=1))
        hass.states.async_set(MOTION, "off")
        await settle(hass)
        freezer.tick(timedelta(seconds=1))
        hass.states.async_set(MOTION, "on")
        await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await _reload_sensor(hass, entries)
    assert hass.states.get(sensor).state == "on"
    assert _state(hass).state == "off"

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(WINDOW_SOURCE, "on")
    await settle(hass)
    assert _state(hass).state == ("on" if fresh else "off")


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("fresh", [False, True])
async def test_gate_recovery_tells_an_unavailable_door_from_an_opening(
    hass: HomeAssistant, freezer, fresh: bool
) -> None:
    """A held-open door briefly unavailable during a gate outage did not open."""
    hass.states.async_set(WINDOW_SOURCE, "on")
    hass.states.async_set(DOOR, "off")
    hass.states.async_set(REAL, "off")
    light = make_light_entry(
        door=DOOR,
        door_mode=DOOR_MODE_OPEN_CLOSE,
        schedule=WINDOW,
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    await setup_entries(hass, _window_entry(), light)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(DOOR, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(WINDOW_SOURCE, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)
    if fresh:
        freezer.tick(timedelta(seconds=1))
        hass.states.async_set(DOOR, "off")
        await settle(hass)
        freezer.tick(timedelta(seconds=1))
        hass.states.async_set(DOOR, "on")
        await settle(hass)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(DOOR, "unavailable")
    await settle(hass)
    hass.states.async_set(DOOR, "on")
    await settle(hass)
    assert _state(hass).state == "off"

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(WINDOW_SOURCE, "on")
    await settle(hass)
    assert _state(hass).state == ("on" if fresh else "off")


# ---------------------------------------------------------------------------
# An input the light could not read when it seeded: its first state is no edge
# ---------------------------------------------------------------------------


async def _reseed_light(hass: HomeAssistant, light: MockConfigEntry, how: str) -> None:
    """Make the light seed again: an options reload, a restart, or the reload
    that follows an entity ID change of the occupancy sensor it uses."""
    if how == "reload":
        assert await hass.config_entries.async_reload(light.entry_id)
    elif how == "restart":
        await restart_entries(hass, light)
    else:
        await change_entity_id(hass, VIRTUAL_OCC, "binary_sensor.virtual_occupancy_2")
    await settle(hass)


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
@pytest.mark.parametrize(
    ("kind", "how"),
    [
        ("raw", "reload"),
        ("raw", "restart"),
        ("virtual", "reload"),
        ("virtual", "restart"),
        ("virtual", "entity_id_change"),
        ("combined", "reload"),
        ("combined", "restart"),
    ],
)
@pytest.mark.parametrize("fresh", [False, True])
async def test_gate_recovery_after_the_light_seeds_again_keeps_a_manual_off(
    hass: HomeAssistant, freezer, mode: str, kind: str, how: str, fresh: bool
) -> None:
    """A light that seeds during a gate outage takes its end for no window start.

    The visit from before the manual off leaves the room dark when the gate
    returns. One that started since lights it, when its sensor can date it.
    """
    hass.states.async_set(WINDOW_SOURCE, "on")
    hass.states.async_set(REAL, "off")
    sensor, _entries = await _visit_sensor(hass, kind)
    light = make_light_entry(occupancy=sensor, schedule=WINDOW, schedule_mode=mode)
    await setup_entries(hass, _window_entry(), light)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(MOTION, "on")
    await settle(hass)
    assert _state(hass).state == "on"

    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(WINDOW_SOURCE, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "off")
    await settle(hass)
    if fresh:
        freezer.tick(timedelta(seconds=1))
        hass.states.async_set(MOTION, "off")
        await settle(hass)
        freezer.tick(timedelta(seconds=1))
        hass.states.async_set(MOTION, "on")
        await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await _reseed_light(hass, light, how)
    assert _state(hass).state == "off"

    freezer.tick(timedelta(seconds=1))
    calls = record_service_calls(hass)
    hass.states.async_set(WINDOW_SOURCE, "on")
    await settle(hass)
    assert hass.states.get(WINDOW).state == "on"
    lit = fresh and kind != "raw"
    assert light_targets(calls, "turn_on") == ([[REAL]] if lit else [])
    assert _state(hass).state == ("on" if lit else "off")


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("how", ["reload", "restart"])
@pytest.mark.parametrize("manual_off", [True, False])
async def test_gate_recovery_after_the_light_seeds_again_with_the_door_held_open(
    hass: HomeAssistant, freezer, how: str, manual_off: bool
) -> None:
    """The open door turns nothing on again over a manual off, and a room it
    never lit."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(DOOR, "off")
    hass.states.async_set(REAL, "off")
    light = make_light_entry(
        door=DOOR,
        door_mode=DOOR_MODE_OPEN_CLOSE,
        schedule=SCHED,
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    await setup_entries(hass, light)
    if manual_off:
        hass.states.async_set(DOOR, "on")
        await settle(hass)
        assert _state(hass).state == "on"
        freezer.tick(timedelta(seconds=1))
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        hass.states.async_set(REAL, "off")
        await settle(hass)
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    if not manual_off:
        # Opened during the outage, which blocked it.
        hass.states.async_set(DOOR, "on")
        await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await _reseed_light(hass, light, how)
    assert _state(hass).state == "off"

    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).state == ("off" if manual_off else "on")


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode",
    [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH, SCHEDULE_MODE_GATE_KEEP],
)
@pytest.mark.parametrize("how", ["reload", "restart"])
async def test_gate_start_an_outage_blocked_is_applied_after_the_light_seeds_again(
    hass: HomeAssistant, freezer, mode: str, how: str
) -> None:
    """Someone who walked in during the outage is lit when the gate returns."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(REAL, "off")
    light = make_light_entry(occupancy=OCC, schedule=SCHED, schedule_mode=mode)
    await setup_entries(hass, light)
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(OCC, "on")
    await settle(hass)
    assert _state(hass).state == "off"
    await _reseed_light(hass, light, how)
    assert _state(hass).state == "off"

    hass.states.async_set(SCHED, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize(
    "mode", [SCHEDULE_MODE_GATE_TURN_OFF, SCHEDULE_MODE_GATE_SWITCH]
)
@pytest.mark.parametrize("how", ["reload", "restart"])
async def test_gate_reading_off_after_the_light_seeds_again_ends_no_window(
    hass: HomeAssistant, freezer, mode: str, how: str
) -> None:
    """A light on through the outage keeps the timer its seed gave it."""
    hass.states.async_set(SCHED, "on")
    hass.states.async_set(REAL, "off")
    light = make_light_entry(schedule=SCHED, schedule_mode=mode)
    await setup_entries(hass, light)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": VIRTUAL}, blocking=True
    )
    hass.states.async_set(REAL, "on")
    await settle(hass)
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    await _reseed_light(hass, light, how)
    assert _state(hass).attributes["molight_state"] == STATE_ACTIVE

    calls = record_service_calls(hass)
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    hass.states.async_set(SCHED, "off")
    await settle(hass)
    assert light_targets(calls, "turn_off") == []
    assert _state(hass).state == "on"
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await settle(hass)
    assert light_targets(calls, "turn_off") == [[REAL]]


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("how", ["reload", "restart"])
@pytest.mark.parametrize("window", ["on", "off"])
async def test_follow_schedule_without_a_marker_first_read_after_a_seed_is_no_edge(
    hass: HomeAssistant, how: str, window: str
) -> None:
    """A manual off inside the window, or a manual on outside it, stands."""
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(REAL, "off")
    light = make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW)
    await setup_entries(hass, light)
    service = "turn_off" if window == "on" else "turn_on"
    if window == "on":
        hass.states.async_set(SCHED, "on")
        await settle(hass)
        hass.states.async_set(REAL, "on")
        await settle(hass)
        assert _state(hass).attributes["molight_state"] == STATE_SCHEDULED
    await hass.services.async_call("light", service, {"entity_id": VIRTUAL})
    hass.states.async_set(REAL, "off" if window == "on" else "on")
    await settle(hass)
    hass.states.async_set(SCHED, "unavailable")
    await settle(hass)
    await _reseed_light(hass, light, how)

    calls = record_service_calls(hass)
    hass.states.async_set(SCHED, window)
    await settle(hass)
    assert light_targets(calls, "turn_on") == []
    assert light_targets(calls, "turn_off") == []
    assert _state(hass).state == ("off" if window == "on" else "on")


@pytest.mark.asyncio
@pytest.mark.regular_virtual_light_only
@pytest.mark.parametrize("how", ["reload", "restart"])
@pytest.mark.parametrize("presence", ["occupancy", "door"])
@pytest.mark.parametrize("manual_off", [True, False])
async def test_illuminance_first_read_dark_after_a_seed_keeps_a_manual_off(
    hass: HomeAssistant, freezer, how: str, presence: str, manual_off: bool
) -> None:
    """The seed already counted the unreadable sensor as dark: nothing got darker."""
    hass.states.async_set(ILLUM, "off")
    hass.states.async_set(OCC, "off")
    hass.states.async_set(DOOR, "off")
    hass.states.async_set(REAL, "off")
    light = make_light_entry(
        occupancy=OCC,
        door=DOOR,
        door_mode=DOOR_MODE_OPEN_CLOSE,
        illuminance=ILLUM,
        illuminance_mode=ILLUMINANCE_MODE_GATE_ONLY,
    )
    await setup_entries(hass, light)
    hass.states.async_set(OCC if presence == "occupancy" else DOOR, "on")
    await settle(hass)
    assert _state(hass).state == "on"
    hass.states.async_set(REAL, "on")
    await settle(hass)
    freezer.tick(timedelta(seconds=1))
    hass.states.async_set(ILLUM, "unavailable", {ATTR_RESTORED: True})
    await settle(hass)
    if manual_off:
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": VIRTUAL}, blocking=True
        )
        hass.states.async_set(REAL, "off")
        await settle(hass)
    freezer.tick(timedelta(seconds=1))
    await _reseed_light(hass, light, how)

    calls = record_service_calls(hass)
    hass.states.async_set(ILLUM, "off")
    await settle(hass)
    assert light_targets(calls, "turn_on") == []
    assert _state(hass).state == ("off" if manual_off else "on")
    if not manual_off:
        assert _state(hass).attributes["molight_state"] == STATE_OCCUPIED
