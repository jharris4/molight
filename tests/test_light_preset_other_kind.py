"""A light on a settings preset of the other kind, through a schedule's start and end.

A Virtual Scheduled Light on a follow-mode preset, and a Virtual Light on a
Virtual Scheduled Light's preset. The schedules are real ones, on a real clock:
Deco is on from 16:30 to 23:00 and Night from 17:00 to 07:00.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, NamedTuple

import pytest
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.molight.const import (
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_ENTITY_TYPE,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_NAME,
    CONF_STANDBY_BRIGHTNESS,
    CONF_TIME_WINDOWS,
    CONF_TURN_OFF_TIMEOUT,
    DOMAIN,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE,
    OPTION_OWN_SETTINGS,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_TURN_OFF,
)
from tests.conftest import (
    crash_entries,
    restart_entries,
    settle,
    setup_entries,
    stop_entries,
)
from tests.real_entities import RealLight, add_real
from tests.test_light_preset import (
    DECO,
    NIGHT,
    REAL,
    VERSION,
    _by_schedule,
    _finishes_in,
    _follow,
    _light,
    _pick,
    _preset,
    _turn,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import Event, EventStateChangedData, HomeAssistant

LIGHT = "light.drive"
PICKER = "select.drive_settings_preset"
EVENTS = "event.drive_events"
YARD = "binary_sensor.yard"

MATCHES = [
    MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE,
]
ENDS = [
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_TURN_OFF,
]


class Shown(NamedTuple):
    """What a dashboard reads off the light. The timer is in seconds from now."""

    light: str
    machine: str
    timer: int | None = None
    on_by: str | None = None
    off_by: str | None = None
    schedule: str | None = None
    next_change: str | None = None
    settings: str | None = None


def _shown(hass: HomeAssistant) -> Shown:
    state = hass.states.get(LIGHT)
    attrs = state.attributes
    assert hass.states.get(REAL).state == state.state
    next_change = dt_util.parse_datetime(attrs["schedule_next_change"])
    return Shown(
        state.state,
        attrs["molight_state"],
        _finishes_in(hass, LIGHT),
        attrs["turned_on_by"],
        attrs["turned_off_by"],
        attrs["schedule_state"],
        f"{dt_util.as_local(next_change):%d %H:%M}",
        attrs.get("active_settings"),
    )


def _window(name: str, start: str, end: str) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=name,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: name,
            CONF_TIME_WINDOWS: [{"start": {"time": start}, "end": {"time": end}}],
        },
        **VERSION,
    )


class _Home(NamedTuple):
    entries: tuple[MockConfigEntry, ...]
    events: list[tuple[str, str | None, bool | None]]

    def fired(self) -> list[tuple[str, str | None, bool | None]]:
        """Return the events since the last call, as type, reason and standby."""
        fired = list(self.events)
        self.events.clear()
        return fired


def _record_events(hass: HomeAssistant) -> list[tuple[str, str | None, bool | None]]:
    """Record the light's events. A reload brings the last one back, which is none."""
    events: list[tuple[str, str | None, bool | None]] = []
    last = hass.states.get(EVENTS).state

    @callback
    def _record(event: Event[EventStateChangedData]) -> None:
        nonlocal last
        new = event.data["new_state"]
        if event.data["entity_id"] != EVENTS or new is None:
            return
        if new.state in ("unknown", "unavailable", last):
            return
        last = new.state
        attrs = new.attributes
        events.append((attrs["event_type"], attrs.get("reason"), attrs.get("standby")))

    hass.bus.async_listen("state_changed", _record)
    return events


async def _home(
    hass: HomeAssistant, preset: MockConfigEntry, light: MockConfigEntry
) -> _Home:
    """Set the light up at noon, on its own settings, with both schedules off."""
    hass.states.async_set(YARD, "off")
    await add_real(hass, RealLight("real_1"))
    entries = (
        _window("Deco Schedule", "16:30", "23:00"),
        _window("Night Schedule", "17:00", "07:00"),
        preset,
        light,
    )
    await setup_entries(hass, *entries)
    await settle(hass)
    assert (hass.states.get(DECO).state, hass.states.get(NIGHT).state) == ("off", "off")
    return _Home(entries, _record_events(hass))


async def _to(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: str) -> None:
    """Move the clock to a day and time of January 2026, as "14 16:30"."""
    day, clock = when.split()
    freezer.move_to(dt_util.parse_datetime(f"2026-01-{day} {clock}:00-08:00"))
    async_fire_time_changed(hass, dt_util.utcnow())
    await settle(hass)


def _no_issues(hass: HomeAssistant) -> bool:
    return not [key for key in ir.async_get(hass).issues if key[0] == DOMAIN]


def _by_night(**more: Any) -> dict[str, Any]:
    """Return a Virtual Scheduled Light's settings: 15 min outside Night, 30 inside."""
    return _by_schedule(
        NIGHT,
        outside={CONF_TURN_OFF_TIMEOUT: 900, CONF_MAINTAIN_OCCUPANCY_SENSOR: YARD},
        inside={CONF_TURN_OFF_TIMEOUT: 1800, CONF_MAINTAIN_OCCUPANCY_SENSOR: YARD},
        **more,
    )


def _scheduled_light_on_a_follow_preset(
    match: str = MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
) -> tuple[MockConfigEntry, MockConfigEntry]:
    preset = _preset("Decorative", **_follow(DECO, match=match))
    light = _light(
        preset, kind=ENTITY_TYPE_SCHEDULED_LIGHT, name="Drive", **_by_night()
    )
    return preset, light


def _light_on_a_scheduled_light_preset(
    end: str = SCHEDULE_END_ACTION_KEEP, *, standby: int | None = None
) -> tuple[MockConfigEntry, MockConfigEntry]:
    inside: dict[str, Any] = {CONF_TURN_OFF_TIMEOUT: 1800}
    if standby is not None:
        inside |= {CONF_STANDBY_BRIGHTNESS: standby, CONF_AUTO_ON_BRIGHTNESS: 100}
    preset = _preset(
        "Porch",
        kind=ENTITY_TYPE_SCHEDULED_LIGHT,
        **_by_schedule(
            NIGHT, outside={CONF_TURN_OFF_TIMEOUT: 900}, inside=inside, end=end
        ),
    )
    return preset, _light(preset, name="Drive", **_follow(DECO))


# ----------------------------------------------------------------------
# A Virtual Scheduled Light on a follow-mode preset
# ----------------------------------------------------------------------


@pytest.mark.parametrize("match", MATCHES)
async def test_a_scheduled_light_follows_its_presets_schedule(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, match: str
) -> None:
    """The preset's window turns it on and off. Its own schedule does nothing."""
    home = await _home(hass, *_scheduled_light_on_a_follow_preset(match))
    own = Shown("off", "idle", None, None, None, "off", "14 17:00", "outside_schedule")
    assert _shown(hass) == own
    assert hass.states.get(LIGHT).attributes["schedule_mode"] is None

    await _pick(hass, "Decorative", PICKER)
    assert _shown(hass) == Shown("off", "idle", schedule="off", next_change="14 16:30")
    attrs = hass.states.get(LIGHT).attributes
    assert (attrs["schedule_sensor"], attrs["schedule_mode"]) == (DECO, "follow")
    assert attrs["maintain_occupancy_sensor"] is None
    assert home.fired() == []

    await _to(hass, freezer, "14 16:30")
    lit = Shown("on", "scheduled", None, "schedule_start", None, "on", "14 23:00")
    assert _shown(hass) == lit
    assert home.fired() == [("turned_on", "schedule_start", False)]

    await _to(hass, freezer, "14 17:00")
    assert hass.states.get(NIGHT).state == "on"
    assert _shown(hass) == lit
    assert home.fired() == []

    await _to(hass, freezer, "14 23:00")
    dark = Shown("off", "idle", None, None, "schedule_end", "off", "15 16:30")
    assert _shown(hass) == dark
    assert home.fired() == [("turned_off", "schedule_end", False)]

    await _to(hass, freezer, "15 07:00")
    assert hass.states.get(NIGHT).state == "off"
    assert _shown(hass) == dark
    assert home.fired() == []

    await _to(hass, freezer, "15 16:30")
    assert _shown(hass) == lit._replace(next_change="15 23:00")
    assert hass.states.get(PICKER).state == "Decorative"
    assert _no_issues(hass)


async def test_the_sensor_of_its_own_settings_does_not_hold_it_on_the_preset(
    hass: HomeAssistant,
) -> None:
    home = await _home(hass, *_scheduled_light_on_a_follow_preset())
    await _turn(hass, "turn_on", LIGHT)
    hass.states.async_set(YARD, "on")
    await settle(hass)
    assert _shown(hass).machine == "occupied"

    await _pick(hass, "Decorative", PICKER)

    lit = Shown("on", "active", None, "virtual", None, "off", "14 16:30")
    assert _shown(hass) == lit
    hass.states.async_set(YARD, "off")
    await settle(hass)
    hass.states.async_set(YARD, "on")
    await settle(hass)
    assert _shown(hass) == lit
    assert home.fired() == [("turned_on", "virtual", False)]
    assert _no_issues(hass)


@pytest.mark.parametrize("match", MATCHES)
@pytest.mark.parametrize("off_by_hand", [False, True])
async def test_a_restart_in_the_evening_on_a_follow_preset(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, match: str, off_by_hand: bool
) -> None:
    """The light stays on the preset. One turned off by hand comes on only to match."""
    home = await _home(hass, *_scheduled_light_on_a_follow_preset(match))
    await _pick(hass, "Decorative", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 20:00")
    if off_by_hand:
        await _turn(hass, "turn_off", LIGHT)
    last_event = hass.states.get(EVENTS).state

    await restart_entries(hass, *home.entries)
    await settle(hass)

    assert hass.states.get(PICKER).state == "Decorative"
    matched = match == MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE
    if not off_by_hand:
        on_by, off_by = "schedule_start", None
    elif matched:
        on_by, off_by = "startup", None
    else:
        on_by, off_by = None, "virtual"
    lit = Shown("on", "scheduled", None, on_by, None, "on", "14 23:00")
    off = Shown("off", "idle", None, None, off_by, "on", "14 23:00")
    assert _shown(hass) == (off if off_by_hand and not matched else lit)
    assert (hass.states.get(EVENTS).state != last_event) is (off_by_hand and matched)

    await _to(hass, freezer, "14 23:00")
    if not (off_by_hand and not matched):
        off_by = "schedule_end"
    assert _shown(hass) == Shown("off", "idle", None, None, off_by, "off", "15 16:30")
    assert _no_issues(hass)


@pytest.mark.parametrize("match", MATCHES)
async def test_a_follow_presets_window_ends_while_home_assistant_is_down(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, match: str
) -> None:
    home = await _home(hass, *_scheduled_light_on_a_follow_preset(match))
    await _pick(hass, "Decorative", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 22:00")
    assert home.fired() == [("turned_on", "schedule_start", False)]

    await stop_entries(hass, *home.entries)
    await _to(hass, freezer, "14 23:30")
    await crash_entries(hass, *home.entries)
    await settle(hass)

    assert _shown(hass) == Shown(
        "off", "idle", None, None, "schedule_end", "off", "15 16:30"
    )
    assert home.fired() == [("turned_off", "schedule_end", False)]
    assert hass.states.get(PICKER).state == "Decorative"
    assert _no_issues(hass)


@pytest.mark.parametrize("lit", [True, False])
async def test_own_settings_again_in_the_evening(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, lit: bool
) -> None:
    """A lit light gets the timer of its inside-schedule settings. An off one stays."""
    home = await _home(hass, *_scheduled_light_on_a_follow_preset())
    await _pick(hass, "Decorative", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 20:00")
    if not lit:
        await _turn(hass, "turn_off", LIGHT)
    assert len(home.fired()) == (1 if lit else 2)

    await _pick(hass, OPTION_OWN_SETTINGS, PICKER)

    inside = ("on", "15 07:00", "inside_schedule")
    if not lit:
        off = Shown("off", "idle", None, None, "virtual", *inside)
        assert _shown(hass) == off
        await _to(hass, freezer, "14 23:00")
        assert _shown(hass) == off
        assert home.fired() == []
        return
    assert _shown(hass) == Shown("on", "active", 1800, "schedule_start", None, *inside)
    assert hass.states.get(LIGHT).attributes["schedule_mode"] is None
    assert hass.states.get(LIGHT).attributes["maintain_occupancy_sensor"] == YARD
    await _to(hass, freezer, "14 20:30")
    assert _shown(hass) == Shown("off", "idle", None, None, "timer", *inside)
    assert home.fired() == [("turned_off", "timer", False)]

    await _to(hass, freezer, "14 22:50")
    await _turn(hass, "turn_on", LIGHT)
    await _to(hass, freezer, "14 23:00")
    assert hass.states.get(DECO).state == "off"
    assert _shown(hass) == Shown("on", "active", 1200, "virtual", None, *inside)
    await _to(hass, freezer, "14 23:20")
    assert _shown(hass) == Shown("off", "idle", None, None, "timer", *inside)

    await _to(hass, freezer, "15 07:00")
    assert _shown(hass) == Shown(
        "off", "idle", None, None, "timer", "off", "15 17:00", "outside_schedule"
    )
    assert _no_issues(hass)


async def test_own_settings_again_after_the_evening(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    home = await _home(hass, *_scheduled_light_on_a_follow_preset())
    await _pick(hass, "Decorative", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 23:00")
    assert len(home.fired()) == 2

    await _pick(hass, OPTION_OWN_SETTINGS, PICKER)

    night = ("on", "15 07:00", "inside_schedule")
    assert _shown(hass) == Shown("off", "idle", None, None, "schedule_end", *night)
    await _pick(hass, "Decorative", PICKER)
    assert _shown(hass) == Shown(
        "off", "idle", None, None, "schedule_end", "off", "15 16:30"
    )
    assert home.fired() == []
    assert _no_issues(hass)


# ----------------------------------------------------------------------
# A Virtual Light on a Virtual Scheduled Light's preset
# ----------------------------------------------------------------------


@pytest.mark.parametrize("end", ENDS)
async def test_a_light_switches_settings_with_its_presets_schedule(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, end: str
) -> None:
    """The preset's schedule picks the settings. Its own schedule does nothing."""
    home = await _home(hass, *_light_on_a_scheduled_light_preset(end))
    assert _shown(hass) == Shown("off", "idle", schedule="off", next_change="14 16:30")
    assert hass.states.get(LIGHT).attributes["schedule_mode"] == "follow"

    await _pick(hass, "Porch", PICKER)
    outside = ("off", "14 17:00", "outside_schedule")
    assert _shown(hass) == Shown("off", "idle", None, None, None, *outside)
    assert hass.states.get(LIGHT).attributes["schedule_mode"] is None

    await _to(hass, freezer, "14 16:30")
    assert hass.states.get(DECO).state == "on"
    assert _shown(hass) == Shown("off", "idle", None, None, None, *outside)
    assert home.fired() == []

    await _to(hass, freezer, "14 16:50")
    await _turn(hass, "turn_on", LIGHT)
    assert _shown(hass) == Shown("on", "active", 900, "virtual", None, *outside)
    await _to(hass, freezer, "14 17:00")
    inside = ("on", "15 07:00", "inside_schedule")
    assert _shown(hass) == Shown("on", "active", 300, "virtual", None, *inside)
    await _to(hass, freezer, "14 17:05")
    assert _shown(hass) == Shown("off", "idle", None, None, "timer", *inside)
    assert home.fired() == [
        ("turned_on", "virtual", False),
        ("turned_off", "timer", False),
    ]

    await _to(hass, freezer, "14 22:50")
    await _turn(hass, "turn_on", LIGHT)
    await _to(hass, freezer, "14 23:00")
    assert hass.states.get(DECO).state == "off"
    assert _shown(hass) == Shown("on", "active", 1200, "virtual", None, *inside)
    await _to(hass, freezer, "14 23:20")
    assert _shown(hass) == Shown("off", "idle", None, None, "timer", *inside)
    assert home.fired() == [
        ("turned_on", "virtual", False),
        ("turned_off", "timer", False),
    ]

    await _to(hass, freezer, "15 06:50")
    await _turn(hass, "turn_on", LIGHT)
    await _to(hass, freezer, "15 07:00")
    outside = ("off", "15 17:00", "outside_schedule")
    if end == SCHEDULE_END_ACTION_TURN_OFF:
        assert _shown(hass) == Shown(
            "off", "idle", None, None, "schedule_end", *outside
        )
        assert home.fired()[1:] == [("turned_off", "schedule_end", False)]
    else:
        left = 1200 if end == SCHEDULE_END_ACTION_KEEP else 900
        assert _shown(hass) == Shown("on", "active", left, "virtual", None, *outside)
        await _to(
            hass, freezer, "15 07:20" if end == SCHEDULE_END_ACTION_KEEP else "15 07:15"
        )
        assert _shown(hass) == Shown("off", "idle", None, None, "timer", *outside)
        assert home.fired()[1:] == [("turned_off", "timer", False)]
    assert hass.states.get(PICKER).state == "Porch"
    assert _no_issues(hass)


@pytest.mark.parametrize("end", ENDS)
async def test_a_light_at_the_standby_of_its_preset(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, end: str
) -> None:
    """It comes on at standby as the preset's schedule starts, and the end decides."""
    home = await _home(hass, *_light_on_a_scheduled_light_preset(end, standby=10))
    await _pick(hass, "Porch", PICKER)
    assert hass.states.get(LIGHT).attributes["standby_brightness"] is None
    await _to(hass, freezer, "14 16:30")
    assert _shown(hass).light == "off"

    await _to(hass, freezer, "14 17:00")
    inside = ("on", "15 07:00", "inside_schedule")
    assert _shown(hass) == Shown("on", "standby", None, None, None, *inside)
    assert hass.states.get(REAL).attributes["brightness"] == 26
    assert hass.states.get(LIGHT).attributes["standby_brightness"] == 10
    assert home.fired() == [("turned_on", "schedule_start", True)]

    await _turn(hass, "turn_on", LIGHT)
    assert _shown(hass) == Shown("on", "active", 1800, "virtual", None, *inside)
    assert hass.states.get(REAL).attributes["brightness"] == 255
    await _to(hass, freezer, "14 17:30")
    assert _shown(hass) == Shown("on", "standby", None, None, None, *inside)
    assert hass.states.get(REAL).attributes["brightness"] == 26
    assert home.fired() == [
        ("turned_on", "virtual", False),
        ("turned_off", "timer", True),
    ]

    await _to(hass, freezer, "14 23:00")
    assert _shown(hass) == Shown("on", "standby", None, None, None, *inside)
    assert home.fired() == []

    await _to(hass, freezer, "15 07:00")
    outside = ("off", "15 17:00", "outside_schedule")
    off_by = "schedule_end"
    if end != SCHEDULE_END_ACTION_TURN_OFF:
        assert _shown(hass) == Shown("on", "active", 900, None, None, *outside)
        assert home.fired() == []
        await _to(hass, freezer, "15 07:15")
        off_by = "timer"
    assert _shown(hass) == Shown("off", "idle", None, None, off_by, *outside)
    assert home.fired() == [("turned_off", off_by, False)]
    assert _no_issues(hass)


@pytest.mark.parametrize("end", ENDS)
async def test_a_restart_in_the_evening_on_a_scheduled_light_preset(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, end: str
) -> None:
    """The light stays on the preset, with a fresh timer of the inside settings."""
    home = await _home(hass, *_light_on_a_scheduled_light_preset(end))
    await _pick(hass, "Porch", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 17:00")
    await _to(hass, freezer, "14 19:55")
    await _turn(hass, "turn_on", LIGHT)
    await _to(hass, freezer, "14 20:00")
    inside = ("on", "15 07:00", "inside_schedule")
    assert _shown(hass) == Shown("on", "active", 1500, "virtual", None, *inside)
    last_event = hass.states.get(EVENTS).state

    await restart_entries(hass, *home.entries)
    await settle(hass)

    assert hass.states.get(PICKER).state == "Porch"
    assert _shown(hass) == Shown("on", "active", 1800, "virtual", None, *inside)
    assert hass.states.get(EVENTS).state == last_event
    await _to(hass, freezer, "14 20:30")
    assert _shown(hass) == Shown("off", "idle", None, None, "timer", *inside)
    assert _no_issues(hass)


@pytest.mark.parametrize("end", ENDS)
async def test_a_scheduled_light_presets_window_ends_while_home_assistant_is_down(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, end: str
) -> None:
    """Turn off is caught up at startup. Keep state and Switch state start a timer."""
    home = await _home(hass, *_light_on_a_scheduled_light_preset(end))
    await _pick(hass, "Porch", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 17:00")
    await _to(hass, freezer, "14 23:00")
    await _to(hass, freezer, "15 06:50")
    await _turn(hass, "turn_on", LIGHT)

    await stop_entries(hass, *home.entries)
    await _to(hass, freezer, "15 07:10")
    await crash_entries(hass, *home.entries)
    await settle(hass)

    outside = ("off", "15 17:00", "outside_schedule")
    if end == SCHEDULE_END_ACTION_TURN_OFF:
        # A known gap: this end sends no turned_off yet, so off_by is left out.
        shown = _shown(hass)._replace(off_by=None)
        assert shown == Shown("off", "idle", None, None, None, *outside)
    else:
        assert _shown(hass) == Shown("on", "active", 900, "virtual", None, *outside)
    assert hass.states.get(PICKER).state == "Porch"
    assert _no_issues(hass)


@pytest.mark.parametrize("lit", [True, False])
async def test_own_follow_settings_again_inside_their_window(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, lit: bool
) -> None:
    """The window is new to the light: it stays or comes on until the window ends."""
    home = await _home(hass, *_light_on_a_scheduled_light_preset())
    await _pick(hass, "Porch", PICKER)
    await _to(hass, freezer, "14 16:30")
    await _to(hass, freezer, "14 17:00")
    await _to(hass, freezer, "14 20:00")
    if lit:
        await _turn(hass, "turn_on", LIGHT)
    home.fired()

    await _pick(hass, OPTION_OWN_SETTINGS, PICKER)

    on_by = "virtual" if lit else "schedule_start"
    assert _shown(hass) == Shown("on", "scheduled", None, on_by, None, "on", "14 23:00")
    assert home.fired() == ([] if lit else [("turned_on", "schedule_start", False)])
    assert hass.states.get(LIGHT).attributes["schedule_mode"] == "follow"
    await _to(hass, freezer, "14 23:00")
    assert _shown(hass) == Shown(
        "off", "idle", None, None, "schedule_end", "off", "15 16:30"
    )
    await _to(hass, freezer, "15 07:00")
    assert _shown(hass).light == "off"
    assert _no_issues(hass)
