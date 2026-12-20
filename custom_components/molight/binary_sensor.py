"""Binary sensor platform for MoLight.

Provides five sensor types, all created via the config flow:

  VirtualOccupancySensor:          wraps one real sensor with an occupancy timeout;
                                   exposes latest_occupied_time = last_off - timeout
  VirtualCombinedOccupancySensor:  combines MoLight occupancy sensors using
                                   trigger/maintain logic; latest_occupied_time
                                   is the max across all constituents
  VirtualIlluminanceSensor:        compares a lux sensor to a threshold
  VirtualScheduleSensor:           evaluates time windows or mirrors a binary sensor
                                   or a Schedule helper
  VirtualCombinedScheduleSensor:   combines schedules with any/all logic
"""

from __future__ import annotations

import contextlib
import logging
import math
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import (
    ENTITY_ID_FORMAT,
    BinarySensorEntity,
)
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntryChange,
    ConfigEntryDisabler,
)
from homeassistant.const import (
    ATTR_RESTORED,
    EVENT_CORE_CONFIG_UPDATE,
    EVENT_HOMEASSISTANT_STARTED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, CoreState, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_call_later,
    async_track_entity_registry_updated_event,
    async_track_point_in_time,
    async_track_state_change_event,
)
from homeassistant.helpers.restore_state import RestoredExtraData
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .const import (
    COMBINE_LATEST,
    CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_ILLUMINANCE_HYSTERESIS,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_MAINTAIN_SENSORS,
    CONF_NAME,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_INVERT,
    CONF_SCHEDULE_OPERATOR,
    CONF_SCHEDULE_SOURCE,
    CONF_TIME_WINDOWS,
    CONF_TRIGGER_SENSORS,
    DATA_SCHEDULE_WATCH,
    DEFAULT_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    DEFAULT_FALSE_DETECTION_GRACE,
    DEFAULT_ILLUMINANCE_HYSTERESIS,
    DEFAULT_ILLUMINANCE_THRESHOLD,
    DEFAULT_OCCUPANCY_TIMEOUT,
    DEFAULT_SCHEDULE_OPERATOR,
    DOMAIN,
    EDGE_COMBINE,
    EDGE_OFFSET,
    EDGE_SUN,
    EDGE_TIME,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_SCHEDULE,
    EVENT_FALSE_DETECTION,
    RELOAD_GRACE,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_DEFINITION_TIME,
    SCHEDULE_OPERATOR_ALL,
    SUN_EVENTS,
)
from .helpers import (
    EntityIdFollowingRestoreEntity,
    GoneJudge,
    entity_gone,
    entity_id_changed_to,
    entry_device_info,
    entry_settings,
    same_entity,
    send_event,
    sensor_dependencies,
    suggested_entity_id,
)
from .issues import (
    ISSUE_COMBINED_SCHEDULE_CYCLE,
    ISSUE_OCCUPANCY_SOURCE_CYCLE,
    ISSUE_SCHEDULE_SOURCE_CYCLE,
    ISSUE_SCHEDULE_WINDOW_NEVER_OPENS,
    async_clear_issue,
    async_raise_issue,
)

if TYPE_CHECKING:
    import asyncio
    from collections.abc import Iterable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import Event, EventStateChangedData, State
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeassistant.helpers.restore_state import RestoreEntity

_LOGGER = logging.getLogger(__name__)

# How long after an input loads a combined occupancy sensor waits for the
# maintain sensor reading it to report that it loaded occupied (seconds).
_LATE_SETTLE = 2


def _real_state_change(event: Event[EventStateChangedData]) -> bool:
    """Return True when the event is an actual state change.

    Filters out entities going unavailable/unknown (being briefly unavailable
    is no occupancy or darkness change) and attribute-only updates (many
    real sensors push battery/lux attributes while their state is unchanged).
    """
    new_state = event.data.get("new_state")
    old_state = event.data.get("old_state")
    if new_state is None or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False
    return old_state is None or old_state.state != new_state.state


def _restored_latest_occupied_time(last_state: State | None) -> datetime | None:
    """Parse latest_occupied_time from a restored state, if present and valid."""
    if last_state is None:
        return None
    raw = last_state.attributes.get("latest_occupied_time")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        return None


def _parse_datetime(value: object) -> datetime | None:
    """Parse a stored ISO datetime attribute."""
    if not isinstance(value, str):
        return None
    with contextlib.suppress(ValueError):
        return datetime.fromisoformat(value)
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MoLight binary sensor entities from a config entry."""
    entity_type = entry.data[CONF_ENTITY_TYPE]

    entity_map = {
        ENTITY_TYPE_OCCUPANCY: VirtualOccupancySensor,
        ENTITY_TYPE_COMBINED_OCCUPANCY: VirtualCombinedOccupancySensor,
        ENTITY_TYPE_ILLUMINANCE: VirtualIlluminanceSensor,
        ENTITY_TYPE_SCHEDULE: VirtualScheduleSensor,
        ENTITY_TYPE_COMBINED_SCHEDULE: VirtualCombinedScheduleSensor,
    }

    cls = entity_map.get(entity_type)
    if cls is not None:
        entity = cls(hass, entry)
        if entity_id := suggested_entity_id(hass, entry, ENTITY_ID_FORMAT):
            entity.entity_id = entity_id
        async_add_entities([entity])


# ---------------------------------------------------------------------------
# Virtual Occupancy Sensor
# ---------------------------------------------------------------------------


class VirtualOccupancySensor(BinarySensorEntity, EntityIdFollowingRestoreEntity):
    """Wraps a single real binary sensor with an occupancy timeout.

    is_on mirrors the real sensor directly (no delay).
    latest_occupied_time = last_turn_off - timeout, representing our best
    estimate of when the person actually left.

    False-detection classification (when false_detection_grace > 0): a visit
    whose on-duration exceeds the timeout by no more than the grace contained
    exactly one instantaneous detection: the sensor never re-triggered
    during its hold time, so it was almost certainly a fly/heat blip, or a
    brief pass-through. Such visits don't advance latest_occupied_time, are
    counted in false_detection_count, and flag the clear via
    last_clear_false_detection so lights can turn off after their
    false-detection off delay.

    Clear after unavailable (when clear_after_unavailable_timeout > 0): a source
    that stays unavailable/unknown while occupied would otherwise
    hold occupancy (and any lights it lit) on forever. Instead, the person
    is assumed present right up to the dropout: latest_occupied_time advances
    to that moment immediately, and if the source hasn't recovered after the
    timeout the occupancy is cleared, flagged via last_clear_unavailable.
    Such clears are never classified as false detections (the room may well
    still be occupied), so lights that reference it run their turn-off timer.
    A recovery cancels the pending clear: straight to "off" is processed as a
    real clear, straight to "on" simply continues the visit.
    """

    _attr_device_class = "occupancy"
    _attr_has_entity_name = True
    _attr_name = None  # the device's name
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"source_entity"})

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the virtual occupancy sensor."""
        self.hass = hass
        cfg = entry_settings(entry)
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = entry_device_info(entry)
        self._entry_id = entry.entry_id
        self._source_sensor: str = cfg[CONF_OCCUPANCY_SOURCE]
        self._timeout: int = int(
            cfg.get(CONF_OCCUPANCY_TIMEOUT, DEFAULT_OCCUPANCY_TIMEOUT)
        )
        self._grace: float = float(
            cfg.get(CONF_FALSE_DETECTION_GRACE, DEFAULT_FALSE_DETECTION_GRACE)
        )
        self._unavailable_timeout: int = int(
            cfg.get(
                CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
                DEFAULT_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
            )
        )
        self._attr_is_on = False
        self._latest_occupied_time: datetime | None = None
        self._last_on_time: datetime | None = None
        self._false_count: int = 0
        self._last_clear_false: bool = False
        self._last_clear_unavailable: bool = False
        self._unavailable_unsub: CALLBACK_TYPE | None = None
        # When the dropout began, while its clear is pending; kept through unload.
        self._dropout: datetime | None = None
        # Whether the source is computed from this sensor, as a group can be.
        self._source_cycle = False
        self._cycle_issue: str | None = None
        # What the source is computed from, watched for coming to include it.
        self._inputs: set[str] = set()
        self._inputs_unsub: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        """Restore state and watch the source sensor."""
        await super().async_added_to_hass()
        self._gone = GoneJudge(self.hass)
        self.async_on_remove(self._gone.cancel_all)
        last = await self.async_get_last_state()
        self._latest_occupied_time = _restored_latest_occupied_time(last)
        # A visit's last_on_time, its clear's classification and an occupied
        # dropout describe one source; an options edit that switches the
        # source leaves them behind. A save that predates the source record
        # is trusted.
        extra = await self.async_get_last_extra_data()
        saved = extra.as_dict() if extra is not None else {}
        saved_source = saved.get("source")
        same_source = saved_source is None or same_entity(
            self.hass, saved_source, self._source_sensor
        )
        if last is not None:
            with contextlib.suppress(ValueError, TypeError):
                self._false_count = int(
                    last.attributes.get("false_detection_count") or 0
                )
            attrs = last.attributes
            if same_source and last.state == "off":
                # The flags describe this very clear, which still stands.
                self._last_clear_false = bool(attrs.get("last_clear_false_detection"))
                self._last_clear_unavailable = bool(attrs.get("last_clear_unavailable"))
            # Only a visit that was still running owns its last_on_time: a
            # last_on_time restored alongside an "off" state belongs to a
            # finished pre-restart visit and would skew the next
            # classification.
            raw = attrs.get("last_on_time")
            if raw and last.state == "on" and same_source:
                with contextlib.suppress(ValueError, TypeError):
                    self._last_on_time = datetime.fromisoformat(raw)
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self._source_sensor], self._handle_sensor_change
            )
        )
        self.async_on_remove(self._cancel_unavailable_timer)
        self.async_on_remove(self._unwatch_inputs)
        restored_on = same_source and last is not None and last.state == "on"
        self._seed_state(
            restored_on=restored_on,
            dropout=_parse_datetime(saved.get("dropout")) if restored_on else None,
        )

    def _seed_state(
        self, *, restored_on: bool, dropout: datetime | None = None
    ) -> None:
        state = self.hass.states.get(self._source_sensor)
        if self._source_includes_self():
            # Nothing to read, and no outage that ends by itself to carry.
            self._attr_is_on = False
        elif (
            restored_on
            and (state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN))
            and self.hass.state is CoreState.running
        ):
            # Not at startup, where the source may just not have loaded yet.
            # A saved outage is still the same one: another invalid report
            # since is no recovery. A source with no state at all was removed;
            # that dropout advanced latest_occupied_time to when it happened.
            self._resume_dropout(
                dropout
                or (
                    state.last_changed
                    if state is not None
                    else self._latest_occupied_time or datetime.now(UTC)
                )
            )
        elif state:
            self._attr_is_on = state.state == "on"
            running = self.hass.state is CoreState.running
            if self._attr_is_on and self._last_on_time is None and running:
                # Only a mid-run reload makes last_changed a real estimate; at
                # startup it is just the restart moment.
                self._last_on_time = state.last_changed
            elif restored_on and not self._attr_is_on and running:
                # The source cleared while this sensor was not loaded.
                self._record_clear(state.last_changed)
        self.async_write_ha_state()

    def _source_includes_self(self) -> bool:
        """Whether the source is computed from this sensor, as a group can be.

        The forms reject one, but a group can change afterwards. Reading it
        would keep this sensor on by its own state, so it counts as a source
        that cannot be read. What it is computed from is watched: it can come
        to include this sensor while the source itself reports nothing new.
        """
        inputs = sensor_dependencies(self.hass, [self._source_sensor])
        cyclic = self.entity_id in inputs
        inputs -= {self._source_sensor, self.entity_id}
        if inputs != self._inputs:
            self._unwatch_inputs()
            self._inputs = inputs
            if inputs:
                self._inputs_unsub = async_track_state_change_event(
                    self.hass, sorted(inputs), self._handle_input_change
                )
        if cyclic and not self._source_cycle:
            _LOGGER.warning(
                "Occupancy sensor %s is part of its own source %s; remove it "
                "there or pick another source",
                self.entity_id,
                self._source_sensor,
            )
            self._cycle_issue = async_raise_issue(
                self.hass,
                self._entry_id,
                ISSUE_OCCUPANCY_SOURCE_CYCLE,
                {"entity": self.entity_id, "source": self._source_sensor},
            )
        elif not cyclic and self._cycle_issue is not None:
            async_clear_issue(self.hass, self._cycle_issue)
            self._cycle_issue = None
        self._source_cycle = cyclic
        return cyclic

    @callback
    def _unwatch_inputs(self) -> None:
        if self._inputs_unsub is not None:
            self._inputs_unsub()
            self._inputs_unsub = None
        self._inputs = set()

    @callback
    def _handle_input_change(self, _event: Event[EventStateChangedData]) -> None:
        """Judge the source again when what it is computed from changes."""
        self._source_changed_use()

    def _source_changed_use(self) -> bool:
        """Apply the source starting or ceasing to include this sensor.

        Returns True when it did either, or still includes it: its report is
        then not read.
        """
        was_cyclic = self._source_cycle
        if self._source_includes_self():
            if was_cyclic:
                return True
            if self._attr_is_on and self._unavailable_timeout <= 0:
                # Unlike an outage it cannot end by itself: clear now.
                self._latest_occupied_time = datetime.now(UTC)
                self._unavailable_finished(self._latest_occupied_time)
            else:
                self._on_source_unavailable()
            return True
        if was_cyclic:
            # Usable again: read as when first seen.
            self._cancel_unavailable_timer()
            self._dropout = None
            self._seed_state(restored_on=bool(self._attr_is_on))
        return was_cyclic

    @callback
    def _handle_sensor_change(self, event: Event[EventStateChangedData]) -> None:
        if self._source_changed_use():
            return
        new_state = event.data.get("new_state")
        if new_state is None:
            # A source whose entity ID changed did not drop out, and the
            # clear-after-unavailable timer is grace enough for a reload.
            self._gone.run_unless_entity_id_changed(
                self._source_sensor, self._on_source_unavailable, grace=False
            )
            return
        if new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self._on_source_unavailable()
            return
        if not _real_state_change(event):
            return
        self._cancel_unavailable_timer()
        self._dropout = None
        if new_state.state == "on":
            # A recovery from unavailable while already occupied continues the
            # running visit; recording last_on_time again here would make a later
            # clear measure the on-duration from the recovery moment and
            # misclassify a long visit as a false detection.
            if not self._attr_is_on:
                # Before startup finishes, an on-event is a late-loading
                # source replaying a pre-restart visit: its true start is
                # unknown, so leave the visit unclassified (as in _seed_state).
                # The same holds when the source is first provided after startup
                # (HA kept a restored placeholder for it until its integration
                # loaded), however long after HA reported running that is.
                old_state = event.data.get("old_state")
                first_sighting = (
                    old_state is not None
                    and old_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                    and bool(old_state.attributes.get(ATTR_RESTORED))
                )
                self._last_on_time = (
                    None
                    if first_sighting or self.hass.state is not CoreState.running
                    else datetime.now(UTC)
                )
            self._attr_is_on = True
        else:
            if not self._attr_is_on:
                # Already cleared (the clear-after-unavailable timer finished): a late
                # recovery straight to "off" must not re-process the clear,
                # which would advance latest_occupied_time past the dropout
                # and overwrite the clear's classification.
                return
            self._record_clear(datetime.now(UTC))
            self._attr_is_on = False
        self.async_write_ha_state()

    def _record_clear(self, cleared: datetime) -> None:
        """Classify the visit the source just ended and date the departure."""
        self._last_clear_false = self._is_false_detection(cleared)
        self._last_clear_unavailable = False
        if self._last_clear_false:
            self._false_count += 1
            send_event(
                self.hass,
                self._entry_id,
                EVENT_FALSE_DETECTION,
                on_duration=round((cleared - self._last_on_time).total_seconds(), 1),
            )
            return
        candidate = cleared - timedelta(seconds=self._timeout)
        if self._latest_occupied_time is None or candidate > self._latest_occupied_time:
            self._latest_occupied_time = candidate

    def _resume_dropout(self, dropout: datetime) -> None:
        """Carry an occupied dropout across a reload, keeping its finish time."""
        self._attr_is_on = True
        if self._unavailable_timeout <= 0:
            return
        if self._latest_occupied_time is None or dropout > self._latest_occupied_time:
            self._latest_occupied_time = dropout
        elapsed = (datetime.now(UTC) - dropout).total_seconds()
        if elapsed >= self._unavailable_timeout:
            self._attr_is_on = False
            self._last_clear_false = False
            self._last_clear_unavailable = True
            return
        self._dropout = dropout
        self._unavailable_unsub = async_call_later(
            self.hass, self._unavailable_timeout - elapsed, self._unavailable_finished
        )

    @callback
    def _on_source_unavailable(self) -> None:
        """Start the clear-after-unavailable timer for an occupied dropout."""
        if (
            self._unavailable_timeout <= 0
            or not self._attr_is_on
            or self._unavailable_unsub is not None
        ):
            return
        # The person may have been present right up to the dropout, so advance
        # latest_occupied_time now, whether or not the source recovers.
        now = datetime.now(UTC)
        if self._latest_occupied_time is None or now > self._latest_occupied_time:
            self._latest_occupied_time = now
        self._dropout = now
        self._unavailable_unsub = async_call_later(
            self.hass, self._unavailable_timeout, self._unavailable_finished
        )
        self.async_write_ha_state()

    @callback
    def _unavailable_finished(self, _now: datetime) -> None:
        self._unavailable_unsub = None
        self._dropout = None
        self._attr_is_on = False
        self._last_clear_false = False
        self._last_clear_unavailable = True
        self.async_write_ha_state()

    @callback
    def _cancel_unavailable_timer(self) -> None:
        if self._unavailable_unsub is not None:
            self._unavailable_unsub()
            self._unavailable_unsub = None

    def _is_false_detection(self, now: datetime) -> bool:
        if self._grace <= 0 or self._last_on_time is None:
            return False
        on_duration = (now - self._last_on_time).total_seconds()
        return on_duration - self._timeout <= self._grace

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Save which source the saved last_on_time and classification belong to.

        And when a running outage of it began.
        """
        return RestoredExtraData(
            {
                "source": self._source_sensor,
                "dropout": self._dropout.isoformat() if self._dropout else None,
            }
        )

    @property
    def extra_state_attributes(self) -> dict:
        """Return occupancy bookkeeping attributes."""
        lot = self._latest_occupied_time
        return {
            "latest_occupied_time": lot.isoformat() if lot else None,
            "occupancy_timeout": self._timeout,
            "last_on_time": (
                self._last_on_time.isoformat() if self._last_on_time else None
            ),
            "last_clear_false_detection": self._last_clear_false,
            "false_detection_count": self._false_count,
            "last_clear_unavailable": self._last_clear_unavailable,
            "source_entity": self._source_sensor,
        }


# ---------------------------------------------------------------------------
# Virtual Combined Occupancy Sensor
# ---------------------------------------------------------------------------


class VirtualCombinedOccupancySensor(
    BinarySensorEntity, EntityIdFollowingRestoreEntity
):
    """Combines multiple MoLight occupancy sensors using trigger/maintain logic.

    Trigger sensors start occupancy; maintain sensors extend it once started.
    latest_occupied_time is the max of all constituents' latest_occupied_time
    attributes, propagated whenever a constituent turns off.

    False-detection classification: constituents that classify a clear as a
    false detection don't advance their latest_occupied_time, so a combined
    visit during which no constituent advanced its own was made up entirely
    of false (or stale) detections, so count it and flag the clear. Each one is
    judged against its own history: the max can hide one's advance.
    """

    _attr_device_class = "occupancy"
    _attr_has_entity_name = True
    _attr_name = None  # the device's name
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"trigger_sensors", "maintain_sensors"})

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the combined occupancy sensor."""
        self.hass = hass
        cfg = entry_settings(entry)
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = entry_device_info(entry)
        self._entry_id = entry.entry_id
        self._trigger_sensors: list[str] = cfg.get(CONF_TRIGGER_SENSORS, [])
        self._maintain_sensors: list[str] = cfg.get(CONF_MAINTAIN_SENSORS, [])
        self._attr_is_on = False
        self._latest_occupied_time: datetime | None = None
        # The latest_occupied_time each constituent was last seen with.
        self._seen_lots: dict[str, datetime] = {}
        # Constituents not yet seen: their first report is history.
        self._no_baseline: set[str] = set()
        # Whether a constituent showed a genuine detection in the running visit.
        self._visit_genuine = False
        # When the visit started, as its trigger dated it; None when unwitnessed.
        self._last_on_time: datetime | None = None
        # The constituents a restored "on" was saved with, each with the
        # latest_occupied_time it had shown, if any.
        self._saved_lots: dict[str, datetime | None] | None = None
        self._false_count: int = 0
        self._last_clear_false: bool = False
        # A restored "on" that no constituent confirmed at seed time: a
        # maintain sensor that reads occupied as the rest of startup unfolds
        # may still carry it across (see _seed_state).
        self._restored_carry = False
        self._startup_done = True
        self._unreported_maintain: set[str] = set()
        # Maintain sensors that reported while an input of theirs had not:
        # only these may still carry with a start they did not witness.
        self._late_maintain: set[str] = set()
        self._late_unsub: CALLBACK_TYPE | None = None
        self._late_settle_unsub: CALLBACK_TYPE | None = None
        self._unsub_started: CALLBACK_TYPE | None = None
        # Constituents that were on when their entry unloaded, each with the
        # timer that ends its grace: they count as on until they report again.
        self._reloading: dict[str, CALLBACK_TYPE] = {}

    async def async_added_to_hass(self) -> None:
        """Restore state and watch all constituent sensors."""
        await super().async_added_to_hass()
        self._gone = GoneJudge(self.hass)
        self.async_on_remove(self._gone.cancel_all)
        last = await self.async_get_last_state()
        self._latest_occupied_time = _restored_latest_occupied_time(last)
        extra = await self.async_get_last_extra_data()
        saved = extra.as_dict() if extra is not None else {}
        if last is not None:
            with contextlib.suppress(ValueError, TypeError):
                self._false_count = int(
                    last.attributes.get("false_detection_count") or 0
                )
            # A clear's classification describes these constituents; an edit
            # leaves it behind. A save that predates the record is trusted.
            if last.state == "off" and self._saved_for_constituents(saved):
                self._last_clear_false = bool(
                    last.attributes.get("last_clear_false_detection")
                )
        # An "on" still waiting to be carried (see _seed_state) was saved
        # as "off"; the save's carry flag says so.
        restored_on = (last is not None and last.state == "on") or bool(
            saved.get("carry")
        )
        if restored_on and last is not None:
            self._last_on_time = _parse_datetime(last.attributes.get("last_on_time"))
        # Deprecated name of visit_genuine, kept for one release.
        genuine = saved.get("visit_genuine", saved.get("cycle_genuine"))
        if restored_on and genuine is not None:
            # The running visit keeps a genuine detection it already contained.
            self._visit_genuine = bool(genuine)
            lots = saved.get("lots")
            self._saved_lots = {
                entity_id_changed_to(self.hass, entity_id)
                or entity_id: _parse_datetime(raw)
                for entity_id, raw in (lots if isinstance(lots, dict) else {}).items()
            }
        all_sensors = list(
            dict.fromkeys(self._trigger_sensors + self._maintain_sensors)
        )
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, all_sensors, self._handle_occupancy_change
            )
        )
        self._seed_state(restored_on=restored_on)

    def _seed_state(self, *, restored_on: bool) -> None:
        self._absorb_constituent_history()
        if self._any_on(self._trigger_sensors):
            self._attr_is_on = True
            if not restored_on:
                self._last_on_time = self._visit_started(
                    witnessed=self.hass.state is CoreState.running
                )
        elif restored_on and self._any_on(self._maintain_sensors):
            # Intentional startup exception to "maintain sensors never start
            # occupancy": the restored state is direct evidence that occupancy
            # was already triggered before the restart, so a maintain sensor
            # still reading occupied carries it across. (An on-duration
            # heuristic can't do this job: constituents rewrite their state
            # at startup, resetting last_changed, and it would wrongly start
            # occupancy on a mid-run options reload.)
            self._attr_is_on = True
        elif restored_on:
            # Constituents are separate config entries that set up
            # concurrently, so a maintain sensor may still be HA's restored
            # placeholder here (or, for a virtual sensor whose own source has
            # not loaded, a provisional "off"). Let a maintain sensor that
            # reads occupied before startup finishes, or on its first sighting
            # after it, carry the restored visit instead (see
            # _handle_occupancy_change). Seeding off meanwhile is harmless:
            # lights that reference it adopt with a fresh timer and re-check.
            self._restored_carry = True
            self._startup_done = self.hass.state is CoreState.running
            self._unreported_maintain = {
                e for e in self._maintain_sensors if self._unreported(e)
            }
            self._late_maintain = {
                e
                for e in set(self._maintain_sensors) - self._unreported_maintain
                if self._unread_inputs(e)
            }
            self._watch_late_inputs()
            if not self._startup_done:
                self._unsub_started = self.hass.bus.async_listen_once(
                    EVENT_HOMEASSISTANT_STARTED, self._on_startup_done
                )
        if not restored_on:
            self._visit_genuine = False
        self.async_write_ha_state()

    def _absorb_constituent_history(self) -> None:
        """Take over the latest_occupied_time the constituents already carry.

        A visit they saw before this sensor existed, or while it was not
        loaded, is history to measure the next visit against, not a
        detection made during it. Only a constituent that a restored
        running visit already had can have added to that visit meanwhile.
        """
        saved = self._saved_lots or {}
        for entity_id in dict.fromkeys(self._trigger_sensors + self._maintain_sensors):
            if saved.get(entity_id) is not None:
                self._seen_lots[entity_id] = saved[entity_id]
            if self._unreported(entity_id):
                if entity_id not in saved:
                    self._no_baseline.add(entity_id)
            elif (
                self._note_history(entity_id, self.hass.states.get(entity_id))
                and entity_id in saved
            ):
                self._visit_genuine = True

    def _note_history(self, entity_id: str, state: State) -> bool:
        """Record a constituent's latest_occupied_time; True when it advanced."""
        lot = _parse_datetime(state.attributes.get("latest_occupied_time"))
        seen = self._seen_lots.get(entity_id)
        if lot is None or (seen is not None and lot <= seen):
            return False
        self._seen_lots[entity_id] = lot
        if self._latest_occupied_time is None or lot > self._latest_occupied_time:
            self._latest_occupied_time = lot
        return True

    @callback
    def _on_startup_done(self, _event: Event) -> None:
        # A fired one-time listener is already gone; drop our reference so
        # removal doesn't try to unsubscribe it again.
        self._unsub_started = None
        self._startup_done = True

    async def async_will_remove_from_hass(self) -> None:
        """Drop the startup listener and any reload grace timers."""
        await super().async_will_remove_from_hass()
        if self._unsub_started is not None:
            self._unsub_started()
            self._unsub_started = None
        if self._late_unsub is not None:
            self._late_unsub()
            self._late_unsub = None
        if self._late_settle_unsub is not None:
            self._late_settle_unsub()
            self._late_settle_unsub = None
        for cancel in self._reloading.values():
            cancel()
        self._reloading.clear()

    def _unreported(self, entity_id: str) -> bool:
        """Return True while an entity has no state or only a restored placeholder."""
        state = self.hass.states.get(entity_id)
        return state is None or (
            state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            and bool(state.attributes.get(ATTR_RESTORED))
        )

    def _unread_inputs(self, entity_id: str) -> set[str]:
        """Return what a sensor is computed from, at any depth, with no reading.

        Its "off" is then provisional: reading occupied once that input
        loads may be the restored visit.
        """
        return {
            e
            for e in sensor_dependencies(self.hass, [entity_id]) - {entity_id}
            if (state := self.hass.states.get(e)) is None
            or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        }

    def _watch_late_inputs(self) -> None:
        """Watch the inputs the late maintain sensors still wait for."""
        if self._late_unsub is not None:
            self._late_unsub()
            self._late_unsub = None
        inputs = set().union(*(self._unread_inputs(e) for e in self._late_maintain))
        if inputs:
            self._late_unsub = async_track_state_change_event(
                self.hass, sorted(inputs), self._handle_late_input
            )

    @callback
    def _handle_late_input(self, _event: Event[EventStateChangedData]) -> None:
        # Judged once the sensor that reads this input has had time to react.
        if self._late_settle_unsub is None:
            self._late_settle_unsub = async_call_later(
                self.hass, _LATE_SETTLE, self._settle_late_maintain
            )

    @callback
    def _settle_late_maintain(self, _now: datetime) -> None:
        """Stop waiting for a maintain sensor whose inputs have all reported."""
        self._late_settle_unsub = None
        settled = {e for e in self._late_maintain if not self._unread_inputs(e)}
        if settled:
            self._late_maintain -= settled
            self._watch_late_inputs()

    @callback
    def _handle_occupancy_change(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        old_state = event.data.get("old_state")
        # Whether it counted as on until this report.
        was_showing = old_state is not None and old_state.state == "on"
        if cancel := self._reloading.pop(entity_id, None):
            cancel()
            was_showing = True
        if event.data.get("new_state") is None:
            # A constituent whose entity ID changed did not drop out: this sensor
            # is about to reload with the new one.
            dropout = datetime.now(UTC)
            self._gone.run_unless_entity_id_changed(
                entity_id,
                lambda: self._recheck_on_dropout(event, dropout, showed=was_showing),
            )
            return
        if not _real_state_change(event):
            self._hold_through_reload(event)
            self._recheck_on_dropout(
                event,
                datetime.now(UTC),
                showed=was_showing and entity_id not in self._reloading,
            )
            return
        new_state = event.data["new_state"]
        # A maintain sensor that reads occupied while startup is still under
        # way, on its first sighting after that, or with a start it did not
        # witness because its own source loaded late (it reports
        # last_on_time: None) carries a restored "on" across (see
        # _seed_state); any later report cannot start occupancy.
        unknown_start = (
            "last_on_time" in new_state.attributes
            and new_state.attributes["last_on_time"] is None
        )
        carry = (
            self._restored_carry
            and entity_id in self._maintain_sensors
            and new_state.state == "on"
            and (
                not self._startup_done
                or entity_id in self._unreported_maintain
                or (unknown_start and entity_id in self._late_maintain)
            )
        )
        was_late = entity_id in self._late_maintain
        self._late_maintain.discard(entity_id)
        if (
            entity_id in self._unreported_maintain
            and self._restored_carry
            and new_state.state != "on"
            and self._unread_inputs(entity_id)
        ):
            # Its first report is an "off" that its own source has yet to back.
            self._late_maintain.add(entity_id)
        if was_late or entity_id in self._late_maintain:
            self._watch_late_inputs()
        self._unreported_maintain.discard(entity_id)

        was_on = self._attr_is_on
        if new_state.state != "on":
            first_report = entity_id in self._no_baseline
            # Its own verdict on the clear decides, whatever history the
            # others carry; a sensor that gives none is judged by its own
            # history moving on.
            genuine = self._note_history(entity_id, new_state)
            verdict = new_state.attributes.get("last_clear_false_detection")
            if was_showing and isinstance(verdict, bool):
                genuine = not verdict
            if genuine and was_on and not first_report:
                self._visit_genuine = True
        self._no_baseline.discard(entity_id)

        if self._any_on(self._trigger_sensors):
            self._attr_is_on = True
        elif self._attr_is_on and self._any_on(self._maintain_sensors):
            pass
        elif carry:
            self._attr_is_on = True
        else:
            self._attr_is_on = False

        if not was_on and self._attr_is_on:
            if not self._restored_carry:
                self._visit_genuine = False
            if not carry:
                self._last_on_time = self._visit_started(witnessed=True)
            # Occupancy has (re)started since the restart; the restored
            # evidence is spent.
            self._restored_carry = False
        elif was_on and not self._attr_is_on:
            self._last_clear_false = not self._visit_genuine
            if self._last_clear_false:
                self._false_count += 1
                send_event(
                    self.hass,
                    self._entry_id,
                    EVENT_FALSE_DETECTION,
                    on_duration=(
                        round(
                            (datetime.now(UTC) - self._last_on_time).total_seconds(), 1
                        )
                        if self._last_on_time is not None
                        else None
                    ),
                )

        self.async_write_ha_state()

    def _hold_through_reload(self, event: Event[EventStateChangedData]) -> None:
        """Keep counting a constituent as on while its entry reloads.

        An unloaded entry leaves HA's restored placeholder, and a reload
        brings the entity back moments later. A real outage gets no grace,
        an entry that stays unloaded only a short one, and a removed entry's
        placeholder is dropped by async_remove_entry before it can matter.
        """
        entity_id = event.data["entity_id"]
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        if (
            old_state is None
            or old_state.state != "on"
            or new_state is None
            or not self._unreported(entity_id)
        ):
            return
        dropout = datetime.now(UTC)

        @callback
        def _finished(_now: datetime) -> None:
            del self._reloading[entity_id]
            self._recheck_on_dropout(event, dropout, showed=True)

        self._reloading[entity_id] = async_call_later(
            self.hass, RELOAD_GRACE, _finished
        )

    def _recheck_on_dropout(
        self, event: Event[EventStateChangedData], dropout: datetime, *, showed: bool
    ) -> None:
        """Clear occupancy when the last constituent still on drops out.

        showed says the constituent counted as on until it dropped out.

        A constituent leaving the state machine (its entry unloaded, the
        entity removed) must not hold the combined sensor on forever. Like
        a clear by a Virtual Occupancy Sensor's Clear after unavailable field, never
        classified as a false detection (the room may still be occupied), and the
        person is assumed present right up to the dropout, so latest_occupied_time
        advances to that moment: lights that reference it run their turn-off
        timer, and a nesting combined sensor sees an advanced lot rather
        than misreading the clear as a false detection.
        """
        new_state = event.data.get("new_state")
        if new_state is not None and new_state.state not in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        ):
            return  # attribute-only update; the combined state can't change
        if not self._attr_is_on:
            return
        if showed and not self._any_on([event.data["entity_id"]]):
            # Present up to its dropout, whoever else keeps the sensor on.
            self._visit_genuine = True
            if (
                self._latest_occupied_time is None
                or dropout > self._latest_occupied_time
            ):
                self._latest_occupied_time = dropout
        if self._any_on(self._trigger_sensors) or self._any_on(self._maintain_sensors):
            if showed:
                self.async_write_ha_state()
            return
        if self._latest_occupied_time is None or dropout > self._latest_occupied_time:
            self._latest_occupied_time = dropout
        self._attr_is_on = False
        self._last_clear_false = False
        self.async_write_ha_state()

    def _visit_started(self, *, witnessed: bool) -> datetime | None:
        """Return when the visit began, by the trigger sensors showing it.

        The earliest of their own timestamps, and unknown if any of them could
        not date its start: a late-loading source that loads occupied is not
        a detection made now. One without a timestamp was seen to start now.
        """
        starts: list[datetime] = []
        for entity_id in self._trigger_sensors:
            state = self.hass.states.get(entity_id)
            if state is None or state.state != "on":
                continue
            if "last_on_time" not in state.attributes:
                if not witnessed:
                    return None
                starts.append(datetime.now(UTC))
                continue
            started = _parse_datetime(state.attributes["last_on_time"])
            if started is None:
                return None
            starts.append(started)
        return min(starts, default=None)

    def _any_on(self, sensors: list[str]) -> bool:
        return any(
            e in self._reloading or ((s := self.hass.states.get(e)) and s.state == "on")
            for e in sensors
        )

    def _constituents(self) -> dict[str, list[str]]:
        return {
            "trigger": sorted(set(self._trigger_sensors)),
            "maintain": sorted(set(self._maintain_sensors)),
        }

    def _saved_for_constituents(self, saved: dict) -> bool:
        """Return whether a save describes the current constituents.

        A save that predates the record is trusted, and one made before a
        constituent's entity ID changed names the former one.
        """
        constituents = saved.get("constituents")
        if constituents is None:
            return True
        if not isinstance(constituents, dict):
            return False
        return {
            role: sorted({entity_id_changed_to(self.hass, e) or e for e in entity_ids})
            for role, entity_ids in constituents.items()
        } == self._constituents()

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Save the running visit's last_on_time and the constituents of the clear.

        Home Assistant saves as it starts, while a restored "on" may still
        wait for a maintain sensor to carry it: that wait is saved too.
        """
        carry = self._restored_carry and (
            not self._startup_done
            or bool(self._unreported_maintain)
            or bool(self._late_maintain)
        )
        return RestoredExtraData(
            {
                "visit_genuine": self._visit_genuine,
                "lots": {
                    e: lot.isoformat() if (lot := self._seen_lots.get(e)) else None
                    for e in dict.fromkeys(
                        self._trigger_sensors + self._maintain_sensors
                    )
                },
                "constituents": self._constituents(),
                "carry": carry,
            }
        )

    @property
    def extra_state_attributes(self) -> dict:
        """Return occupancy bookkeeping attributes."""
        lot = self._latest_occupied_time
        return {
            "latest_occupied_time": lot.isoformat() if lot else None,
            "last_on_time": (
                self._last_on_time.isoformat() if self._last_on_time else None
            ),
            "last_clear_false_detection": self._last_clear_false,
            "false_detection_count": self._false_count,
            "trigger_sensors": list(self._trigger_sensors),
            "maintain_sensors": list(self._maintain_sensors),
        }


# ---------------------------------------------------------------------------
# Virtual Illuminance Sensor
# ---------------------------------------------------------------------------


class VirtualIlluminanceSensor(BinarySensorEntity, EntityIdFollowingRestoreEntity):
    """Binary sensor tracking whether illuminance meets a threshold.

    ON  → bright enough; no artificial lighting needed
    OFF → too dark; artificial lighting may be required

    An optional hysteresis band suppresses flapping when the reading hovers
    around the threshold: the state only becomes bright at
    threshold + hysteresis and only becomes dark below
    threshold - hysteresis; readings inside the band hold the current state.
    """

    _attr_device_class = "light"
    _attr_has_entity_name = True
    _attr_name = None  # the device's name
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"source_entity"})

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the virtual illuminance sensor."""
        self.hass = hass
        cfg = entry_settings(entry)
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = entry_device_info(entry)

        self._source_entity: str = cfg[CONF_ILLUMINANCE_SOURCE]
        self._threshold: float = float(
            cfg.get(CONF_ILLUMINANCE_THRESHOLD, DEFAULT_ILLUMINANCE_THRESHOLD)
        )
        self._hysteresis: float = float(
            cfg.get(CONF_ILLUMINANCE_HYSTERESIS, DEFAULT_ILLUMINANCE_HYSTERESIS)
        )

        self._attr_is_on = False
        self._attr_available = False

    async def async_added_to_hass(self) -> None:
        """Restore state and watch the illuminance source."""
        await super().async_added_to_hass()
        self._gone = GoneJudge(self.hass)
        self.async_on_remove(self._gone.cancel_all)
        last = await self.async_get_last_state()
        # A last known value and its side of the hysteresis band belong to their
        # source. A save that predates the source record is trusted.
        extra = await self.async_get_last_extra_data()
        saved_source = extra.as_dict().get("source") if extra is not None else None
        if (
            last is not None
            and last.state in ("on", "off")
            and (
                saved_source is None
                or same_entity(self.hass, saved_source, self._source_entity)
            )
        ):
            self._attr_is_on = last.state == "on"
            self._attr_available = True
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self._source_entity], self._handle_illuminance_change
            )
        )
        self.async_on_remove(
            async_track_entity_registry_updated_event(
                self.hass, [self._source_entity], self._handle_registry_change
            )
        )
        self._seed_state()
        # A source that has not loaded yet is not gone: judge once started.
        self.async_on_remove(async_at_started(self.hass, self._on_source_gone))

    def _seed_state(self) -> None:
        state = self.hass.states.get(self._source_entity)
        if state:
            self._update_from_state(state.state)
        self.async_write_ha_state()

    @callback
    def _handle_illuminance_change(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data.get("new_state")
        if new_state is None:
            # Deleted or disabled, unless only its entity ID is changing.
            self._gone.run_unless_entity_id_changed(
                self._source_entity, self._on_source_gone
            )
            return
        if new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return  # hold last known value while the source is unavailable
        self._update_from_state(new_state.state)
        self.async_write_ha_state()

    @callback
    def _handle_registry_change(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Notice a source disabled along with its entry, which keeps a placeholder."""
        if event.data["action"] == "update" and "old_entity_id" not in event.data:
            self._on_source_gone()

    @callback
    def _on_source_gone(self, _hass: HomeAssistant | None = None) -> None:
        """Drop the last known value of a source that can never report again."""
        if not self._attr_available or not entity_gone(self.hass, self._source_entity):
            return
        self._attr_available = False
        self._attr_is_on = False
        self.async_write_ha_state()

    def _update_from_state(self, state_value: str) -> None:
        try:
            value = float(state_value)
        except (ValueError, TypeError):
            return  # unparsable reading: hold last known value
        if not math.isfinite(value):
            return  # nan or inf is no reading either
        if not self._attr_available:
            # A first sighting: there is no last known value to apply the
            # hysteresis band to, so judge the bare threshold.
            self._attr_available = True
            self._attr_is_on = value >= self._threshold
            return
        if self._attr_is_on:
            if value < self._threshold - self._hysteresis:
                self._attr_is_on = False
        elif value >= self._threshold + self._hysteresis:
            self._attr_is_on = True

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Save which source the last known value belongs to."""
        return RestoredExtraData({"source": self._source_entity})

    @property
    def extra_state_attributes(self) -> dict:
        """Return the source the reading comes from."""
        return {"source_entity": self._source_entity}


def _edge_time(edge: dict) -> time | None:
    """Return an edge's fixed time, if it has a valid one."""
    if edge.get(EDGE_TIME):
        with contextlib.suppress(ValueError):
            return time.fromisoformat(edge[EDGE_TIME])
    return None


def _edge_sun(edge: dict) -> tuple[str, int] | None:
    """Return an edge's sun event and its offset in minutes, if it has one."""
    if edge.get(EDGE_SUN) not in SUN_EVENTS:
        return None
    offset = 0
    with contextlib.suppress(ValueError, TypeError):
        offset = int(edge.get(EDGE_OFFSET, 0))
    return edge[EDGE_SUN], offset


def _picks_latest(edge: dict) -> bool:
    return edge.get(EDGE_COMBINE, COMBINE_LATEST) == COMBINE_LATEST


_DAY = 24 * 3600
_HALF_DAY = _DAY // 2
# Where a sun event sits on the clock, for what is judged from settings (seconds).
_SUN_CLOCK = {"sunrise": 6 * 3600, "sunset": 18 * 3600}


def _time_clock(at: time) -> int:
    return at.hour * 3600 + at.minute * 60 + at.second


def _sun_clock(sun_event: tuple[str, int]) -> int:
    return _SUN_CLOCK[sun_event[0]] + sun_event[1] * 60


def _fixed_days_after(at: time, sun_event: tuple[str, int] | None) -> int:
    """Return which day a fixed time paired with a sun event falls on.

    Counted in days after the event's day: the occurrence nearest the event's
    place on the clock, so the later of sunset + 4 h and 00:00 is the midnight
    that follows. A tie stays on the event's day.
    """
    if sun_event is None:
        return 0
    days, rest = divmod(_sun_clock(sun_event) - _time_clock(at) + _HALF_DAY, _DAY)
    return days - 1 if rest == 0 and days > 0 else days


def _sun_event(hass: HomeAssistant, event: str, day: date) -> datetime | None:
    """Return a sun event of the solar day whose noon falls on the local day.

    Home Assistant dates a solar day by its noon in UTC, which is the day
    before in time zones far ahead of their longitude (Samoa, Kiritimati).
    """
    if (noon := get_astral_event_date(hass, "noon", day)) is not None:
        day += day - dt_util.as_local(noon).date()
    return get_astral_event_date(hass, event, day)


def _resolve_edge(hass: HomeAssistant, edge: dict | None, day: date) -> datetime | None:
    """Resolve an edge spec to a concrete datetime on the given day."""
    if not isinstance(edge, dict):
        return None
    at, sun_event = _edge_time(edge), _edge_sun(edge)

    fixed: datetime | None = None
    if at is not None:
        fixed = datetime.combine(
            day + timedelta(days=_fixed_days_after(at, sun_event)),
            at,
            tzinfo=dt_util.DEFAULT_TIME_ZONE,
        )

    sun: datetime | None = None
    if sun_event is not None:
        # None on polar days when the event doesn't occur; the fixed
        # time (if any) then stands alone.
        sun = _sun_event(hass, sun_event[0], day)
        if sun is not None:
            sun += timedelta(minutes=sun_event[1])

    candidates = [d for d in (fixed, sun) if d is not None]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    return max(candidates) if _picks_latest(edge) else min(candidates)


def _edge_clock(edge: dict | None) -> tuple[str, int] | None:
    """Return an edge's kind and its place on the clock, from its settings alone.

    The place is in seconds after midnight; a sun offset can push it into a
    neighboring day.
    """
    if not isinstance(edge, dict):
        return None
    at, sun_event = _edge_time(edge), _edge_sun(edge)
    if sun_event is None:
        return None if at is None else ("time", _time_clock(at))
    sun = _sun_clock(sun_event)
    if at is None:
        return (sun_event[0], sun)
    fixed = _time_clock(at) + _fixed_days_after(at, sun_event) * _DAY
    return ("both", max(fixed, sun) if _picks_latest(edge) else min(fixed, sun))


def _end_days_after(start_edge: dict | None, end_edge: dict | None) -> int | None:
    """Return how many days after the start's day the end's day is.

    Judged from the settings, never the resolved times: a sun event drifts
    past a fixed time with the seasons, and the window is then empty that
    day, as with Home Assistant's own sun and time conditions.
    """
    start, end = _edge_clock(start_edge), _edge_clock(end_edge)
    if start is None or end is None:
        return None
    (start_kind, start_at), (end_kind, end_at) = start, end
    if start_kind == end_kind != "both":
        # Two fixed times, or one sun event twice, never swap order: the end
        # is the first one after the start.
        return (start_at - end_at) // _DAY + 1
    # Otherwise by half-days: the end is in the start's half or the next one,
    # so an evening start with a morning end runs overnight. An end at 00:00
    # or 12:00 closes the half before it.
    start_half = start_at // _HALF_DAY
    end_half = -(-end_at // _HALF_DAY) - 1
    return -((end_half - start_half) // 2)


def _resolve_window(
    hass: HomeAssistant, window: dict, day: date
) -> tuple[datetime, datetime] | None:
    start_edge, end_edge = window.get("start"), window.get("end")
    start = _resolve_edge(hass, start_edge, day)
    days = _end_days_after(start_edge, end_edge)
    if start is None or days is None:
        return None
    end = _resolve_edge(hass, end_edge, day + timedelta(days=days))
    if end is None or end.timestamp() <= start.timestamp():
        # No window that day: a sun event has passed the edge it is paired
        # with, or a start in the spring-forward gap landed after the end.
        return None
    return (start, end)


def window_ever_opens(hass: HomeAssistant, window: dict) -> bool:
    """Return whether a window opens on any day of the coming year at this home."""
    today = dt_util.now().date()
    return any(
        _resolve_window(hass, window, today + timedelta(days=offset)) is not None
        for offset in range(366)
    )


# Sun offsets move edges up to 12h into a neighboring day, so extra days are
# resolved and values trusted only from yesterday to the day after tomorrow.
_DAY_OFFSETS = range(-3, 4)
_TRUSTED_DAYS = (-1, 2)


def _merged_window_intervals(
    hass: HomeAssistant, windows: list[dict], now: datetime, day_offsets: Iterable[int]
) -> list[tuple[datetime, datetime]]:
    """Resolve windows on days around now and merge overlaps, oldest first."""
    today = dt_util.as_local(now).date()
    intervals = [
        interval
        for offset in day_offsets
        for window in windows
        if (interval := _resolve_window(hass, window, today + timedelta(days=offset)))
        is not None
    ]
    merged: list[list[datetime]] = []
    # Order and compare by real instant; same-tzinfo datetimes sort by
    # wall clock (PEP 495), which misorders edges around a DST gap.
    for start, end in sorted(
        intervals, key=lambda iv: (iv[0].timestamp(), iv[1].timestamp())
    ):
        # Touching windows stay separate: a 00:00→00:00 window is one per day.
        if merged and start.timestamp() < merged[-1][1].timestamp():
            merged[-1][1] = max(merged[-1][1], end, key=lambda t: t.timestamp())
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


# current_window_start of an inverted schedule with no boundary to date it from.
_INVERTED_MARKER = "inverted"


def _restored_marker(value: object) -> datetime | str | None:
    return value if value == _INVERTED_MARKER else _parse_datetime(value)


def _marker_text(marker: datetime | str | None) -> str | None:
    return marker.isoformat() if isinstance(marker, datetime) else marker


async def _restored_schedule_data(entity: RestoreEntity) -> dict:
    """Return a schedule's saved on/off value, marker and source.

    Read from the extra data, or from the last state where a save predates it.
    """
    if (extra := await entity.async_get_last_extra_data()) is not None:
        return extra.as_dict()
    last = await entity.async_get_last_state()
    if last is None:
        return {}
    return {
        "is_on": last.state == "on" if last.state in ("on", "off") else None,
        "current_window_start": last.attributes.get("current_window_start"),
        "source_entity": last.attributes.get("source_entity"),
        "invert": last.attributes.get("inverted"),
    }


def _value_and_marker(
    is_on: bool, marker: datetime | None, source: State | None, invert: bool
) -> tuple[bool, datetime | None]:
    """Return a binary sensor schedule's value and marker once its source reports.

    Both are kept through an outage of the source, which is no boundary.
    """
    if source is None or source.state not in ("on", "off"):
        return is_on, marker
    if (source.state == "on") == invert:
        return False, None
    return True, marker if is_on and marker is not None else source.last_changed


_SCHEDULE_HELPER_DOMAIN = "schedule"
_WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
# As far ahead as the helper looks for its own next_event.
_HELPER_DAYS = 8


def _helper_next_change(blocks: dict | None, helper: State) -> datetime | None:
    """Return when a Schedule helper next turns on or off, from its blocks.

    Its next_event can be a boundary between blocks that meet, such as
    midnight in an overnight schedule, where it stays on.
    """
    if not blocks:
        return None
    now = dt_util.utcnow()
    today = dt_util.as_local(now).date()
    periods: list[list[datetime]] = []
    for day in range(_HELPER_DAYS):
        on_date = today + timedelta(days=day)
        for block in blocks.get(_WEEKDAYS[on_date.weekday()]) or []:
            start = _helper_time(on_date, block["from"])
            end = _helper_time(on_date, block["to"])
            if periods and start <= periods[-1][1]:
                periods[-1][1] = max(periods[-1][1], end)
            else:
                periods.append([start, end])
    horizon = _helper_time(today + timedelta(days=_HELPER_DAYS), time())
    if helper.state == "on":
        change = next(
            (end for start, end in periods if start <= now < end < horizon), None
        )
    else:
        change = next((start for start, _ in periods if start > now), None)
    return None if change is None else dt_util.as_local(change)


def _helper_time(on_date: date, at: time) -> datetime:
    """Return a block's from or to time on a date; its 24:00 is the next midnight."""
    if at == time.max:
        return _helper_time(on_date + timedelta(days=1), time())
    zone = dt_util.get_default_time_zone()
    return dt_util.as_utc(datetime.combine(on_date, at, tzinfo=zone))


@dataclass
class _SourceWatch:
    """Watches a binary sensor schedule's source while its entry is not loaded."""

    source: str
    invert: bool
    is_on: bool
    marker: datetime | None
    unsub: CALLBACK_TYPE = lambda: None


# ---------------------------------------------------------------------------
# Virtual Schedule Sensor
# ---------------------------------------------------------------------------


class VirtualScheduleSensor(BinarySensorEntity, EntityIdFollowingRestoreEntity):
    """Binary sensor driven by a time window or another binary sensor.

    Each window is {"start": <edge>, "end": <edge>} where an edge is
    {"time": "HH:MM", "sun": "sunset"|"sunrise", "offset": <minutes>,
    "combine": "latest"|"earliest"}, e.g. start at the later of sunset-15min
    and 21:00. A window whose end is set earlier in the
    day than its start runs overnight (see _end_days_after).

    Rather than polling, the sensor resolves concrete boundary datetimes and
    schedules a single callback for the next change, so state flips at the
    exact boundary. current_window_start identifies the active window; virtual
    lights in follow mode use it as a marker for restart catch-up.
    """

    _attr_has_entity_name = True
    _attr_name = None  # the device's name
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the virtual schedule sensor."""
        self.hass = hass
        cfg = entry_settings(entry)
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = entry_device_info(entry)
        self._entry_id = entry.entry_id
        self._name: str = cfg[CONF_NAME]

        self._definition = cfg.get(CONF_SCHEDULE_DEFINITION, SCHEDULE_DEFINITION_TIME)
        self._source: str | None = cfg.get(CONF_SCHEDULE_SOURCE)
        self._invert = bool(cfg.get(CONF_SCHEDULE_INVERT, False))
        self._windows: list[dict] = cfg.get(CONF_TIME_WINDOWS, [])
        self._attr_is_on = False
        self._attr_available = self._definition != SCHEDULE_DEFINITION_BINARY_SENSOR
        self._current_window_start: datetime | str | None = None
        # A schedule period is one unbroken stretch of on. This is what the windows
        # date it from; the marker stays behind it when a time zone or location
        # change moves them under it.
        self._period_start: datetime | str | None = None
        self._next_change: datetime | None = None
        self._unsub_next_change = None
        self._helper_blocks: dict | None = None
        self._helper_reads = 0
        self._source_cycle = False
        self._cycle_issue: str | None = None
        self._windows_issue: str | None = None
        # What the source is computed from, watched for coming to include it.
        self._inputs: set[str] = set()
        self._inputs_unsub: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        """Evaluate the schedule and arm the next-change timer."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_next_change_timer)
        watch: _SourceWatch | None = self.hass.data.get(DATA_SCHEDULE_WATCH, {}).pop(
            self._entry_id, None
        )
        if watch is not None:
            watch.unsub()
        if self._definition == SCHEDULE_DEFINITION_BINARY_SENSOR:
            if (
                watch is not None
                and watch.source == self._source
                and watch.invert == self._invert
            ):
                # Unloaded with Home Assistant running: the source was read
                # all along, so a window that started meanwhile is known.
                restored_start = watch.marker if watch.is_on else None
            else:
                # An unavailable state is saved without attributes, so the marker
                # is also kept as extra data; attributes serve older saves.
                saved = await _restored_schedule_data(self)
                restored_start = (
                    _parse_datetime(saved.get("current_window_start"))
                    if same_entity(self.hass, saved.get("source_entity"), self._source)
                    and self._saved_invert_matches(saved)
                    else None
                )
            self._current_window_start = restored_start
            self._attr_is_on = restored_start is not None
            if self._source:
                self.async_on_remove(
                    async_track_state_change_event(
                        self.hass, [self._source], self._handle_source_change
                    )
                )
                self.async_on_remove(self._watch_source)
                self.async_on_remove(self._unwatch_inputs)
            self._refresh_source(
                self.hass.states.get(self._source) if self._source else None
            )
        else:
            # A saved marker is kept while its schedule period runs on, so a
            # restart inside the window does not date the window anew.
            saved = await _restored_schedule_data(self)
            restored_start = (
                _restored_marker(saved.get("current_window_start"))
                if saved.get("is_on") is True
                and saved.get("source_entity") is None
                and self._saved_invert_matches(saved)
                else None
            )
            self._attr_is_on = restored_start is not None
            self._current_window_start = restored_start
            if restored_start is not None:
                self._period_start = (
                    _restored_marker(saved.get("period_start")) or restored_start
                )
            self.async_on_remove(
                self.hass.bus.async_listen(
                    EVENT_CORE_CONFIG_UPDATE, self._handle_core_config_update
                )
            )
            self._check_windows_open()
            self._refresh()

    @callback
    def _check_windows_open(self) -> None:
        """Raise an issue while a window never opens at the home location.

        The form rejects these; one saved before it did stays off. A home
        location change can break a window, or fix one.
        """
        opens = all(window_ever_opens(self.hass, w) for w in self._windows)
        if not opens and self._windows_issue is None:
            _LOGGER.warning(
                "Schedule %s has a window that never opens at this home "
                "location: its end always comes before its start",
                self._name,
            )
            self._windows_issue = async_raise_issue(
                self.hass,
                self._entry_id,
                ISSUE_SCHEDULE_WINDOW_NEVER_OPENS,
                {"entity": self.entity_id},
            )
        elif opens and self._windows_issue is not None:
            async_clear_issue(self.hass, self._windows_issue)
            self._windows_issue = None

    def _saved_invert_matches(self, saved: dict) -> bool:
        """Return whether the saved marker was made under the current invert setting."""
        return bool(saved.get("invert", self._invert)) == self._invert

    @callback
    def _cancel_next_change_timer(self) -> None:
        if self._unsub_next_change is not None:
            self._unsub_next_change()
            self._unsub_next_change = None

    @callback
    def _handle_core_config_update(self, _event: Event) -> None:
        self._check_windows_open()
        self._refresh(moved=True)

    @callback
    def _refresh(self, _now: datetime | None = None, *, moved: bool = False) -> None:
        """Evaluate the current window state and schedule the next change.

        moved is set when the time zone or home location changed. That moves
        the windows, which is no new window to a schedule that stays on.
        """
        now = dt_util.utcnow()
        was_on = self._attr_is_on
        if moved:
            self._period_start = None
        active_start, next_change = self._evaluate(now)
        raw_is_on = active_start is not None
        self._attr_is_on = raw_is_on != self._invert
        period_start = (
            active_start
            if self._attr_is_on and not self._invert
            else self._inverted_window_start(now, was_on)
            if self._attr_is_on
            else None
        )
        if not (
            self._attr_is_on
            and was_on
            and (moved or period_start == self._period_start)
        ):
            self._current_window_start = period_start
        self._period_start = period_start
        self._next_change = next_change
        self._attr_available = True

        self._cancel_next_change_timer()
        if next_change is None:
            # No boundaries in sight (no valid windows): re-check tomorrow in
            # case sun events become resolvable again (polar day/night).
            next_change = dt_util.start_of_local_day() + timedelta(days=1)
        # Armed at the boundary itself, as an instant: wall-clock arithmetic on
        # a local time in the repeated autumn hour lands an hour early.
        self._unsub_next_change = async_track_point_in_time(
            self.hass, self._refresh, dt_util.as_utc(next_change)
        )
        self.async_write_ha_state()

    @callback
    def _handle_source_change(self, event: Event[EventStateChangedData]) -> None:
        """Mirror valid source states; an outage is not a false boundary."""
        self._refresh_source(event.data.get("new_state"))

    @callback
    def _watch_source(self) -> None:
        """Keep watching the source once this entity is removed.

        A disabled or reloading entry would otherwise come back with the
        marker it left with, over a window its source started meanwhile.
        """
        marker = self._current_window_start
        watch = _SourceWatch(
            self._source or "",
            self._invert,
            bool(self._attr_is_on),
            marker if isinstance(marker, datetime) else None,
        )

        @callback
        def _on_change(event: Event[EventStateChangedData]) -> None:
            watch.is_on, watch.marker = _value_and_marker(
                watch.is_on, watch.marker, event.data["new_state"], watch.invert
            )

        watch.unsub = async_track_state_change_event(
            self.hass, [watch.source], _on_change
        )
        self.hass.data.setdefault(DATA_SCHEDULE_WATCH, {})[self._entry_id] = watch

    @callback
    def _refresh_source(self, source: State | None) -> None:
        """Apply a source state, keeping the last known value while unavailable."""
        self._next_change = None
        if (
            source is None
            or source.state not in ("on", "off")
            or self._source_includes_self()
        ):
            self._attr_available = False
            self.async_write_ha_state()
            return

        marker = self._current_window_start
        self._attr_is_on, self._current_window_start = _value_and_marker(
            bool(self._attr_is_on),
            marker if isinstance(marker, datetime) else None,
            source,
            self._invert,
        )
        self._attr_available = True
        if source.domain == _SCHEDULE_HELPER_DOMAIN:
            self._next_change = _helper_next_change(self._helper_blocks, source)
            self.hass.async_create_task(self._async_read_helper_blocks())
        self.async_write_ha_state()

    async def _async_read_helper_blocks(self) -> None:
        """Read the Schedule helper's blocks, as they may have been edited."""
        self._helper_reads += 1
        read = self._helper_reads
        try:
            response = await self.hass.services.async_call(
                _SCHEDULE_HELPER_DOMAIN,
                "get_schedule",
                {"entity_id": self._source},
                blocking=True,
                return_response=True,
            )
        except HomeAssistantError:
            return  # gone meanwhile; it is read again once it is back
        if read != self._helper_reads:
            return
        self._helper_blocks = (response or {}).get(self._source)
        if (source := self.hass.states.get(self._source)) is None:
            return
        next_change = _helper_next_change(self._helper_blocks, source)
        if next_change != self._next_change:
            self._next_change = next_change
            self.async_write_ha_state()

    def _source_includes_self(self) -> bool:
        """Whether the source is computed from this schedule, as a group can be.

        The forms reject one, but a group can change afterwards. Mirroring it
        would feed the schedule its own state, flipping it without end or
        holding it on. What it is computed from is watched: it can come to
        include this schedule while the source itself reports nothing new.
        """
        inputs = sensor_dependencies(self.hass, [self._source])
        cyclic = self.entity_id in inputs
        inputs -= {self._source, self.entity_id}
        if inputs != self._inputs:
            self._unwatch_inputs()
            self._inputs = inputs
            if inputs:
                self._inputs_unsub = async_track_state_change_event(
                    self.hass, sorted(inputs), self._handle_input_change
                )
        if cyclic and not self._source_cycle:
            _LOGGER.warning(
                "Schedule %s is unavailable: its source %s includes the "
                "schedule itself; remove it there or pick another source",
                self.entity_id,
                self._source,
            )
            self._cycle_issue = async_raise_issue(
                self.hass,
                self._entry_id,
                ISSUE_SCHEDULE_SOURCE_CYCLE,
                {"entity": self.entity_id, "source": self._source},
            )
        elif not cyclic and self._cycle_issue is not None:
            async_clear_issue(self.hass, self._cycle_issue)
            self._cycle_issue = None
        self._source_cycle = cyclic
        return cyclic

    @callback
    def _unwatch_inputs(self) -> None:
        if self._inputs_unsub is not None:
            self._inputs_unsub()
            self._inputs_unsub = None
        self._inputs = set()

    @callback
    def _handle_input_change(self, _event: Event[EventStateChangedData]) -> None:
        """Judge the source again when what it is computed from changes."""
        was_cyclic = self._source_cycle
        if self._source_includes_self() != was_cyclic:
            self._refresh_source(self.hass.states.get(self._source))

    def _evaluate(self, now: datetime) -> tuple[datetime | None, datetime | None]:
        """Return (active window start, next boundary after now).

        Windows are resolved for the days around today, so overnight windows,
        sun offsets that push a window past the next midnight and day-to-day
        sun drift are handled correctly. Overlapping windows merge into one
        schedule period, so Follow mode never sees a new window start partway
        through it.
        """
        merged = _merged_window_intervals(self.hass, self._windows, now, _DAY_OFFSETS)
        active_start = next(
            (start for start, end in merged if start <= now < end), None
        )
        if active_start is not None:
            active_start = self._continued_marker(active_start, now) or active_start
        future = [t for interval in merged for t in interval if t > now]
        return active_start, min(future, key=lambda t: t.timestamp(), default=None)

    def _continued_marker(
        self, active_start: datetime, now: datetime
    ) -> datetime | None:
        """Return the current marker if its schedule period has run on into this window.

        Windows chained around the clock show a later merged start to each
        evaluation, and a moved marker would re-trigger Follow mode. The merged
        windows are complete only from the first trusted day, so an older
        marker is kept unless the schedule went off since then.
        """
        marker = self._period_start
        if self._invert or not self._attr_is_on or not isinstance(marker, datetime):
            return None
        known_from = dt_util.start_of_local_day(
            dt_util.as_local(now).date() + timedelta(days=_TRUSTED_DAYS[0])
        )
        if active_start.timestamp() <= max(marker.timestamp(), known_from.timestamp()):
            return marker
        return None

    def _inverted_window_start(self, now: datetime, was_on: bool) -> datetime | str:
        """Return when the current gap between configured windows began."""
        merged = _merged_window_intervals(self.hass, self._windows, now, _DAY_OFFSETS)
        ended = [end for _start, end in merged if end <= now]
        latest = max(ended, key=lambda t: t.timestamp(), default=None)
        marker = self._period_start
        # Only a later window end begins a new gap. The end that began this
        # one leaves the resolved days when no window follows (polar periods).
        if (
            was_on
            and marker is not None
            and (
                latest is None
                or (
                    isinstance(marker, datetime)
                    and latest.timestamp() <= marker.timestamp()
                )
            )
        ):
            return marker
        # With no resolvable boundaries (for example, a sun-only window during
        # polar day/night), inversion is continuously on. Use a stable marker
        # so Follow mode can apply it once without re-triggering every restart.
        return latest or _INVERTED_MARKER

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Return what a restore needs even when saved while unavailable."""
        return RestoredExtraData(
            {
                "is_on": self._attr_is_on,
                "current_window_start": _marker_text(self._current_window_start),
                "period_start": _marker_text(self._period_start),
                "source_entity": self._source,
                "invert": self._invert,
            }
        )

    @property
    def extra_state_attributes(self) -> dict:
        """Return the schedule window attributes."""
        next_change = _marker_text(self._next_change)
        return {
            "current_window_start": _marker_text(self._current_window_start),
            "next_change": next_change,
            # Deprecated name of next_change, kept for one release.
            "next_transition": next_change,
            "source_entity": self._source,
            "inverted": self._invert,
        }


# ---------------------------------------------------------------------------
# Virtual Combined Schedule Sensor
# ---------------------------------------------------------------------------

_NEG_INF = float("-inf")
# The states that each source keeps between refreshes; only the oldest are dropped.
_MAX_PASSED_THROUGH_STATES = 100
# current_window_start for a schedule period with no known start: stable, so Follow
# mode applies it only once.
_ALWAYS_ON_MARKER = "always_on"


def _kleene(require_all: bool, values: list[bool | None]) -> bool | None:
    """Combine on/off/unknown values; unknown only when it could change the answer."""
    # "Any" is decided by one input that is on, "all" by one that is off.
    decisive = not require_all
    if decisive in values:
        return decisive
    if None in values:
        return None
    return require_all


class _Timeline:
    """A value over time that is on, off or unknown (None).

    segments are (start timestamp, value) pairs in time order; the first
    starts at -inf and each value holds until the next start.
    """

    __slots__ = ("segments",)

    def __init__(self, segments: list[tuple[float, bool | None]]) -> None:
        self.segments = segments

    @classmethod
    def constant(cls, value: bool | None) -> _Timeline:
        return cls([(_NEG_INF, value)])

    @classmethod
    def from_intervals(
        cls, intervals: list[tuple[float, float]], known_from: float, known_until: float
    ) -> _Timeline:
        """Build an on/off timeline from ordered on-intervals; unknown outside."""
        segments: list[tuple[float, bool | None]] = [
            (_NEG_INF, None),
            (known_from, False),
        ]
        for raw_start, raw_end in intervals:
            start, end = max(raw_start, known_from), min(raw_end, known_until)
            if start < end:
                segments += [(start, True), (end, False)]
        segments.append((known_until, None))
        return cls(segments).normalized()

    @classmethod
    def combine(cls, require_all: bool, timelines: list[_Timeline]) -> _Timeline:
        starts = sorted({start for tl in timelines for start, _ in tl.segments})
        segments = [
            (start, _kleene(require_all, [tl.value_at(start) for tl in timelines]))
            for start in starts
        ]
        return cls(segments).normalized()

    def normalized(self) -> _Timeline:
        """Drop empty segments and boundaries where the value doesn't change."""
        segments: list[tuple[float, bool | None]] = []
        for start, value in self.segments:
            if segments and segments[-1][0] == start:
                segments.pop()
            if segments and segments[-1][1] == value:
                continue
            segments.append((start, value))
        return _Timeline(segments)

    def inverted(self) -> _Timeline:
        return _Timeline([(s, None if v is None else not v) for s, v in self.segments])

    def _index(self, ts: float) -> int:
        return bisect_right([start for start, _ in self.segments], ts) - 1

    def value_at(self, ts: float) -> bool | None:
        return self.segments[self._index(ts)][1]

    def period_start(self, ts: float) -> float:
        """Return when the value holding at ts began."""
        return self.segments[self._index(ts)][0]

    def off_between(self, start: float, end: float) -> bool:
        """Return whether the value is known to be off at any point in [start, end]."""
        ends = [s for s, _ in self.segments[1:]] + [float("inf")]
        return any(
            value is False and seg_start <= end and seg_end > start
            for (seg_start, value), seg_end in zip(self.segments, ends, strict=True)
        )

    def next_change(self, ts: float) -> float | None:
        index = self._index(ts) + 1
        return self.segments[index][0] if index < len(self.segments) else None


def _state_since(state: State) -> datetime:
    """Return when this on or off state of a binary sensor schedule began."""
    if state.state == "on":
        # The schedule restores this across restarts, unlike last_changed.
        return (
            _parse_datetime(state.attributes.get("current_window_start"))
            or state.last_changed
        )
    return state.last_changed


@dataclass
class _SourceChanges:
    """What a combined schedule saw of its sources between two refreshes.

    A refresh reads only each source's final state, so an off and on arriving
    together would leave no trace of the window that ended. passed_through
    keeps the on and off states (start, end, value) that a source passed through,
    in order, when it changed more than once.
    """

    changed: set[str] = field(default_factory=set)
    passed_through: dict[str, deque[tuple[float, float, bool]]] = field(
        default_factory=dict
    )
    unsub: CALLBACK_TYPE = lambda: None

    @callback
    def note(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if entity_id not in self.changed:
            self.changed.add(entity_id)
            self.passed_through.pop(entity_id, None)
            return
        old = event.data["old_state"]
        if old is None or old.state not in ("on", "off"):
            return
        # Bounded for a schedule left unloaded while a source keeps changing.
        states = self.passed_through.setdefault(
            entity_id, deque(maxlen=_MAX_PASSED_THROUGH_STATES)
        )
        states.append(
            (
                _state_since(old).timestamp(),
                event.time_fired.timestamp(),
                old.state == "on",
            )
        )


@dataclass
class _ScheduleNode:
    """One schedule in an expanded combined schedule."""

    kind: str  # "time", "source", "combined" or "unknown"
    entity_id: str | None = None
    windows: list[dict] = field(default_factory=list)
    invert: bool = False
    require_all: bool = False
    children: list[_ScheduleNode] = field(default_factory=list)


class _ScheduleTree:
    """Expands a combined schedule down to its Virtual Schedule Sensors.

    Time-window schedules are read from their entry settings and binary sensor
    schedules from their state, so the result never depends on another
    combined schedule's state or on the order in which entities start up.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.settings: dict[str, dict] = {}
        self.disabled: dict[str, ConfigEntryDisabler | None] = {}
        # Each input entity, and whether its registry entry is disabled (None: none).
        self.entities: dict[str, bool | None] = {}
        self.source_entities: set[str] = set()
        self.virtual_schedule_sensors: set[str] = set()
        # An input reached by several routes is one shared node, evaluated once.
        self.nodes: dict[str, _ScheduleNode] = {}
        # Inputs that led back into the chain being expanded.
        self.cycles: set[str] = set()

    def combined(
        self,
        entry_id: str,
        cfg: dict,
        path: frozenset[str] = frozenset(),
    ) -> _ScheduleNode:
        path = path | {entry_id}
        self.settings[entry_id] = cfg
        return _ScheduleNode(
            "combined",
            invert=bool(cfg.get(CONF_SCHEDULE_INVERT, False)),
            require_all=cfg.get(CONF_SCHEDULE_OPERATOR, DEFAULT_SCHEDULE_OPERATOR)
            == SCHEDULE_OPERATOR_ALL,
            children=[
                child
                for entity_id in cfg.get(CONF_SCHEDULE_INPUTS, [])
                # An input left with no schedules counts as deleted too.
                if (child := self._expand(entity_id, path)).kind != "combined"
                or child.children
            ],
        )

    def _expand(self, entity_id: str, path: frozenset[str]) -> _ScheduleNode:
        if (node := self.nodes.get(entity_id)) is None:
            node = self._new_node(entity_id, path)
            if node is None:
                return _ScheduleNode("unknown")
            self.nodes[entity_id] = node
        return node

    def _new_node(self, entity_id: str, path: frozenset[str]) -> _ScheduleNode | None:
        """Expand an input not reached before; None for a reference cycle into path."""
        reg_entry = er.async_get(self.hass).async_get(entity_id)
        entry = (
            self.hass.config_entries.async_get_entry(reg_entry.config_entry_id)
            if reg_entry is not None and reg_entry.config_entry_id is not None
            else None
        )
        if reg_entry is None:
            # Deleted from the registry; its entry may yet create it again.
            self.entities[entity_id] = None
            return _ScheduleNode("unknown")
        if entry is None or entry.domain != DOMAIN:
            return _ScheduleNode("unknown")
        cfg = entry_settings(entry)
        entity_type = cfg[CONF_ENTITY_TYPE]
        if entry.entry_id in path:
            # The config and options flows reject reference cycles; this guards
            # hand-edited or concurrently saved entry settings against infinite
            # expansion. Not an input to track: the root's own updates already
            # reload it.
            _LOGGER.warning(
                "Combined schedule %s includes itself; treating it as unknown",
                entity_id,
            )
            self.cycles.add(entity_id)
            return None
        self.settings.setdefault(entry.entry_id, cfg)
        self.disabled[entry.entry_id] = entry.disabled_by
        self.entities[entity_id] = reg_entry.disabled
        if entry.disabled_by is not None or reg_entry.disabled:
            return _ScheduleNode("unknown")
        if entity_type == ENTITY_TYPE_COMBINED_SCHEDULE:
            return self.combined(entry.entry_id, cfg, path)
        if entity_type != ENTITY_TYPE_SCHEDULE:
            return _ScheduleNode("unknown")
        self.virtual_schedule_sensors.add(entity_id)
        definition = cfg.get(CONF_SCHEDULE_DEFINITION, SCHEDULE_DEFINITION_TIME)
        if definition == SCHEDULE_DEFINITION_BINARY_SENSOR:
            # Its state already applies its own invert and outage handling.
            self.source_entities.add(entity_id)
            return _ScheduleNode("source", entity_id=entity_id)
        return _ScheduleNode(
            "time",
            windows=cfg.get(CONF_TIME_WINDOWS, []),
            invert=bool(cfg.get(CONF_SCHEDULE_INVERT, False)),
        )


class VirtualCombinedScheduleSensor(BinarySensorEntity, EntityIdFollowingRestoreEntity):
    """Binary sensor combining MoLight schedules with any/all logic.

    The result is unknown (unavailable) only when an unavailable input could
    change it. current_window_start is the start of the combined schedule period,
    so overlapping or back-to-back inputs read as one window to Follow mode.
    """

    _attr_has_entity_name = True
    _attr_name = None  # the device's name
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the virtual combined schedule sensor."""
        self.hass = hass
        self._cfg = entry_settings(entry)
        self._entry_id = entry.entry_id
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = entry_device_info(entry)
        self._attr_is_on = False
        self._root = _ScheduleNode("combined")
        self._virtual_schedule_sensors: list[str] = []
        self._input_settings: dict[str, dict] = {}
        self._input_disabled: dict[str, ConfigEntryDisabler | None] = {}
        self._input_entities: dict[str, bool | None] = {}
        self._reload_scheduled = False
        self._current_window_start: str | None = None
        # As in VirtualScheduleSensor: where the inputs date the schedule period from.
        self._period_start: str | None = None
        self._windows_moved = False
        self._next_change: datetime | None = None
        self._restored = False
        self._startup_done = True
        self._unsub_next_change: CALLBACK_TYPE | None = None
        self._unsub_started: CALLBACK_TYPE | None = None
        self._refresh_handle: asyncio.Handle | None = None
        self._seen = _SourceChanges()

    async def async_added_to_hass(self) -> None:
        """Expand the inputs, restore state and start tracking."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_timers)

        tree = _ScheduleTree(self.hass)
        self._root = tree.combined(self._entry_id, self._cfg)
        self._virtual_schedule_sensors = sorted(tree.virtual_schedule_sensors)
        self._input_settings = {
            entry_id: cfg
            for entry_id, cfg in tree.settings.items()
            if entry_id != self._entry_id
        }
        self._input_disabled = tree.disabled
        self._input_entities = tree.entities
        for entity_id in sorted(tree.cycles):
            async_raise_issue(
                self.hass,
                self._entry_id,
                ISSUE_COMBINED_SCHEDULE_CYCLE,
                {"entity": self.entity_id, "cycle": entity_id},
                about=entity_id,
            )

        # An unavailable state is saved without attributes or on/off value,
        # so both are also kept as extra data; the state serves older saves.
        saved = await _restored_schedule_data(self)
        if isinstance(saved.get("is_on"), bool):
            self._restored = True
            self._attr_is_on = saved["is_on"]
            marker = saved.get("current_window_start")
            if self._attr_is_on and isinstance(marker, str):
                self._current_window_start = marker
                period = saved.get("period_start")
                self._period_start = period if isinstance(period, str) else marker

        # Unloaded with Home Assistant running: what the sources did meanwhile
        # counts as changes that arrived together.
        watch: _SourceChanges | None = self.hass.data.get(DATA_SCHEDULE_WATCH, {}).pop(
            self._entry_id, None
        )
        if watch is not None:
            watch.unsub()
            self._seen.passed_through = watch.passed_through
        if tree.source_entities:
            sources = sorted(tree.source_entities)
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, sources, self._handle_input_change
                )
            )
            self.async_on_remove(partial(self._watch_sources, sources))
        # Inputs come from entry settings, so any edit beneath must rebuild this.
        # Not an update listener on the input: HA can skip it while that entry reloads.
        if self._input_disabled:
            self.async_on_remove(
                async_dispatcher_connect(
                    self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._handle_entry_change
                )
            )
        # Disabling an input's entity leaves its entry enabled.
        if registered := [e for e, d in self._input_entities.items() if d is not None]:
            self.async_on_remove(
                async_track_entity_registry_updated_event(
                    self.hass, sorted(registered), self._handle_registry_change
                )
            )
        # One with no registry entry may be created again, or another entity
        # may have its entity ID changed to this one.
        if None in self._input_entities.values():
            self.async_on_remove(
                self.hass.bus.async_listen(
                    er.EVENT_ENTITY_REGISTRY_UPDATED,
                    self._handle_registry_change,
                    event_filter=self._is_unregistered_input,
                )
            )

        self.async_on_remove(
            self.hass.bus.async_listen(
                EVENT_CORE_CONFIG_UPDATE, self._handle_core_config_update
            )
        )

        if self.hass.state is not CoreState.running:
            self._startup_done = False
            self._unsub_started = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._on_startup_done
            )
        self._refresh()

    @callback
    def _watch_sources(self, sources: list[str]) -> None:
        """Keep noting the sources' changes once this entity is removed."""
        watch = _SourceChanges(changed=set(sources))
        watch.unsub = async_track_state_change_event(self.hass, sources, watch.note)
        self.hass.data.setdefault(DATA_SCHEDULE_WATCH, {})[self._entry_id] = watch

    @callback
    def _handle_core_config_update(self, _event: Event) -> None:
        # A new time zone or home location moves every time window.
        self._windows_moved = True
        self._refresh()

    async def async_will_remove_from_hass(self) -> None:
        """Drop the startup listener if HA has not finished starting yet."""
        await super().async_will_remove_from_hass()
        if self._unsub_started is not None:
            self._unsub_started()
            self._unsub_started = None

    @callback
    def _on_startup_done(self, _event: Event) -> None:
        # A fired one-time listener is already gone; drop our reference so
        # removal doesn't try to unsubscribe it again.
        self._unsub_started = None
        self._startup_done = True
        self._refresh()

    @callback
    def _handle_entry_change(
        self, change: ConfigEntryChange, entry: ConfigEntry
    ) -> None:
        # UPDATED also fires as an entry loads and unloads; only a changed
        # entry settings or disabled flag need a rebuild.
        if (
            change is ConfigEntryChange.UPDATED
            and not self._reload_scheduled
            and entry.entry_id in self._input_disabled
            and (
                entry.disabled_by != self._input_disabled[entry.entry_id]
                or entry_settings(entry) != self._input_settings[entry.entry_id]
            )
        ):
            self._reload_scheduled = True
            self.hass.config_entries.async_schedule_reload(self._entry_id)

    @callback
    def _is_unregistered_input(self, data: er.EventEntityRegistryUpdatedData) -> bool:
        return self._input_entities.get(data["entity_id"], False) is None

    @callback
    def _handle_registry_change(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        entity_id = event.data["entity_id"]
        reg_entry = er.async_get(self.hass).async_get(entity_id)
        disabled = reg_entry is not None and reg_entry.disabled
        expanded = self._input_entities.get(entity_id, disabled)
        if expanded is None and reg_entry is None:
            return
        if not self._reload_scheduled and disabled != expanded:
            self._reload_scheduled = True
            self.hass.config_entries.async_schedule_reload(self._entry_id)

    @callback
    def _cancel_timers(self) -> None:
        if self._unsub_next_change is not None:
            self._unsub_next_change()
            self._unsub_next_change = None
        if self._refresh_handle is not None:
            self._refresh_handle.cancel()
            self._refresh_handle = None

    @callback
    def _handle_input_change(self, event: Event[EventStateChangedData]) -> None:
        # Deferred to the next loop pass so inputs changing together (two
        # schedules mirroring one sensor) are evaluated once, never half-updated.
        self._seen.note(event)
        if self._refresh_handle is None:
            self._refresh_handle = self.hass.loop.call_soon(self._deferred_refresh)

    @callback
    def _deferred_refresh(self) -> None:
        self._refresh_handle = None
        self._seen.changed.clear()
        self._refresh()

    def _timeline(
        self,
        node: _ScheduleNode,
        now: datetime,
        known: tuple[float, float],
        cache: dict[int, _Timeline],
    ) -> _Timeline:
        """Return a node's timeline, worked out once per refresh however shared."""
        if (timeline := cache.get(id(node))) is None:
            timeline = cache[id(node)] = self._evaluate(node, now, known, cache)
        return timeline

    def _evaluate(
        self,
        node: _ScheduleNode,
        now: datetime,
        known: tuple[float, float],
        cache: dict[int, _Timeline],
    ) -> _Timeline:
        if node.kind == "time":
            merged = _merged_window_intervals(
                self.hass, node.windows, now, _DAY_OFFSETS
            )
            timeline = _Timeline.from_intervals(
                [(start.timestamp(), end.timestamp()) for start, end in merged], *known
            )
        elif node.kind == "source":
            return self._source_timeline(node.entity_id)
        elif node.kind == "combined":
            if not node.children:
                # Inverted too: deleting the last input must not turn it on for good.
                return _Timeline.constant(False)
            timeline = _Timeline.combine(
                node.require_all,
                [self._timeline(child, now, known, cache) for child in node.children],
            )
        else:
            return _Timeline.constant(None)
        return timeline.inverted() if node.invert else timeline

    def _source_timeline(self, entity_id: str | None) -> _Timeline:
        """Return a binary sensor schedule's value since its last change."""
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state not in ("on", "off"):
            return _Timeline.constant(None)
        since = _state_since(state).timestamp()
        segments: list[tuple[float, bool | None]] = [(since, state.state == "on")]
        for start, end, value in reversed(
            self._seen.passed_through.get(entity_id or "", ())
        ):
            following = segments[-1][0]
            # Each state came before the next, even when it was written
            # late and is dated after the start that the next takes from its source.
            segments += [
                (min(end, following), None),
                (min(start, math.nextafter(following, _NEG_INF)), value),
            ]
        return _Timeline([(_NEG_INF, None), *reversed(segments)]).normalized()

    @callback
    def _refresh(self, _now: datetime | None = None) -> None:
        """Evaluate the expanded schedules and arm the next-change timer."""
        now = dt_util.utcnow()
        ts = now.timestamp()
        today = dt_util.as_local(now).date()
        known_from, known_until = (
            dt_util.start_of_local_day(today + timedelta(days=days)).timestamp()
            for days in _TRUSTED_DAYS
        )
        timeline = self._timeline(self._root, now, (known_from, known_until), {})
        value = timeline.value_at(ts)

        if value is None:
            # Keep the last known value and marker so a recovery reads as
            # unchanged; while HA starts, hold the restored state as inputs may
            # not have reported yet.
            self._attr_available = not self._startup_done and self._restored
        else:
            self._attr_available = True
            # Windows that moved are no new window to a schedule period that stays on.
            moved, self._windows_moved = self._windows_moved, False
            keep_marker = moved and self._attr_is_on and self._current_window_start
            if value and (moved or not self._continues_period(timeline, ts)):
                start = timeline.period_start(ts)
                self._period_start = (
                    _ALWAYS_ON_MARKER
                    if start == _NEG_INF
                    else dt_util.as_local(
                        datetime.fromtimestamp(start, UTC)
                    ).isoformat()
                )
                if not keep_marker:
                    self._current_window_start = self._period_start
            elif not value:
                self._current_window_start = None
                self._period_start = None
            self._attr_is_on = value

        change = timeline.next_change(ts)
        self._next_change = (
            dt_util.as_local(datetime.fromtimestamp(change, UTC))
            if change is not None and change < known_until
            else None
        )

        if self._unsub_next_change is not None:
            self._unsub_next_change()
        # With no change in sight, re-check tomorrow as sun times drift.
        wake = self._next_change or (dt_util.start_of_local_day() + timedelta(days=1))
        self._unsub_next_change = async_track_point_in_time(
            self.hass, self._refresh, dt_util.as_utc(wake)
        )
        self.async_write_ha_state()

    def _continues_period(self, timeline: _Timeline, ts: float) -> bool:
        """Return whether the marked schedule period may still be under way.

        Only a known off since the marker ends it. Inputs' history is partly
        unknown (a binary sensor schedule's value before its last change, anything
        before a restart), and a moved marker would re-trigger Follow mode.
        """
        marker = self._period_start
        if not (self._attr_is_on and marker):
            return False
        if marker == _ALWAYS_ON_MARKER:
            start = _NEG_INF
        elif parsed := _parse_datetime(marker):
            start = parsed.timestamp()
        else:
            return False
        return not timeline.off_between(start, ts)

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        """Return what a restore needs even when saved while unavailable."""
        return RestoredExtraData(
            {
                "is_on": self._attr_is_on,
                "current_window_start": self._current_window_start,
                "period_start": self._period_start,
            }
        )

    @property
    def extra_state_attributes(self) -> dict:
        """Return the combined schedule attributes."""
        next_change = self._next_change.isoformat() if self._next_change else None
        return {
            "current_window_start": self._current_window_start,
            "next_change": next_change,
            # Deprecated name of next_change, kept for one release.
            "next_transition": next_change,
            "operator": self._cfg.get(
                CONF_SCHEDULE_OPERATOR, DEFAULT_SCHEDULE_OPERATOR
            ),
            "inverted": bool(self._cfg.get(CONF_SCHEDULE_INVERT, False)),
            "resolved_schedules": self._virtual_schedule_sensors,
        }
