"""A Virtual Schedule Sensor that mirrors Home Assistant's Schedule helper.

The helper is set up through its own integration, so its next_event moves as
it would in a home. Its blocks cannot cross midnight, so an overnight schedule
is two blocks that meet there; next_change skips such a boundary.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import datetime
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.core import ServiceRegistry
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.molight.const import (
    CONF_ENTITY_TYPE,
    CONF_NAME,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INVERT,
    CONF_SCHEDULE_SOURCE,
    DOMAIN,
    ENTITY_TYPE_SCHEDULE,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_MODE_GATE_TURN_OFF,
)
from custom_components.molight.helpers import entry_settings
from tests.conftest import make_light_entry, restart_entries, settle, setup_entries
from tests.real_entities import RealLight, add_real
from tests.test_config_flow import SECTION_ADVANCED, _selector_config, _start_create

if TYPE_CHECKING:
    from collections.abc import Iterator

    from homeassistant.core import HomeAssistant

pytestmark = [pytest.mark.usefixtures("freezer"), pytest.mark.asyncio]

HELPER = "schedule.night"
MIRROR = "binary_sensor.night_mirror"
LIGHT = "light.matrix_light"

# The pinned clock starts on Wednesday 2026-01-14 at 12:00 in US/Pacific.
OVERNIGHT = {
    "name": "Night",
    "wednesday": [{"from": "22:00:00", "to": "24:00:00"}],
    "thursday": [{"from": "00:00:00", "to": "06:00:00"}],
}
# The same, starting two hours earlier on Wednesday.
EARLIER = {**OVERNIGHT, "wednesday": [{"from": "20:00:00", "to": "24:00:00"}]}
WED_2000 = "2026-01-14T20:00:00-08:00"
WED_2200 = "2026-01-14T22:00:00-08:00"
WED_2230 = "2026-01-14T22:30:00-08:00"
THU_0000 = "2026-01-15T00:00:01-08:00"
THU_0600 = "2026-01-15T06:00:00-08:00"
NEXT_WED_2200 = "2026-01-21T22:00:00-08:00"


async def _helper(hass: HomeAssistant, config: dict[str, Any] | None) -> None:
    """Set up the Schedule helper, or reload it with new blocks.

    None reloads without it, which removes it as deleting it would.
    """
    if "schedule" not in hass.config.components:
        assert await async_setup_component(hass, "schedule", _yaml(config))
    else:
        await _reload_helper(hass, config)
    await settle(hass)


async def _reload_helper(hass: HomeAssistant, config: dict[str, Any] | None) -> None:
    """Reload the helper without waiting for what its new state starts."""
    with patch(
        "homeassistant.config.load_yaml_config_file",
        autospec=True,
        return_value=_yaml(config),
    ):
        await hass.services.async_call("schedule", "reload", blocking=True)
    await _turns(3)


def _yaml(config: dict[str, Any] | None) -> dict[str, Any]:
    return {"schedule": {"night": config} if config else {}}


async def _turns(count: int) -> None:
    for _ in range(count):
        await asyncio.sleep(0)


@pytest.fixture(autouse=True)
async def _remove_helper(hass: HomeAssistant):
    """Remove the helper after each test, which cancels its timer."""
    yield
    if "schedule" in hass.config.components:
        await _helper(hass, None)


def _mirror(source: str = HELPER, *, invert: bool = False) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Night Mirror",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: source,
            CONF_SCHEDULE_INVERT: invert,
        },
    )


async def _move_to(hass: HomeAssistant, freezer, when: str) -> None:
    instant = datetime.fromisoformat(when)
    freezer.move_to(instant)
    async_fire_time_changed(hass, instant)
    await settle(hass)


def _next_change(hass: HomeAssistant, entity_id: str = MIRROR) -> datetime | None:
    attributes = hass.states.get(entity_id).attributes
    key = "schedule_next_change" if entity_id == LIGHT else "next_change"
    text = attributes[key]
    return None if text is None else dt_util.parse_datetime(text)


def _at(when: str) -> datetime:
    return datetime.fromisoformat(when)


async def test_add_form_offers_and_saves_a_schedule_helper(
    hass: HomeAssistant,
) -> None:
    await _helper(hass, OVERNIGHT)
    result = await _start_create(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    assert _selector_config(result, CONF_SCHEDULE_SOURCE)["domain"] == [
        "binary_sensor",
        "schedule",
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night Mirror",
            CONF_SCHEDULE_SOURCE: HELPER,
            CONF_SCHEDULE_INVERT: False,
            SECTION_ADVANCED: {},
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
        CONF_NAME: "Night Mirror",
        CONF_SCHEDULE_SOURCE: HELPER,
        CONF_SCHEDULE_INVERT: False,
    }


async def test_edit_form_offers_and_saves_a_schedule_helper(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("binary_sensor.house_mode", "off")
    await _helper(hass, OVERNIGHT)
    entry = _mirror("binary_sensor.house_mode")
    await setup_entries(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR},
    )
    assert _selector_config(result, CONF_SCHEDULE_SOURCE)["domain"] == [
        "binary_sensor",
        "schedule",
    ]

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Night Mirror",
            CONF_SCHEDULE_SOURCE: HELPER,
            CONF_SCHEDULE_INVERT: False,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry_settings(entry)[CONF_SCHEDULE_SOURCE] == HELPER
    await settle(hass)
    assert _next_change(hass) == _at(WED_2200)


@pytest.mark.parametrize("invert", [False, True], ids=["plain", "inverted"])
async def test_next_change_through_an_overnight_schedule(
    hass: HomeAssistant, freezer, invert: bool
) -> None:
    """Midnight is a boundary of the helper's blocks, not a change of its state."""
    on, off = ("off", "on") if invert else ("on", "off")
    await _helper(hass, OVERNIGHT)
    await setup_entries(hass, _mirror(invert=invert))
    assert hass.states.get(MIRROR).state == off
    assert _next_change(hass) == _at(WED_2200)

    await _move_to(hass, freezer, WED_2230)
    assert hass.states.get(HELPER).attributes["next_event"] == _at(
        "2026-01-15T00:00:00-08:00"
    )
    state = hass.states.get(MIRROR)
    assert state.state == on
    marker = state.attributes["current_window_start"]
    assert _next_change(hass) == _at(THU_0600)

    await _move_to(hass, freezer, THU_0000)
    assert hass.states.get(HELPER).attributes["next_event"] == _at(THU_0600)
    state = hass.states.get(MIRROR)
    assert state.state == on
    assert state.attributes["current_window_start"] == marker
    assert _next_change(hass) == _at(THU_0600)

    await _move_to(hass, freezer, "2026-01-15T06:30:00-08:00")
    assert hass.states.get(MIRROR).state == off
    assert _next_change(hass) == _at(NEXT_WED_2200)


async def test_blocks_that_meet_inside_a_day_count_as_one(
    hass: HomeAssistant,
) -> None:
    await _helper(
        hass,
        {
            "name": "Night",
            "wednesday": [
                {"from": "08:00:00", "to": "14:00:00"},
                {"from": "14:00:00", "to": "18:00:00"},
            ],
        },
    )
    await setup_entries(hass, _mirror())
    assert hass.states.get(MIRROR).state == "on"
    assert _next_change(hass) == _at("2026-01-14T18:00:00-08:00")


async def test_a_helper_on_all_week_has_no_next_change(hass: HomeAssistant) -> None:
    always = [{"from": "00:00:00", "to": "24:00:00"}]
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday")
    await _helper(hass, {"name": "Night", **dict.fromkeys((*days, "sunday"), always)})
    await setup_entries(hass, _mirror())
    assert hass.states.get(MIRROR).state == "on"
    assert hass.states.get(HELPER).attributes["next_event"] is not None
    assert _next_change(hass) is None


async def test_a_helper_with_no_blocks(hass: HomeAssistant) -> None:
    await _helper(hass, {"name": "Night"})
    await setup_entries(hass, _mirror())
    state = hass.states.get(MIRROR)
    assert state.state == "off"
    assert state.attributes["next_change"] is None


async def test_editing_the_blocks_moves_next_change(hass: HomeAssistant) -> None:
    """The helper stays off; only its next_event changes."""
    await _helper(hass, OVERNIGHT)
    await setup_entries(hass, _mirror())
    assert _next_change(hass) == _at(WED_2200)

    await _helper(hass, EARLIER)
    assert hass.states.get(HELPER).state == "off"
    assert hass.states.get(MIRROR).state == "off"
    assert _next_change(hass) == _at(WED_2000)


async def test_helper_gone_and_back(hass: HomeAssistant, freezer) -> None:
    """The marker is kept through the outage, as with any source."""
    await _helper(hass, OVERNIGHT)
    await setup_entries(hass, _mirror())
    await _move_to(hass, freezer, WED_2230)
    marker = hass.states.get(MIRROR).attributes["current_window_start"]

    await _helper(hass, None)
    assert hass.states.get(HELPER) is None
    assert hass.states.get(MIRROR).state == "unavailable"

    await _helper(hass, OVERNIGHT)
    state = hass.states.get(MIRROR)
    assert state.state == "on"
    assert state.attributes["current_window_start"] == marker
    assert _next_change(hass) == _at(THU_0600)


async def test_restart_while_the_helper_is_on(hass: HomeAssistant, freezer) -> None:
    await _helper(hass, OVERNIGHT)
    entry = _mirror()
    await setup_entries(hass, entry)
    await _move_to(hass, freezer, WED_2230)
    marker = hass.states.get(MIRROR).attributes["current_window_start"]

    await restart_entries(hass, entry)
    state = hass.states.get(MIRROR)
    assert state.state == "on"
    assert state.attributes["current_window_start"] == marker
    assert _next_change(hass) == _at(THU_0600)


async def test_the_light_shows_the_helper_next_change(
    hass: HomeAssistant, freezer
) -> None:
    await add_real(hass, RealLight("real_1"))
    await _helper(hass, OVERNIGHT)
    await setup_entries(
        hass,
        _mirror(),
        make_light_entry(
            timeout=600, schedule=MIRROR, schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF
        ),
    )
    assert _next_change(hass, LIGHT) == _at(WED_2200)

    await _move_to(hass, freezer, WED_2230)
    assert _next_change(hass, LIGHT) == _at(THU_0600)


async def test_a_binary_sensor_source_has_no_next_change(
    hass: HomeAssistant,
) -> None:
    """Only a Schedule helper gives one, whatever a binary sensor's attributes say."""
    hass.states.async_set("binary_sensor.house_mode", "on", {"next_event": WED_2200})
    await setup_entries(hass, _mirror("binary_sensor.house_mode"))
    state = hass.states.get(MIRROR)
    assert state.state == "on"
    assert state.attributes["next_change"] is None


@contextmanager
def _held_reads() -> Iterator[list[asyncio.Event]]:
    """Hold each read of the helper's blocks, once made, until its event is set."""
    gates: list[asyncio.Event] = []
    real = ServiceRegistry.async_call

    async def held(self: ServiceRegistry, *args: Any, **kwargs: Any) -> Any:
        response = await real(self, *args, **kwargs)
        if args[1] == "get_schedule":
            gates.append(gate := asyncio.Event())
            await gate.wait()
        return response

    with patch.object(ServiceRegistry, "async_call", held):
        yield gates


async def _report_again(hass: HomeAssistant) -> None:
    """Write the helper's state again, so the mirror reads its blocks again."""
    state = hass.states.get(HELPER)
    hass.states.async_set(HELPER, state.state, {**state.attributes, "note": 1})
    await _turns(3)


async def test_an_older_read_finishing_last_changes_nothing(
    hass: HomeAssistant,
) -> None:
    await _helper(hass, OVERNIGHT)
    await setup_entries(hass, _mirror())
    with _held_reads() as gates:
        await _report_again(hass)
        await _reload_helper(hass, EARLIER)
        assert len(gates) == 2
        gates[1].set()
        await _turns(3)
        assert _next_change(hass) == _at(WED_2000)
        gates[0].set()
        await settle(hass)
    assert _next_change(hass) == _at(WED_2000)


async def test_a_read_finishing_after_the_helper_is_deleted(
    hass: HomeAssistant,
) -> None:
    await _helper(hass, OVERNIGHT)
    await setup_entries(hass, _mirror())
    with _held_reads() as gates:
        await _report_again(hass)
        await _reload_helper(hass, None)
        gates[0].set()
        await settle(hass)
    assert hass.states.get(MIRROR).state == "unavailable"


async def test_a_read_finishing_after_the_schedule_is_removed(
    hass: HomeAssistant,
) -> None:
    """It must not write the removed schedule's state back."""
    await _helper(hass, OVERNIGHT)
    entry = _mirror()
    await setup_entries(hass, entry)
    with _held_reads() as gates:
        await _reload_helper(hass, EARLIER)
        assert await hass.config_entries.async_remove(entry.entry_id)
        gates[0].set()
        await settle(hass)
    assert hass.states.get(MIRROR) is None


async def test_a_schedule_entity_that_cannot_be_read(hass: HomeAssistant) -> None:
    """Without the helper's blocks there is no next_change."""
    hass.states.async_set(HELPER, "on", {"next_event": WED_2200})
    await setup_entries(hass, _mirror())
    state = hass.states.get(MIRROR)
    assert state.state == "on"
    assert state.attributes["next_change"] is None
