"""A Settings Preset picked as the light turns off leaves the off in place.

The pick reloads the light. An automation triggered by the light's turned_off
event can run before the light has written its off state, so the picker waits
for that write: the reloaded light stays off, a manual off stays recorded, and
no second turned_off is sent. An automation triggered by the light's own state
runs after the write, and gives the same result.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from homeassistant.core import callback
from homeassistant.setup import async_setup_component

from custom_components.molight.const import (
    CONF_OCCUPANCY_SENSOR,
    CONF_TURN_OFF_TIMEOUT,
)
from tests.conftest import settle, setup_entries
from tests.events import tick
from tests.real_entities import InstantLight, RealLight, add_real
from tests.test_light_preset import _light, _preset

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant

REAL = "light.real_1"
VIRTUAL = "light.hall"
EVENTS = "event.hall_events"
PICKER = "select.hall_settings_preset"
MOTION = "binary_sensor.hall_motion"

TRIGGERS = {
    "event": {
        "platform": "state",
        "entity_id": EVENTS,
        "attribute": "event_type",
        "to": "turned_off",
    },
    "state": {"platform": "state", "entity_id": VIRTUAL, "to": "off"},
}
PICK = {
    "action": "select.select_option",
    "target": {"entity_id": PICKER},
    "data": {"option": "Guests"},
}


async def _room(
    hass: HomeAssistant, trigger: str, real: type = InstantLight, **settings
) -> RealLight:
    """A lit hall whose automation picks the Guests preset as the light turns off."""
    assert await async_setup_component(hass, "homeassistant", {})
    lamp = real("real_1")
    await add_real(hass, lamp)
    hass.states.async_set(MOTION, "off")
    guests = _preset("Guests", **{CONF_TURN_OFF_TIMEOUT: 300, **settings})
    await setup_entries(hass, guests, _light(guests, **settings))
    await settle(hass)
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "Guests",
                "trigger": TRIGGERS[trigger],
                "action": PICK,
            }
        },
    )
    return lamp


def _sent(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Record each event the Events entity sends, not the one a reload restores."""
    seen: list[tuple[str, str]] = []

    @callback
    def _on_state(event: Event) -> None:
        if event.data["entity_id"] != EVENTS:
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if old is None or new is None:
            return
        if "unavailable" in (old.state, new.state) or old.state == new.state:
            return
        seen.append((new.attributes["event_type"], new.attributes["reason"]))

    hass.bus.async_listen("state_changed", _on_state)
    return seen


async def _call(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call(
        "light", service, {"entity_id": VIRTUAL}, blocking=True
    )
    await settle(hass)


@pytest.mark.parametrize("real", [InstantLight, RealLight])
@pytest.mark.parametrize("trigger", ["event", "state"])
async def test_manual_off_stands_when_a_preset_is_picked_as_it_turns_off(
    hass: HomeAssistant, trigger: str, real: type
) -> None:
    """Someone turns the light off in an occupied room: the pick leaves it off."""
    lamp = await _room(hass, trigger, real, **{CONF_OCCUPANCY_SENSOR: MOTION})
    hass.states.async_set(MOTION, "on")
    await settle(hass)
    assert lamp.is_on

    await _call(hass, "turn_off")
    await settle(hass)

    state = hass.states.get(VIRTUAL)
    assert hass.states.get(PICKER).state == "Guests"
    assert (lamp.is_on, state.state, state.attributes["molight_state"]) == (
        False,
        "off",
        "idle",
    )


@pytest.mark.parametrize("how", ["timer", "virtual"])
@pytest.mark.parametrize("trigger", ["event", "state"])
async def test_one_turned_off_when_a_preset_is_picked_as_it_turns_off(
    hass: HomeAssistant, freezer, trigger: str, how: str
) -> None:
    """One off sends one turned_off, and turned_off_by keeps its reason."""
    lamp = await _room(hass, trigger)
    await _call(hass, "turn_on")
    assert lamp.is_on
    events = _sent(hass)

    if how == "timer":
        await tick(hass, freezer, 61)
    else:
        await _call(hass, "turn_off")
    await settle(hass)

    state = hass.states.get(VIRTUAL)
    assert hass.states.get(PICKER).state == "Guests"
    assert not lamp.is_on
    assert events == [("turned_off", how)]
    assert state.attributes["turned_off_by"] == how
