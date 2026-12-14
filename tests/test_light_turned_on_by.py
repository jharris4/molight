"""The turned_on_by attribute: why the current on-period started.

It is the reason of the turned_on event that began the on-period, and null
while the light is off or at standby, or when no turned_on began it. The
tests that read the stored value check a clear that the published attribute
cannot show, because the light is off when it is made.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from homeassistant.core import State
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import mock_restore_cache

from custom_components.molight.const import (
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_OCCUPANCY_SENSOR,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    ILLUMINANCE_MODE_CONTROL,
    REASON_DOOR,
    REASON_ILLUMINANCE,
    REASON_OCCUPANCY,
    REASON_PHYSICAL,
    REASON_RESUME,
    REASON_SCHEDULE_START,
    REASON_STARTUP,
    REASON_TURN_ON_TRIGGER,
    REASON_VIRTUAL,
    REASON_WRAPPED,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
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
    make_scheduled_light_entry,
    restart_entries,
    settle,
    setup_entries,
)
from tests.events import tick
from tests.real_entities import FadingLight, add_real
from tests.test_light_nested import INNER, INNER_OCC, OUTER, _nested
from tests.test_light_selection import (
    _begin_turn_on,
    _drain,
    _one_device,
    _park_automatic_turn_on,
    _run_script,
    _selection_entry,
    _SlowSelect,
    _stop_script,
)
from tests.test_light_unavailable import _OFFLINE, _MemberLight

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

pytestmark = pytest.mark.usefixtures("virtual_light_behavior_variant")
regular_only = pytest.mark.regular_virtual_light_only

OCC = "binary_sensor.occ"
DOOR = "binary_sensor.door"
ILLUM = "binary_sensor.illum"
SCHED = "binary_sensor.sched"
SETTINGS_SCHEDULE = "binary_sensor.settings_schedule"
LOCK = "lock.back_door"
REAL = "light.real_1"
REAL_2 = "light.real_2"
VIRTUAL = "light.matrix_light"
SCHEDULED = "light.scheduled_light"
# The light, its real light and its select entity in the selection helpers.
SELECTION = "light.selection_light"
AMBIENT = "light.ambient"
THEME = "select.ambient_theme"
MARKER = "2026-01-14T18:00:00+00:00"
TRIGGER = {"platform": "state", "entity_id": [LOCK], "to": "unlocked"}


@pytest.fixture(autouse=True)
def _theme(hass: HomeAssistant) -> None:
    hass.states.async_set(THEME, "Normal")


def _shown(
    hass: HomeAssistant, entity_id: str = VIRTUAL
) -> tuple[str, str, str | None]:
    """The light's on/off, its machine state and the published turned_on_by."""
    state = hass.states.get(entity_id)
    attributes = state.attributes
    return state.state, attributes["molight_state"], attributes["turned_on_by"]


def _stored(hass: HomeAssistant, entity_id: str = VIRTUAL) -> str | None:
    """The stored value, which the attribute hides while the light is off."""
    return hass.data["entity_components"]["light"].get_entity(entity_id)._turned_on_by


async def _set(hass: HomeAssistant, entity_id: str, state: str, **attributes) -> None:
    hass.states.async_set(entity_id, state, attributes)
    await settle(hass)


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": entity_id, **data}, blocking=True
    )
    await settle(hass)


async def _setup(hass: HomeAssistant, entry, **states: str) -> None:
    hass.states.async_set(REAL, "off")
    for entity_id, state in states.items():
        hass.states.async_set(entity_id.replace("__", "."), state)
    await setup_entries(hass, entry)
    await settle(hass)


def _porch(**kwargs):
    """A Virtual Scheduled Light at standby inside its schedule."""
    return make_scheduled_light_entry(
        outside={CONF_TURN_OFF_TIMEOUT: 30},
        inside={
            CONF_TURN_OFF_TIMEOUT: 30,
            CONF_OCCUPANCY_SENSOR: OCC,
            CONF_AUTO_ON_BRIGHTNESS: 100,
            CONF_STANDBY_BRIGHTNESS: 20,
        },
        **kwargs,
    )


# ---------------------------------------------------------------------------
# Each reason
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason",
    [
        REASON_VIRTUAL,
        REASON_PHYSICAL,
        REASON_OCCUPANCY,
        REASON_DOOR,
        REASON_TURN_ON_TRIGGER,
    ],
)
async def test_names_what_turned_the_light_on(hass: HomeAssistant, reason: str) -> None:
    """Null while off, the reason while on, and null again after the off."""
    assert await async_setup_component(hass, "homeassistant", {})
    await _setup(
        hass,
        make_light_entry(occupancy=OCC, door=DOOR, turn_on_triggers=[TRIGGER]),
        binary_sensor__occ="off",
        binary_sensor__door="off",
        lock__back_door="locked",
    )
    assert _shown(hass) == ("off", STATE_IDLE, None)

    if reason == REASON_VIRTUAL:
        await _call(hass, "turn_on", VIRTUAL)
    elif reason == REASON_PHYSICAL:
        await _set(hass, REAL, "on", brightness=120)
    elif reason == REASON_OCCUPANCY:
        await _set(hass, OCC, "on")
    elif reason == REASON_DOOR:
        await _set(hass, DOOR, "on")
    else:
        await _set(hass, LOCK, "unlocked")
    assert _shown(hass)[0::2] == ("on", reason)

    await _call(hass, "turn_off", VIRTUAL)
    assert _shown(hass) == ("off", STATE_IDLE, None)


async def test_going_dark_names_illuminance_and_a_resumed_on_period_resume(
    hass: HomeAssistant, freezer
) -> None:
    await _setup(
        hass,
        make_light_entry(
            occupancy=OCC, illuminance=ILLUM, illuminance_mode=ILLUMINANCE_MODE_CONTROL
        ),
        binary_sensor__occ="off",
        binary_sensor__illum="on",
    )
    await _set(hass, OCC, "on")
    assert _shown(hass) == ("off", STATE_IDLE, None)
    await _set(hass, ILLUM, "off")
    assert _shown(hass) == ("on", STATE_OCCUPIED, REASON_ILLUMINANCE)

    await _set(hass, OCC, "off")
    await tick(hass, freezer, 20)
    await _set(hass, ILLUM, "on")
    assert _shown(hass) == ("off", STATE_IDLE, None)
    await tick(hass, freezer, 10)
    await _set(hass, ILLUM, "off")
    assert _shown(hass)[0::2] == ("on", REASON_RESUME)


@regular_only
async def test_follow_window_start_names_schedule_start(hass: HomeAssistant) -> None:
    await _setup(
        hass,
        make_light_entry(schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW),
        binary_sensor__sched="off",
    )
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    assert _shown(hass)[0::2] == ("on", REASON_SCHEDULE_START)

    await _set(hass, SCHED, "off")
    assert _shown(hass) == ("off", STATE_IDLE, None)


async def test_new_light_finding_its_real_light_on_names_startup(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set(REAL, "on", {"brightness": 120})
    await setup_entries(hass, make_light_entry())
    await settle(hass)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_STARTUP)


@regular_only
async def test_wrapped_light_lighting_itself_names_wrapped(hass: HomeAssistant) -> None:
    """The outer light says wrapped, the wrapped light its own reason."""
    hass.states.async_set(INNER_OCC, "off")
    inner = make_light_entry(
        name="Inner", lights=[REAL], timeout=60, occupancy=INNER_OCC
    )
    await _nested(hass, "regular", inner=inner)

    await _set(hass, INNER_OCC, "on")
    assert _shown(hass, INNER)[0::2] == ("on", REASON_OCCUPANCY)
    assert _shown(hass, OUTER)[0::2] == ("on", REASON_WRAPPED)

    await _call(hass, "turn_off", OUTER)
    assert _shown(hass, OUTER) == ("off", STATE_IDLE, None)
    await _call(hass, "turn_on", OUTER)
    assert _shown(hass, OUTER)[0::2] == ("on", REASON_VIRTUAL)
    assert _shown(hass, INNER)[0::2] == ("on", REASON_VIRTUAL)


# ---------------------------------------------------------------------------
# During an on-period
# ---------------------------------------------------------------------------


async def test_does_not_change_during_the_on_period(
    hass: HomeAssistant, freezer
) -> None:
    """A dim, a turn-on of the light that is on and a second visit leave it."""
    await _setup(hass, make_light_entry(occupancy=OCC), binary_sensor__occ="off")
    await _set(hass, OCC, "on")
    await _set(hass, REAL, "on", brightness=255)
    assert _shown(hass) == ("on", STATE_OCCUPIED, REASON_OCCUPANCY)

    await _set(hass, REAL, "on", brightness=80)
    assert _shown(hass)[2] == REASON_OCCUPANCY
    await _call(hass, "turn_on", VIRTUAL, brightness=200)
    assert _shown(hass)[2] == REASON_OCCUPANCY
    await _set(hass, OCC, "off")
    await tick(hass, freezer, 10)
    await _set(hass, OCC, "on")
    assert _shown(hass) == ("on", STATE_OCCUPIED, REASON_OCCUPANCY)


async def test_stays_through_the_off_warning_and_a_re_trigger(
    hass: HomeAssistant, freezer
) -> None:
    await _setup(hass, make_light_entry(effect_duration=10, warn_duration=10))
    await _call(hass, "turn_on", VIRTUAL)
    await _set(hass, REAL, "on", brightness=255)

    await tick(hass, freezer, 61)
    assert _shown(hass) == ("on", STATE_EFFECT, REASON_VIRTUAL)
    await tick(hass, freezer, 10)
    assert _shown(hass) == ("on", STATE_WARN, REASON_VIRTUAL)
    await _set(hass, REAL, "on", brightness=90)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_VIRTUAL)

    for seconds in (61, 10, 11):
        await tick(hass, freezer, seconds)
    assert _shown(hass) == ("off", STATE_IDLE, None)


# ---------------------------------------------------------------------------
# Standby
# ---------------------------------------------------------------------------


@regular_only
async def test_null_at_standby_and_a_raise_starts_a_new_on_period(
    hass: HomeAssistant, freezer
) -> None:
    await _setup(
        hass, _porch(), binary_sensor__occ="off", binary_sensor__settings_schedule="off"
    )
    await _set(hass, SETTINGS_SCHEDULE, "on")
    assert _shown(hass, SCHEDULED) == ("on", STATE_STANDBY, None)

    await _set(hass, OCC, "on")
    assert _shown(hass, SCHEDULED) == ("on", STATE_OCCUPIED, REASON_OCCUPANCY)
    await _set(hass, OCC, "off")
    await tick(hass, freezer, 31)
    assert _shown(hass, SCHEDULED) == ("on", STATE_STANDBY, None)

    await _call(hass, "turn_on", SCHEDULED)
    assert _shown(hass, SCHEDULED) == ("on", STATE_ACTIVE, REASON_VIRTUAL)


@regular_only
@pytest.mark.parametrize(
    "end_action", [SCHEDULE_END_ACTION_SWITCH, SCHEDULE_END_ACTION_KEEP]
)
async def test_light_at_standby_that_a_schedule_boundary_leaves_on_shows_null(
    hass: HomeAssistant, end_action: str
) -> None:
    """Its turned_on had standby set, and none was sent at the boundary."""
    await _setup(
        hass,
        _porch(schedule_end_action=end_action),
        binary_sensor__occ="off",
        binary_sensor__settings_schedule="off",
    )
    await _set(hass, SETTINGS_SCHEDULE, "on")
    assert _shown(hass, SCHEDULED) == ("on", STATE_STANDBY, None)

    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _shown(hass, SCHEDULED) == ("on", STATE_ACTIVE, None)


# ---------------------------------------------------------------------------
# A turn-on waiting for its selection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("trigger", [REASON_VIRTUAL, REASON_OCCUPANCY])
async def test_turn_on_of_a_light_that_is_off_shows_its_reason_during_the_wait(
    hass: HomeAssistant, trigger: str
) -> None:
    select = _SlowSelect(hass)
    turn_on = await _begin_turn_on(hass, select, trigger)
    assert _shown(hass, SELECTION)[0::2] == ("on", trigger)
    assert hass.states.get(AMBIENT).state == "off"

    select.release.set()
    if turn_on:
        await turn_on
    await settle(hass)
    assert _shown(hass, SELECTION)[0::2] == ("on", trigger)


async def _selection_porch(hass: HomeAssistant, select: _SlowSelect, **kwargs) -> None:
    """Bring a Virtual Scheduled Light with a selection to standby."""
    hass.states.async_set(AMBIENT, "off")
    hass.states.async_set(SETTINGS_SCHEDULE, "off")
    await setup_entries(
        hass,
        make_scheduled_light_entry(
            name="Selection Light",
            lights=[AMBIENT],
            outside={CONF_TURN_OFF_TIMEOUT: 60},
            inside={
                CONF_TURN_OFF_TIMEOUT: 60,
                CONF_TURN_ON_SELECTION_ENTITIES: [THEME],
                CONF_TURN_ON_SELECTION_OPTION: "Cozy",
                CONF_STANDBY_BRIGHTNESS: 20,
            },
            **kwargs,
        ),
    )
    hass.states.async_set(SETTINGS_SCHEDULE, "on")
    await asyncio.wait_for(select.started.wait(), 2)
    select.release.set()
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_STANDBY, None)
    select.started.clear()
    select.release.clear()


@regular_only
async def test_turn_on_of_a_light_at_standby_shows_its_reason_once_it_leaves_standby(
    hass: HomeAssistant,
) -> None:
    select = _SlowSelect(hass)
    await _selection_porch(hass, select)
    turn_on = hass.async_create_task(
        hass.services.async_call(
            "light", "turn_on", {"entity_id": SELECTION}, blocking=True
        )
    )
    await asyncio.wait_for(select.started.wait(), 2)
    assert _shown(hass, SELECTION) == ("on", STATE_STANDBY, None)

    select.release.set()
    await turn_on
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_ACTIVE, REASON_VIRTUAL)


# ---------------------------------------------------------------------------
# A turn-on cancelled while it waits
# ---------------------------------------------------------------------------


async def test_script_stopped_during_the_wait_clears_the_reason(
    hass: HomeAssistant,
) -> None:
    """The light stays off after its turned_on, and nothing else clears it."""
    select = _SlowSelect(hass)
    hass.states.async_set(AMBIENT, "off")
    await setup_entries(hass, _selection_entry())
    await _run_script(hass, 200)
    await asyncio.wait_for(select.started.wait(), 2)
    assert _shown(hass, SELECTION)[0::2] == ("on", REASON_VIRTUAL)

    await _stop_script(hass)
    assert _shown(hass, SELECTION) == ("off", STATE_IDLE, None)
    assert _stored(hass, SELECTION) is None
    select.release.set()
    await settle(hass)


async def test_script_stopped_during_the_wait_leaves_a_newer_turn_on_its_reason(
    hass: HomeAssistant,
) -> None:
    select = _SlowSelect(hass)
    hass.states.async_set(AMBIENT, "off")
    await setup_entries(hass, _selection_entry())
    await _run_script(hass, 200)
    turn_on = hass.async_create_task(
        hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": SELECTION, "brightness": 50},
            blocking=True,
        )
    )
    await _drain(hass)

    await _stop_script(hass)
    assert _shown(hass, SELECTION)[0::2] == ("on", REASON_VIRTUAL)
    select.release.set()
    await turn_on
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_ACTIVE, REASON_VIRTUAL)


async def test_script_stopped_during_the_wait_leaves_occupancy_its_reason(
    hass: HomeAssistant,
) -> None:
    """Occupancy had the light on first, and gets its lights after all."""
    select = await _park_automatic_turn_on(hass, auto_on_brightness=40)
    await _run_script(hass, 200)

    await _stop_script(hass)
    select.release.set()
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_OCCUPIED, REASON_OCCUPANCY)


async def test_script_stopped_after_occupancy_arrived_keeps_virtual(
    hass: HomeAssistant,
) -> None:
    """The script's turned_on is the only one sent: occupancy sends none."""
    select = _SlowSelect(hass)
    hass.states.async_set(OCC, "off")
    hass.states.async_set(AMBIENT, "off")
    await setup_entries(hass, _selection_entry(occupancy=OCC, auto_on_brightness=40))
    await _run_script(hass, 200)
    await asyncio.wait_for(select.started.wait(), 2)
    hass.states.async_set(OCC, "on")
    await _drain(hass)

    await _stop_script(hass)
    select.release.set()
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_OCCUPIED, REASON_VIRTUAL)


async def test_script_stopped_during_a_blink_leaves_the_warning_its_reason(
    hass: HomeAssistant, freezer
) -> None:
    select = _SlowSelect(hass)
    select.release.set()
    lamp = FadingLight("ambient", brightness=200)
    await add_real(hass, lamp)
    await setup_entries(
        hass, _selection_entry(timeout=5, effect_duration=8, effect_brightness=0)
    )
    await _call(hass, "turn_on", SELECTION)
    await tick(hass, freezer, 6)
    assert _shown(hass, SELECTION) == ("on", STATE_EFFECT, REASON_VIRTUAL)
    select.release.clear()
    await _run_script(hass, 150)

    await _stop_script(hass)
    select.release.set()
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_EFFECT, REASON_VIRTUAL)


@regular_only
async def test_script_stopped_at_standby_clears_the_reason_of_its_turn_on(
    hass: HomeAssistant,
) -> None:
    """Back at standby, a schedule boundary that leaves the light on shows null."""
    select = _SlowSelect(hass)
    await _selection_porch(hass, select, schedule_end_action=SCHEDULE_END_ACTION_SWITCH)
    await _run_script(hass, 200)
    await asyncio.wait_for(select.started.wait(), 2)

    await _stop_script(hass)
    select.release.set()
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_STANDBY, None)

    await _set(hass, SETTINGS_SCHEDULE, "off")
    assert _shown(hass, SELECTION) == ("on", STATE_ACTIVE, None)


# ---------------------------------------------------------------------------
# An on-period that no turned_on began
# ---------------------------------------------------------------------------


async def test_off_during_the_wait_clears_the_reason_and_the_preset_lights_with_none(
    hass: HomeAssistant,
) -> None:
    """The off sends no turned_off: the light was not on yet. The preset of
    the select call then lights the real light, which no turned_on names."""
    _one_device(hass, THEME, AMBIENT)
    select = _SlowSelect(hass)
    turn_on = await _begin_turn_on(hass, select, "virtual")
    assert _shown(hass, SELECTION)[0::2] == ("on", REASON_VIRTUAL)

    await _call_during_the_wait(hass, "turn_off")
    assert _shown(hass, SELECTION) == ("off", STATE_IDLE, None)
    assert _stored(hass, SELECTION) is None

    hass.states.async_set(AMBIENT, "on", {"brightness": 77})
    await _drain(hass)
    select.release.set()
    await turn_on
    await settle(hass)
    assert _shown(hass, SELECTION) == ("on", STATE_ACTIVE, None)


async def _call_during_the_wait(hass: HomeAssistant, service: str) -> None:
    """Call the light without settle(), which would wait for the select call."""
    await hass.services.async_call(
        "light", service, {"entity_id": SELECTION}, blocking=True
    )


@pytest.mark.allow_warning_log
async def test_real_light_left_on_after_a_failed_turn_off_shows_null(
    hass: HomeAssistant, freezer
) -> None:
    """The on-period ended, and the light reports on again with no turned_on."""
    await _setup(
        hass,
        make_light_entry(occupancy=OCC, auto_on_brightness=40),
        binary_sensor__occ="off",
    )
    _MemberLight(hass, "turn_on", lit=(REAL,))
    await _set(hass, OCC, "on")
    assert _shown(hass) == ("on", STATE_OCCUPIED, REASON_OCCUPANCY)
    await _set(hass, OCC, "off")
    _MemberLight(hass, "turn_off", error=_OFFLINE)

    await tick(hass, freezer, 61)
    assert _shown(hass) == ("on", STATE_ACTIVE, None)


@regular_only
@pytest.mark.allow_warning_log
async def test_real_light_left_on_shows_no_reason_restored_for_another(
    hass: HomeAssistant,
) -> None:
    """A restart cannot read one real light, so the restored reason waits for
    it. The other one then boots into on and rejects its off: the light
    reports on with no turned_on, and not with the reason from before."""
    entry = make_light_entry(
        lights=[REAL, REAL_2], schedule=SCHED, schedule_mode=SCHEDULE_MODE_FOLLOW
    )
    hass.states.async_set(REAL_2, "off")
    await _setup(hass, entry, binary_sensor__sched="off")
    await _set(hass, SCHED, "on", current_window_start=MARKER)
    await _set(hass, REAL, "on", brightness=255)
    await _set(hass, REAL_2, "on", brightness=255)
    assert _shown(hass)[0::2] == ("on", REASON_SCHEDULE_START)
    await _down(hass, entry)
    await _set(hass, SCHED, "off")
    await _set(hass, REAL, "unavailable", restored=True)
    await _set(hass, REAL_2, "off")
    await restart_entries(hass, entry)
    assert _shown(hass) == ("off", STATE_IDLE, None)
    assert _stored(hass) == REASON_SCHEDULE_START

    _MemberLight(hass, "turn_off", error=_OFFLINE)
    await _set(hass, REAL_2, "unavailable")
    await _set(hass, REAL_2, "on", brightness=255)
    assert _shown(hass) == ("on", STATE_ACTIVE, None)


# ---------------------------------------------------------------------------
# Restart and reload
# ---------------------------------------------------------------------------


async def _lit_virtually(hass: HomeAssistant):
    entry = make_light_entry()
    await _setup(hass, entry)
    await _call(hass, "turn_on", VIRTUAL, brightness=200)
    await _set(hass, REAL, "on", brightness=200)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_VIRTUAL)
    return entry


async def _down(hass: HomeAssistant, entry) -> None:
    """Shut the light down, so the real light can change behind its back."""
    assert await hass.config_entries.async_unload(entry.entry_id)
    await settle(hass)


async def test_restart_with_the_light_still_on_keeps_the_reason(
    hass: HomeAssistant,
) -> None:
    entry = await _lit_virtually(hass)
    await restart_entries(hass, entry)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_VIRTUAL)


async def test_reload_with_the_light_on_keeps_the_reason(hass: HomeAssistant) -> None:
    entry = await _lit_virtually(hass)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_VIRTUAL)


async def test_restart_finding_the_light_off_clears_the_restored_reason(
    hass: HomeAssistant,
) -> None:
    """The restored reason shows until the seed, whose turned_off clears it."""
    entry = await _lit_virtually(hass)
    await _down(hass, entry)
    await _set(hass, REAL, "off")

    await restart_entries(hass, entry, started=False)
    assert _shown(hass)[0::2] == ("on", REASON_VIRTUAL)
    await finish_startup(hass)
    assert _shown(hass) == ("off", STATE_IDLE, None)
    assert _stored(hass) is None


async def test_restart_finding_a_light_on_that_was_off_names_startup(
    hass: HomeAssistant,
) -> None:
    entry = make_light_entry()
    await _setup(hass, entry)
    await _down(hass, entry)
    await _set(hass, REAL, "on", brightness=120)

    await restart_entries(hass, entry)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_STARTUP)


@pytest.mark.parametrize("was_on", [True, False])
async def test_real_light_first_seen_on_after_a_restart_keeps_the_reason(
    hass: HomeAssistant, was_on: bool
) -> None:
    """Unreadable at the restart, it reports on later: the on-period that the
    restart interrupted goes on, or one found on names startup."""
    if was_on:
        entry = await _lit_virtually(hass)
    else:
        entry = make_light_entry()
        await _setup(hass, entry)
    await _down(hass, entry)
    await _set(hass, REAL, "unavailable", restored=True)
    await restart_entries(hass, entry)
    assert _shown(hass) == ("off", STATE_IDLE, None)

    await _set(hass, REAL, "on", brightness=200)
    assert _shown(hass) == (
        "on",
        STATE_ACTIVE,
        REASON_VIRTUAL if was_on else REASON_STARTUP,
    )


async def test_light_on_with_no_reason_saved_shows_null_until_the_next_turn_on(
    hass: HomeAssistant,
) -> None:
    """The first restart after the upgrade has nothing to restore."""
    hass.states.async_set(REAL, "on", {"brightness": 200})
    mock_restore_cache(hass, [State(VIRTUAL, "on", {"molight_state": STATE_ACTIVE})])
    await setup_entries(hass, make_light_entry())
    await settle(hass)
    assert _shown(hass) == ("on", STATE_ACTIVE, None)

    await _call(hass, "turn_off", VIRTUAL)
    await _set(hass, REAL, "off")
    await _call(hass, "turn_on", VIRTUAL)
    assert _shown(hass) == ("on", STATE_ACTIVE, REASON_VIRTUAL)
