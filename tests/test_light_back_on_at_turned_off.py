"""An automation that turns the light back on as it turns off.

The automation reacts to the light turning off, by its turned_off event or by
its state going off, and turns it on again, through the virtual light or on
the real light. The off command goes out before the event and the write, so
the turn-on comes after it: the room ends lit, with the virtual light on and
its timer running.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from homeassistant.setup import async_setup_component

from tests.conftest import make_light_entry, settle, setup_entries
from tests.events import tick
from tests.real_entities import InstantLight, RealLight, add_real

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

REAL = "light.real_1"
VIRTUAL = "light.matrix_light"
EVENTS = "event.matrix_light_events"

TRIGGERS = {
    "event": {
        "platform": "state",
        "entity_id": EVENTS,
        "attribute": "event_type",
        "to": "turned_off",
    },
    "state": {"platform": "state", "entity_id": VIRTUAL, "to": "off"},
}


def _back_on(trigger: dict, target: str) -> dict:
    action = {"action": "light.turn_on", "target": {"entity_id": target}}
    return {"automation": {"alias": "Back on", "trigger": trigger, "action": action}}


async def _call(hass: HomeAssistant, service: str, entity_id: str) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": entity_id}, blocking=True
    )
    await settle(hass)


async def _lit_room_with_an_automation(
    hass: HomeAssistant, real: type, trigger: str, target: str
) -> RealLight:
    lamp = real("real_1")
    await add_real(hass, lamp)
    await setup_entries(hass, make_light_entry())
    await settle(hass)
    assert await async_setup_component(
        hass, "automation", _back_on(TRIGGERS[trigger], target)
    )
    await _call(hass, "turn_on", VIRTUAL)
    assert lamp.is_on
    return lamp


async def _turn_off(hass: HomeAssistant, freezer, how: str) -> None:
    if how == "timer":
        await tick(hass, freezer, 61)
    else:
        await _call(hass, "turn_off", VIRTUAL)
    await settle(hass)


def _shown(hass: HomeAssistant, lamp: RealLight) -> tuple[bool, str, str]:
    state = hass.states.get(VIRTUAL)
    return lamp.is_on, state.state, state.attributes["molight_state"]


@pytest.mark.parametrize("real", [RealLight, InstantLight])
@pytest.mark.parametrize("how", ["timer", "virtual"])
@pytest.mark.parametrize("target", [VIRTUAL, REAL])
async def test_turning_back_on_at_turned_off_lights_the_room(
    hass: HomeAssistant, freezer, real: type, how: str, target: str
) -> None:
    """A turn-on made at the turned_off event lights the room again."""
    lamp = await _lit_room_with_an_automation(hass, real, "event", target)
    await _turn_off(hass, freezer, how)
    assert _shown(hass, lamp) == (True, "on", "active")


@pytest.mark.parametrize("real", [RealLight, InstantLight])
@pytest.mark.parametrize("how", ["timer", "virtual"])
@pytest.mark.parametrize("target", [VIRTUAL, REAL])
async def test_turning_back_on_at_the_off_state_lights_the_room(
    hass: HomeAssistant, freezer, real: type, how: str, target: str
) -> None:
    """A turn-on made as the state goes off lights the room again."""
    lamp = await _lit_room_with_an_automation(hass, real, "state", target)
    await _turn_off(hass, freezer, how)
    assert _shown(hass, lamp) == (True, "on", "active")
