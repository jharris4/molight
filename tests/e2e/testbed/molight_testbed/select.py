"""Simulated selects for live MoLight end-to-end tests."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import controller_for_entry
from .const import PLAYLIST_SELECT, SOURCE_SELECT, TURN_ON_SELECT
from .entity import TestbedEntity

OPTIONS = ["Cozy", "Focus", "Night"]
# A second select on the same strip, offering none of the options above.
PLAYLIST_OPTIONS = ["Party", "Sunrise"]


class TestbedSelect(TestbedEntity, SelectEntity):
    """A persistent simulated select.

    A test can park it: each select call then waits, like a slow device,
    until the test releases them, and applies its option only then.
    """

    def __init__(self, *args: Any, options: list[str] = OPTIONS) -> None:
        """Initialize a select that answers at once."""
        super().__init__(*args)
        self._attr_options = options
        self._released = asyncio.Event()
        self._released.set()
        self._parked_calls = 0

    @property
    def current_option(self) -> str:
        """Return the persisted selection."""
        return str(self.record["state"])

    async def async_select_option(self, option: str) -> None:
        """Apply and persist a standard select command."""
        if option not in self.options:
            raise ValueError(f"Unsupported option: {option}")
        if not self._released.is_set():
            self._parked_calls += 1
            self.async_write_ha_state()
            try:
                await self._released.wait()
            finally:
                # Also when the caller gives up on the call and cancels it.
                self._parked_calls -= 1
                self.async_write_ha_state()
        self.record["state"] = option
        self.record["last_command"] = {"service": "select_option", "option": option}
        await self.controller.async_save()
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the last option command and the calls being held."""
        return {
            "testbed_last_command": self.record.get("last_command"),
            "testbed_parked": not self._released.is_set(),
            "testbed_parked_calls": self._parked_calls,
        }

    def set_test_parked(self, parked: bool) -> None:
        """Hold the select calls from now on, or let the held ones finish."""
        if parked:
            self._released.clear()
        else:
            self._released.set()

    def set_test_state(
        self, state: str | float | bool, attributes: dict[str, Any]
    ) -> None:
        """Set even an invalid option so fallback behavior can be exercised."""
        self.record["state"] = str(state)
        self.record["attributes"].update(attributes)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the option source and the two turn-on selection select fixtures."""
    controller = controller_for_entry(hass, entry)
    async_add_entities(
        [
            TestbedSelect(
                controller,
                TURN_ON_SELECT,
                "select.e2e_turn_on_selection",
                "E2E Turn-on Selection",
            ),
            TestbedSelect(
                controller,
                PLAYLIST_SELECT,
                "select.e2e_turn_on_playlist",
                "E2E Turn-on Playlist",
                options=PLAYLIST_OPTIONS,
            ),
            TestbedSelect(
                controller,
                SOURCE_SELECT,
                "select.e2e_source_mode",
                "E2E Source Mode",
            ),
        ]
    )
