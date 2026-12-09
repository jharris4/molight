"""Shared pytest fixtures for MoLight tests."""

from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from freezegun import freeze_time
from homeassistant.const import EVENT_CALL_SERVICE, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, callback
from homeassistant.helpers import issue_registry as ir, restore_state
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_load_restore_state_from_storage,
)

from custom_components.molight.const import (
    CONF_AUTO_OFF_TRANSITION,
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_AUTO_ON_COLOR_TEMP,
    CONF_AUTO_ON_RGB_COLOR,
    CONF_AUTO_ON_TRANSITION,
    CONF_DOOR_MODE,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_BRIGHTNESS,
    CONF_EFFECT_COLOR_TEMP,
    CONF_EFFECT_DURATION,
    CONF_EFFECT_RGB_COLOR,
    CONF_EFFECT_TRANSITION,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_FALSE_OFF_DELAY,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_MATCH_SCHEDULE_AFTER_RESTART,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OCCUPANCY_TURN_ON,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_SCHEDULE_END_ACTION,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_SENSOR,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_OFF_TRIGGERS,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    CONF_TURN_ON_TRIGGERS,
    CONF_WARN_BRIGHTNESS,
    CONF_WARN_COLOR_TEMP,
    CONF_WARN_DURATION,
    CONF_WARN_RGB_COLOR,
    CONF_WARN_TRANSITION,
    DATA_AUTO_OFF_KEPT,
    DATA_SCHEDULE_WATCH,
    DOMAIN,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    RELOAD_GRACE,
)

if TYPE_CHECKING:
    from datetime import tzinfo

    from homeassistant.core import Event, HomeAssistant


_VIRTUAL_LIGHT_BEHAVIOR_VARIANT: ContextVar[str] = ContextVar(
    "virtual_light_behavior_variant", default="regular"
)
_BEHAVIOR_SCHEDULE = "binary_sensor.virtual_light_behavior_schedule"


def virtual_light_behavior_entry(entry: MockConfigEntry) -> MockConfigEntry:
    """Adapt a regular Virtual Light entry for the shared behavior suite."""
    variant = _VIRTUAL_LIGHT_BEHAVIOR_VARIANT.get()
    if variant == "regular" or entry.data.get(CONF_ENTITY_TYPE) != ENTITY_TYPE_LIGHT:
        return entry
    marker_error = (
        "Tests for a regular Virtual Light schedule mode must use the "
        "regular_virtual_light_only marker"
    )
    assert CONF_SCHEDULE_SENSOR not in entry.data, marker_error
    assert CONF_SCHEDULE_MODE not in entry.data, marker_error

    settings = {
        key: value
        for key, value in entry.data.items()
        if key not in (CONF_ENTITY_TYPE, CONF_NAME, CONF_LIGHTS)
    }
    # Deliberately make the inactive settings set unlike the active one. This ensures
    # the shared behavior tests fail if a Virtual Scheduled Light loads the wrong
    # settings set.
    inactive_settings = {CONF_TURN_OFF_TIMEOUT: 9999}
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: entry.data[CONF_NAME],
            CONF_LIGHTS: entry.data[CONF_LIGHTS],
            CONF_SCHEDULE_SENSOR: _BEHAVIOR_SCHEDULE,
            CONF_OUTSIDE_SCHEDULE_SETTINGS: (
                settings if variant == "scheduled_outside" else inactive_settings
            ),
            CONF_INSIDE_SCHEDULE_SETTINGS: (
                settings if variant == "scheduled_inside" else inactive_settings
            ),
        },
    )


async def settle(hass: HomeAssistant) -> None:
    """Flush chained state-change dispatches.

    async_track_state_change_event defers each dispatch by one event-loop
    iteration (loop.call_soon), so a motion → virtual occupancy → virtual
    light chain needs several iterations before downstream entities react.
    """
    for _ in range(4):
        await asyncio.sleep(0)
        await hass.async_block_till_done()


async def remove_unregistered(hass: HomeAssistant, entity_id: str) -> None:
    """Remove an entity with no registry entry, past its grace to come back."""
    hass.states.async_remove(entity_id)
    await settle(hass)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=RELOAD_GRACE))
    await settle(hass)


def make_light_entry(
    *,
    name: str = "Matrix Light",
    lights: list[str] | None = None,
    timeout: int | None = 60,
    false_off_delay: int | None = None,
    occupancy: str | None = None,
    occupancy_turn_on: str | None = None,
    maintain: str | None = None,
    illuminance: str | None = None,
    illuminance_mode: str | None = None,
    schedule: str | None = None,
    schedule_mode: str | None = None,
    match_schedule_after_restart: str | None = None,
    door: str | None = None,
    door_mode: str | None = None,
    keep_on_entities: list[str] | None = None,
    turn_on_triggers: list[dict] | None = None,
    turn_off_triggers: list[dict] | None = None,
    auto_on_brightness: int | None = None,
    auto_on_color_temp: int | None = None,
    auto_on_rgb_color: list[int] | None = None,
    effect_duration: int | None = None,
    effect_brightness: int | None = None,
    effect_color_temp: int | None = None,
    effect_rgb_color: list[int] | None = None,
    warn_duration: int | None = None,
    warn_brightness: int | None = None,
    warn_color_temp: int | None = None,
    warn_rgb_color: list[int] | None = None,
    auto_on_transition: float | None = None,
    auto_off_transition: float | None = None,
    effect_transition: float | None = None,
    warn_transition: float | None = None,
    turn_on_selection_entities: list[str] | None = None,
    turn_on_selection_option: str | None = None,
    turn_on_selection_source_entity: str | None = None,
) -> MockConfigEntry:
    """Build a virtual-light entry referencing arbitrary entity IDs.

    The light only reads states/attributes of the entities it watches, so
    tests can drive it with plain states set via hass.states.async_set
    instead of full virtual-sensor entries.
    """
    data = {
        CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
        CONF_NAME: name,
        CONF_LIGHTS: lights if lights is not None else ["light.real_1"],
        CONF_TURN_OFF_TIMEOUT: timeout,
    }
    if false_off_delay is not None:
        data[CONF_FALSE_OFF_DELAY] = false_off_delay
    if occupancy:
        data[CONF_OCCUPANCY_SENSOR] = occupancy
    if occupancy_turn_on:
        data[CONF_OCCUPANCY_TURN_ON] = occupancy_turn_on
    if maintain:
        data[CONF_MAINTAIN_OCCUPANCY_SENSOR] = maintain
    if illuminance:
        data[CONF_ILLUMINANCE_SENSOR] = illuminance
    if illuminance_mode:
        data[CONF_ILLUMINANCE_MODE] = illuminance_mode
    if schedule:
        data[CONF_SCHEDULE_SENSOR] = schedule
    if schedule_mode:
        data[CONF_SCHEDULE_MODE] = schedule_mode
    if match_schedule_after_restart:
        data[CONF_MATCH_SCHEDULE_AFTER_RESTART] = match_schedule_after_restart
    if door:
        data[CONF_DOOR_SENSOR] = door
    if door_mode:
        data[CONF_DOOR_MODE] = door_mode
    if keep_on_entities:
        data[CONF_KEEP_ON_ENTITIES] = keep_on_entities
    if turn_on_triggers:
        data[CONF_TURN_ON_TRIGGERS] = turn_on_triggers
    if turn_off_triggers:
        data[CONF_TURN_OFF_TRIGGERS] = turn_off_triggers
    if auto_on_brightness is not None:
        data[CONF_AUTO_ON_BRIGHTNESS] = auto_on_brightness
    if auto_on_color_temp is not None:
        data[CONF_AUTO_ON_COLOR_TEMP] = auto_on_color_temp
    if auto_on_rgb_color is not None:
        data[CONF_AUTO_ON_RGB_COLOR] = auto_on_rgb_color
    if effect_duration is not None:
        data[CONF_EFFECT_DURATION] = effect_duration
    if effect_brightness is not None:
        data[CONF_EFFECT_BRIGHTNESS] = effect_brightness
    if effect_color_temp is not None:
        data[CONF_EFFECT_COLOR_TEMP] = effect_color_temp
    if effect_rgb_color is not None:
        data[CONF_EFFECT_RGB_COLOR] = effect_rgb_color
    if warn_duration is not None:
        data[CONF_WARN_DURATION] = warn_duration
    if warn_brightness is not None:
        data[CONF_WARN_BRIGHTNESS] = warn_brightness
    if warn_color_temp is not None:
        data[CONF_WARN_COLOR_TEMP] = warn_color_temp
    if warn_rgb_color is not None:
        data[CONF_WARN_RGB_COLOR] = warn_rgb_color
    if auto_on_transition is not None:
        data[CONF_AUTO_ON_TRANSITION] = auto_on_transition
    if auto_off_transition is not None:
        data[CONF_AUTO_OFF_TRANSITION] = auto_off_transition
    if effect_transition is not None:
        data[CONF_EFFECT_TRANSITION] = effect_transition
    if warn_transition is not None:
        data[CONF_WARN_TRANSITION] = warn_transition
    if turn_on_selection_entities is not None:
        data[CONF_TURN_ON_SELECTION_ENTITIES] = turn_on_selection_entities
    if turn_on_selection_option is not None:
        data[CONF_TURN_ON_SELECTION_OPTION] = turn_on_selection_option
    if turn_on_selection_source_entity is not None:
        data[CONF_TURN_ON_SELECTION_SOURCE_ENTITY] = turn_on_selection_source_entity
    return virtual_light_behavior_entry(MockConfigEntry(domain=DOMAIN, data=data))


def make_scheduled_light_entry(
    *,
    name: str = "Scheduled Light",
    lights: list[str] | None = None,
    schedule: str = "binary_sensor.settings_schedule",
    schedule_end_action: str | None = None,
    outside: dict | None = None,
    inside: dict | None = None,
) -> MockConfigEntry:
    """Build a Virtual Scheduled Light entry with two flat settings sets."""
    default_settings = {CONF_TURN_OFF_TIMEOUT: 60}
    data = {
        CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
        CONF_NAME: name,
        CONF_LIGHTS: lights if lights is not None else ["light.real_1"],
        CONF_SCHEDULE_SENSOR: schedule,
        CONF_OUTSIDE_SCHEDULE_SETTINGS: outside or default_settings,
        CONF_INSIDE_SCHEDULE_SETTINGS: inside or default_settings,
    }
    if schedule_end_action is not None:
        data[CONF_SCHEDULE_END_ACTION] = schedule_end_action
    return MockConfigEntry(
        domain=DOMAIN,
        data=data,
    )


def record_service_calls(hass: HomeAssistant) -> list[dict]:
    """Record the event data of every service call from now on."""
    calls: list[dict] = []

    @callback
    def _record(event: Event) -> None:
        calls.append(event.data)

    hass.bus.async_listen(EVENT_CALL_SERVICE, _record)
    return calls


def light_targets(calls: list[dict], service: str) -> list[list[str]]:
    """The targets of each recorded light.<service> call, in order."""
    return [
        call["service_data"]["entity_id"]
        for call in calls
        if call["domain"] == "light" and call["service"] == service
    ]


# Homes for sun-edge tests: time zone, latitude, longitude.
TORONTO = ("America/Toronto", 43.65, -79.38)
LONDON = ("Europe/London", 51.5, -0.12)
ANCHORAGE = ("America/Anchorage", 61.22, -149.9)
TROMSO = ("Europe/Oslo", 69.65, 18.96)
# Zones a day ahead of their longitude: solar noon in UTC is the day before.
APIA = ("Pacific/Apia", -13.83, -171.76)
KIRITIMATI = ("Pacific/Kiritimati", 1.87, -157.4)
TONGATAPU = ("Pacific/Tongatapu", -21.13, -175.2)
CHATHAM = ("Pacific/Chatham", -43.95, -176.55)
AUCKLAND = ("Pacific/Auckland", -36.85, 174.76)
HONOLULU = ("Pacific/Honolulu", 21.3, -157.85)
TOKYO = ("Asia/Tokyo", 35.68, 139.69)


async def set_home(
    hass: HomeAssistant, time_zone: str, latitude: float, longitude: float
) -> tzinfo:
    """Put the home somewhere real, so sun events match its clock."""
    await hass.config.async_set_time_zone(time_zone)
    hass.config.latitude = latitude
    hass.config.longitude = longitude
    return dt_util.get_time_zone(time_zone)


def molight_issues(hass: HomeAssistant, entry_id: str) -> dict[str, dict[str, str]]:
    """Return the Repairs issues that an entry raised, by ID without the entry
    prefix."""
    prefix = f"{entry_id}_"
    return {
        issue_id[len(prefix) :]: dict(issue.translation_placeholders or {})
        for (domain, issue_id), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN and issue_id.startswith(prefix)
    }


async def setup_entries(hass: HomeAssistant, *entries: MockConfigEntry) -> None:
    for entry in entries:
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def restart_entries(
    hass: HomeAssistant, *entries: MockConfigEntry, started: bool = True
) -> None:
    """Restart Home Assistant around the entries, from what it saves at shutdown.

    The entries are set up while Home Assistant is starting, so they take
    their startup paths and not a reload's. With started=False the test
    finishes startup itself, with finish_startup.
    """
    await restore_state.async_get(hass).async_dump_states()
    await _start_entries(hass, *entries, started=started)


async def crash_entries(
    hass: HomeAssistant, *entries: MockConfigEntry, started: bool = True
) -> None:
    """Restart from what was last saved to disk, with no save at shutdown."""
    await _start_entries(hass, *entries, started=started)


async def stop_entries(hass: HomeAssistant, *entries: MockConfigEntry) -> None:
    """Shut Home Assistant down around the entries, which stay unloaded.

    Setting one up afterwards, with Home Assistant running, is an entry that
    was disabled at startup being enabled.
    """
    await restore_state.async_get(hass).async_dump_states()
    await _stop_entries(hass, *entries)


async def _stop_entries(hass: HomeAssistant, *entries: MockConfigEntry) -> None:
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)
    # Unloading keeps each entity's live state for a reload; a restart only
    # has what was saved.
    await async_mock_load_restore_state_from_storage(hass)
    hass.data.pop(DATA_AUTO_OFF_KEPT, None)
    # Nor what a schedule learned from its source while unloaded.
    for watch in hass.data.pop(DATA_SCHEDULE_WATCH, {}).values():
        watch.unsub()


async def _start_entries(
    hass: HomeAssistant, *entries: MockConfigEntry, started: bool
) -> None:
    await _stop_entries(hass, *entries)
    hass.set_state(CoreState.starting)
    for entry in entries:
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # Home Assistant saves every entity's state as it fires START.
    await restore_state.async_get(hass).async_dump_states()
    if started:
        await finish_startup(hass)


async def finish_startup(hass: HomeAssistant) -> None:
    """Report Home Assistant as started, which is when the lights seed."""
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()


class _ErrorRecords(logging.Handler):
    """Collect every record at ERROR or above, and MoLight's warnings."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.errors: list[logging.LogRecord] = []
        self.warnings: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.ERROR:
            self.errors.append(record)
        elif record.name.startswith("custom_components.molight"):
            self.warnings.append(record)


@pytest.fixture(autouse=True)
def fail_on_error_log(request: pytest.FixtureRequest):
    """Fail a test that logged an error, since HA only logs listener crashes,
    or that logged a MoLight warning it did not expect, as the e2e log gate would."""
    handler = _ErrorRecords()
    root = logging.getLogger()
    root.addHandler(handler)
    yield
    root.removeHandler(handler)
    for records, marker, what in (
        (handler.errors, "allow_error_log", "errors"),
        (handler.warnings, "allow_warning_log", "MoLight warnings"),
    ):
        if records and not request.node.get_closest_marker(marker):
            pytest.fail(
                f"logged {what}:\n" + "\n".join(handler.format(r) for r in records)
            )


# A Wednesday noon in US/Pacific (the test timezone), away from every schedule
# boundary and clock change that the tests use.
TEST_NOW = "2026-01-14 12:00:00-08:00"


@pytest.fixture(autouse=True)
def pinned_clock(request: pytest.FixtureRequest):
    """Start every test at the same instant, whatever the wall clock says.

    A schedule's windows are resolved against the current time, so a test
    reading the real clock takes a different path by day and by night. A test
    that asks for the freezer fixture moves the frozen clock on from here;
    any other test gets a clock that keeps running from here.
    """
    if request.node.get_closest_marker("real_clock"):
        yield
    elif "freezer" in request.fixturenames:
        request.getfixturevalue("freezer").move_to(TEST_NOW)
        yield
    else:
        with freeze_time(TEST_NOW, tick=True):
            yield


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(fail_on_error_log, enable_custom_integrations):
    """Enable loading of custom integrations in tests."""
    # Requesting the guard first puts hass's shutdown inside it.
    return


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Collect only behavior variants that apply to each shared light test."""
    fixture = "virtual_light_behavior_variant"
    if fixture not in metafunc.fixturenames:
        return
    if metafunc.definition.get_closest_marker("regular_virtual_light_only"):
        variants = [pytest.param("regular", id="regular")]
    else:
        variants = [
            pytest.param("regular", id="regular"),
            pytest.param("scheduled_outside", id="scheduled-outside"),
            pytest.param("scheduled_inside", id="scheduled-inside"),
        ]
    metafunc.parametrize(fixture, variants, indirect=True)


@pytest.fixture
def virtual_light_behavior_variant(request, hass: HomeAssistant):
    """Run common virtual light behavior against all applicable entity types."""
    variant = request.param
    token = _VIRTUAL_LIGHT_BEHAVIOR_VARIANT.set(variant)
    if variant != "regular":
        hass.states.async_set(
            _BEHAVIOR_SCHEDULE,
            "on" if variant == "scheduled_inside" else "off",
        )
    yield variant
    _VIRTUAL_LIGHT_BEHAVIOR_VARIANT.reset(token)
    if variant != "regular":
        regular = [
            entry.title
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.data.get(CONF_ENTITY_TYPE) == ENTITY_TYPE_LIGHT
        ]
        assert not regular, (
            f"a {variant} test set up a regular Virtual Light {regular}; "
            "build its entry through virtual_light_behavior_entry"
        )


@pytest.fixture
def occupancy_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
            CONF_NAME: "Test Occupancy",
            CONF_OCCUPANCY_SOURCE: "binary_sensor.motion_1",
            CONF_OCCUPANCY_TIMEOUT: 30,
            # Classification off, like the runtime fallback that the
            # fixture's missing key used to hit; tests exercising false detections set
            # their own grace explicitly.
            CONF_FALSE_DETECTION_GRACE: 0,
        },
    )


@pytest.fixture
def illuminance_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
            CONF_NAME: "Test Illuminance",
            CONF_ILLUMINANCE_SOURCE: "sensor.lux_1",
            CONF_ILLUMINANCE_THRESHOLD: 10.0,
        },
    )


@pytest.fixture
def schedule_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Test Schedule",
            "time_windows": [{"start": {"time": "07:00"}, "end": {"time": "22:00"}}],
        },
    )


@pytest.fixture
def light_entry() -> MockConfigEntry:
    return virtual_light_behavior_entry(
        MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
                CONF_NAME: "Test Light",
                CONF_LIGHTS: ["light.living_room"],
                CONF_TURN_OFF_TIMEOUT: 60,
            },
        )
    )
