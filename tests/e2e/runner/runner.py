"""Black-box end-to-end runner for a live Home Assistant instance."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib import error, parse, request

HA_URL = os.environ.get(
    "MOLIGHT_E2E_HA_URL", "http://homeassistant.e2e.invalid:8123"
).rstrip("/")
CLIENT_ID = "http://homeassistant:8123/"
USERNAME = "molight-e2e"
PASSWORD = "molight-e2e-only"
REQUEST_TIMEOUT = 10
WAIT_TIMEOUT = 90

RAW_LIGHT = "light.e2e_main"
RAW_TIMER_LIGHT = "light.e2e_timer_target"
RAW_COLOR_TEMP = "light.e2e_color_temp"
RAW_MULTI_ON_OFF = "light.e2e_multi_on_off"
RAW_MULTI_DIMMER = "light.e2e_multi_dimmer"
RAW_MULTI_RGB = "light.e2e_multi_rgb"
RAW_MOTION = "binary_sensor.e2e_motion"
RAW_REMOVAL_MOTION = "binary_sensor.e2e_removal_motion"
RAW_DOOR = "binary_sensor.e2e_door"
RAW_ILLUMINANCE = "sensor.e2e_illuminance"
RAW_SCHEDULE = "binary_sensor.e2e_raw_schedule"
EVENT_BUTTON = "event.e2e_button"
EVENT_MATTER = "event.e2e_button_matter"
EVENT_Z2M = "event.e2e_button_z2m"
EVENT_CASETA = "event.e2e_button_caseta"
EVENT_HUE = "event.e2e_button_hue"
EVENT_STANDARD = "event.e2e_button_standard"
TURN_ON_SELECT = "select.e2e_turn_on_selection"
PLAYLIST_SELECT = "select.e2e_turn_on_playlist"
SOURCE_SELECT = "select.e2e_source_mode"
VIRTUAL_OCCUPANCY = "binary_sensor.e2e_occupancy"
RAW_TIMER_MOTION = "binary_sensor.e2e_raw_occupancy"
VIRTUAL_TIMER_OCCUPANCY = "binary_sensor.e2e_timer_occupancy"
VIRTUAL_ILLUMINANCE = "binary_sensor.e2e_illuminance"
COLD_ILLUMINANCE = "binary_sensor.e2e_cold_illuminance"
VIRTUAL_SCHEDULE = "binary_sensor.e2e_schedule"
INVERTED_SCHEDULE = "binary_sensor.e2e_inverted_schedule"
END_SCHEDULE = "binary_sensor.e2e_end_schedule"
SCHEDULE_END_ACTION_LIGHT = "light.e2e_end_action"
GATE_MODE_LIGHT = "light.e2e_gate_mode"
TRIGGER_OCCUPANCY = "binary_sensor.e2e_trigger_occupancy"
COMBINED_OCCUPANCY = "binary_sensor.e2e_combined"
MAINTAIN_LIGHT = "light.e2e_maintain"
GRACE_OCCUPANCY = "binary_sensor.e2e_grace_occupancy"
GRACE_LIGHT = "light.e2e_grace"
HOLD_LIGHT = "light.e2e_hold"
LATE_OCCUPANCY = "binary_sensor.e2e_late_occupancy"
LATE_LIGHT = "light.e2e_late"
EFFECT_LIGHT = "light.e2e_effect"
AUTO_COLOR_LIGHT = "light.e2e_auto_color"
DUSK_LIGHT = "light.e2e_dusk"
FAULTY_LIGHT = "light.e2e_faulty"
FOLLOW_SCHEDULE = "binary_sensor.e2e_follow_schedule"
FOLLOW_LIGHT = "light.e2e_follow"
CYCLE_SCHEDULE = "binary_sensor.e2e_cycle_schedule"
CYCLE_LIGHT = "light.e2e_cycle"
END_HOLD_LIGHT = "light.e2e_end_hold"
END_STANDBY_LIGHT = "light.e2e_end_standby"
END_HOLD_SWITCH = "switch.e2e_end_hold_auto_off"
END_SWITCH_LIGHT = "light.e2e_end_switch"
END_ILLUMINANCE = "binary_sensor.e2e_end_illuminance"
END_RESTART_SCHEDULE = "binary_sensor.e2e_end_restart_schedule"
END_RESTART_LIGHT = "light.e2e_end_restart"
END_LATE_LIGHT = "light.e2e_end_late"
END_FOLLOW_LATE_LIGHT = "light.e2e_end_follow_late"
TIME_WINDOW_SCHEDULE = "binary_sensor.e2e_time_window"
PHYSICAL_BRIGHTNESS_LIGHT = "light.e2e_physical_brightness"
OWN_SYSTEM_LIGHT = "light.e2e_own_system"
RESTART_EFFECT_LIGHT = "light.e2e_restart_effect"
RESTART_EFFECT_LATE_LIGHT = "light.e2e_restart_effect_late"
HOLD_RULES_LIGHT = "light.e2e_hold_rules"
HOLD_ILLUMINANCE = "binary_sensor.e2e_hold_illuminance"
HOLD_WARN_LIGHT = "light.e2e_hold_warn"
HOLD_BOOT_LIGHT = "light.e2e_hold_boot"
MAINTAIN_MANUAL_LIGHT = "light.e2e_maintain_manual"
GRACE_TRIGGER = "binary_sensor.e2e_grace_trigger"
GRACE_MAINTAIN = "binary_sensor.e2e_grace_maintain"
GRACE_BOTH_LIGHT = "light.e2e_grace_both"
MAINTAIN_BOOT_LIGHT = "light.e2e_maintain_boot"
DOOR_GATE_LIGHT = "light.e2e_door_gate"
DOOR_BOOT_LIGHT = "light.e2e_door_boot"
TRIGGER_LIGHT = "light.e2e_triggers"
REF_SCHEDULE = "binary_sensor.e2e_ref_schedule"
REF_ILLUMINANCE = "binary_sensor.e2e_ref_illuminance"
REF_SCHEDULED_LIGHT = "light.e2e_ref_scheduled"
REF_LIGHT = "light.e2e_ref_light"
MANUAL_LIGHT = "light.e2e_manual"
MANUAL_ILLUMINANCE = "binary_sensor.e2e_manual_illuminance"
OPT_OCCUPANCY = "binary_sensor.e2e_opt_occupancy"
OPT_COMBINED = "binary_sensor.e2e_opt_combined"
OPT_ILLUMINANCE = "binary_sensor.e2e_opt_illuminance"
OPT_SCHEDULE = "binary_sensor.e2e_opt_schedule"
NEST_INNER = "binary_sensor.e2e_nest_inner"
NEST_OUTER = "binary_sensor.e2e_nest_outer"
COMBINED_BOOT = "binary_sensor.e2e_combined_boot"
COMBINED_BOOT_TRIGGER = "binary_sensor.e2e_combined_boot_trigger"
COMBO_A = "binary_sensor.e2e_combo_a"
COMBO_B = "binary_sensor.e2e_combo_b"
COMBO_ANY = "binary_sensor.e2e_combo_any"
COMBO_ALL = "binary_sensor.e2e_combo_all"
COMBO_NOT = "binary_sensor.e2e_combo_not"
COMBO_NESTED = "binary_sensor.e2e_combo_nested"
COMBO_GATE_LIGHT = "light.e2e_combo_gate"
COMBO_WINDOW = "binary_sensor.e2e_combo_window"
COMBO_WINDOW_ANY = "binary_sensor.e2e_combo_window_any"
COMBO_BOOT_SOURCE = "binary_sensor.e2e_combo_boot_source"
COMBO_BOOT_WINDOW = "binary_sensor.e2e_combo_boot_window"
COMBO_BOOT = "binary_sensor.e2e_combo_boot"
COMBO_BOOT_LIGHT = "light.e2e_combo_boot_light"
COLOR_TEMP_LIGHT = "light.e2e_color_temp_virtual"
COLOR_TEMP_MIX_LIGHT = "light.e2e_color_temp_mix"
COLOR_TEMP_REMOTE_LAST_ACTION = "sensor.e2e_color_temperature_remote_last_action"
EVENT_TYPES_LIGHT = "light.e2e_event_types"
EVENT_TYPES_REMOTE_LAST_ACTION = "sensor.e2e_event_types_remote_last_action"
DUSK_ILLUMINANCE = "binary_sensor.e2e_dusk_illuminance"
VIRTUAL_LIGHT = "light.e2e_scheduled"
VIRTUAL_TIMER_LIGHT = "light.e2e_timer"
VIRTUAL_MULTI_LIGHT = "light.e2e_multi"
PHYSICAL_LIGHT = "light.e2e_physical"
VIRTUAL_AUTO_OFF_LIGHT = "light.e2e_auto_off"
AUTO_OFF_SWITCH = "switch.e2e_auto_off_auto_off"
AUTO_OFF_EVENTS = "event.e2e_auto_off_events"
VIRTUAL_RESTART_WARNING_LIGHT = "light.e2e_restart_warning"
RESTART_WARNING_SWITCH = "switch.e2e_restart_warning_auto_off"
ENTITY_ID_CHANGE_OCCUPANCY = "binary_sensor.e2e_rn_occupancy"
ENTITY_ID_CHANGE_PRESENCE = "binary_sensor.e2e_rn_presence"
ENTITY_ID_CHANGE_MOTION = "binary_sensor.e2e_rn_motion"
ENTITY_ID_CHANGE_BULB = "light.e2e_rn_bulb"
ENTITY_ID_CHANGE_LIGHT = "light.e2e_rn"
ENTITY_ID_CHANGE_SWITCH = "switch.e2e_rn_auto_off"
ENTITY_ID_CHANGE_HOLD = "switch.e2e_rn_hold"
SOURCE_ILLUMINANCE = "binary_sensor.e2e_src_illuminance"
REMOVAL_OCCUPANCY = "binary_sensor.e2e_removed_occupancy"
REMOVAL_LIGHT = "light.e2e_removal_light"
REMOTE_LAST_ACTION = "sensor.e2e_remote_last_action"
PRESET_REMOTE_LAST_ACTION = "sensor.e2e_preset_remote_last_action"
PARK_LIGHT = "light.e2e_park"
LISTED_LIGHT = "light.e2e_listed"
PRESET_LIGHT = "light.e2e_preset_user"
SETTINGS_PRESET_SELECT = "select.e2e_preset_user_settings_preset"
PARK_SCHEDULE = "binary_sensor.e2e_park_schedule"
PARK_SCHEDULED_LIGHT = "light.e2e_park_scheduled"
FADE_LIGHT = "light.e2e_fade"
FADE_SCHEDULE = "binary_sensor.e2e_fade_schedule"
FADE_SCHEDULED_LIGHT = "light.e2e_fade_scheduled"
ACTIVE_SETTINGS_OUTSIDE = "outside_schedule"
ACTIVE_SETTINGS_INSIDE = "inside_schedule"

FIXTURES_SNAPSHOT = Path("/ha-config/e2e-fixtures-snapshot.json")
AUTO_OFF_SNAPSHOT = Path("/ha-config/e2e-auto-off-snapshot.json")
RESTART_WARNING_SNAPSHOT = Path("/ha-config/e2e-restart-warning-snapshot.json")
FALSE_DETECTION_SNAPSHOT = Path("/ha-config/e2e-false-detection-snapshot.json")
LATE_SOURCE_SNAPSHOT = Path("/ha-config/e2e-late-source-snapshot.json")
FOLLOW_RESTART_SNAPSHOT = Path("/ha-config/e2e-follow-restart-snapshot.json")
END_RESTART_SNAPSHOT = Path("/ha-config/e2e-end-restart-snapshot.json")
DOWNTIME_SNAPSHOT = Path("/ha-config/e2e-downtime-snapshot.json")
RESTART_EFFECT_SNAPSHOT = Path("/ha-config/e2e-restart-effect-snapshot.json")
HOLD_RESTART_SNAPSHOT = Path("/ha-config/e2e-hold-restart-snapshot.json")
MAINTAIN_RESTART_SNAPSHOT = Path("/ha-config/e2e-maintain-restart-snapshot.json")
DOOR_RESTART_SNAPSHOT = Path("/ha-config/e2e-door-restart-snapshot.json")
COMBINED_RESTART_SNAPSHOT = Path("/ha-config/e2e-combined-restart-snapshot.json")
COMBINED_SCHEDULE_RESTART_SNAPSHOT = Path(
    "/ha-config/e2e-combined-schedule-restart-snapshot.json"
)
CONFIG_ENTRIES_STORAGE = Path("/ha-config/.storage/core.config_entries")

EMPTY_LIGHT_SECTIONS = {"sensors": {}, "behavior": {}, "warning": {}}
# A Virtual Scheduled Light's inside-schedule form adds the standby section.
EMPTY_INSIDE_LIGHT_SECTIONS = {**EMPTY_LIGHT_SECTIONS, "standby": {}}


def pct(percent: int) -> int:
    """Convert a MoLight percent setting to the 0-255 brightness it sends."""
    return round(percent * 255 / 100)


LIGHT_ENTRY_KEYS = (
    "name",
    "lights",
    "schedule_sensor",
    "schedule_mode",
    "schedule_end_action",
    "entity_id",
)
# Inputs that conversion to scheduled strips from the outside settings.
CONVERSION_INPUT_KEYS = (
    "occupancy_sensor",
    "maintain_occupancy_sensor",
    "illuminance_sensor",
    "door_sensor",
    "turn_on_triggers",
)
EMPTY_REMOTE_SECTIONS = {
    "turn_on": {},
    "turn_on_values": {},
    "turn_off": {},
    "toggle": {},
    "brightness_up": {},
    "brightness_down": {},
    "preset_1": {},
    "preset_2": {},
}


class ApiError(RuntimeError):
    """Describe a failed Home Assistant API request."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


# What a request can raise: an HTTP error status, or a connection refused,
# dropped or timed out while Home Assistant restarts.
REQUEST_ERRORS = (ApiError, OSError, HTTPException)


def poll_tolerates(err: Exception, *, missing_ok: bool) -> bool:
    """Whether a polling loop should ride out this request error."""
    if not isinstance(err, ApiError):
        return True  # connection refused, dropped or timed out while HA restarts
    if err.status is not None and err.status >= 500:
        return True
    return missing_ok and err.status == 404


class HomeAssistantClient:
    """Small standard-library client for HA REST and config-flow APIs."""

    def __init__(self) -> None:
        """Initialize an unauthenticated client."""
        self.token: str | None = None

    def request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        *,
        form: bool = False,
    ) -> Any:
        """Make one JSON or form request and decode its response."""
        headers = {"Accept": "application/json"}
        body = None
        if data is not None:
            if form:
                body = parse.urlencode(data).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                body = json.dumps(data).encode()
                headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = request.Request(
            f"{HA_URL}{path}", data=body, headers=headers, method=method
        )
        try:
            with request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
                payload = response.read()
        except error.HTTPError as err:
            detail = err.read().decode(errors="replace")
            raise ApiError(
                f"{method} {path} returned {err.code}: {detail}", err.code
            ) from err
        if not payload:
            return None
        return json.loads(payload)

    def wait_ready(self, timeout: float = WAIT_TIMEOUT) -> None:
        """Wait until Home Assistant's HTTP API is serving requests."""
        deadline = time.monotonic() + timeout
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                self.request("GET", "/api/onboarding")
                return
            except REQUEST_ERRORS as err:
                last_error = err
                time.sleep(0.5)
        raise TimeoutError(f"Home Assistant did not become ready: {last_error}")

    def wait_started(self, timeout: float = WAIT_TIMEOUT) -> None:
        """Wait until Home Assistant has finished starting.

        The API already answers while it starts, when a virtual light still
        reports its restored state and a real light may not exist yet.
        """
        deadline = time.monotonic() + timeout
        last: Any = None
        while time.monotonic() < deadline:
            try:
                last = self.request("GET", "/api/config").get("state")
                if last == "RUNNING":
                    return
            except REQUEST_ERRORS as err:
                if not poll_tolerates(err, missing_ok=False):
                    raise
                last = err
            time.sleep(0.2)
        raise TimeoutError(f"Home Assistant did not finish starting: {last}")

    def answer(self) -> str | None:
        """How the HTTP API answered, or None when nothing is listening."""
        try:
            payload = self.request("GET", "/api/onboarding")
        except ApiError as err:
            return str(err)[:300]
        except (OSError, HTTPException):
            return None
        return f"200 {payload!r}"[:300]

    def start_marker(self) -> str:
        """Return a value that changes whenever Home Assistant core starts."""
        # zone.home is written fresh at startup, so its last_changed is the start time.
        return self.state("zone.home")["last_changed"]

    def restart_core(self) -> None:
        """Restart core and wait until it has finished starting again."""
        marker = self.start_marker()
        self.call_service("homeassistant", "restart", {})
        self.wait_state(
            "zone.home",
            lambda state: state["last_changed"] != marker,
            "started again after the core restart",
            timeout=WAIT_TIMEOUT,
        )
        self.wait_started()

    def authenticate(self) -> None:
        """Create the isolated owner or log back in, once startup has finished."""
        onboarding = self.request("GET", "/api/onboarding")
        user_done = next(item["done"] for item in onboarding if item["step"] == "user")
        if not user_done:
            result = self.request(
                "POST",
                "/api/onboarding/users",
                {
                    "name": "MoLight E2E",
                    "username": USERNAME,
                    "password": PASSWORD,
                    "client_id": CLIENT_ID,
                    "language": "en",
                },
            )
            code = result["auth_code"]
        else:
            flow = self.request(
                "POST",
                "/auth/login_flow",
                {
                    "client_id": CLIENT_ID,
                    "handler": ["homeassistant", None],
                    "redirect_uri": CLIENT_ID,
                },
            )
            result = self.request(
                "POST",
                f"/auth/login_flow/{flow['flow_id']}",
                {
                    "client_id": CLIENT_ID,
                    "username": USERNAME,
                    "password": PASSWORD,
                },
            )
            if result.get("type") != "create_entry":
                raise AssertionError(f"Authentication flow did not finish: {result}")
            code = result["result"]
        token = self.request(
            "POST",
            "/auth/token",
            {
                "client_id": CLIENT_ID,
                "grant_type": "authorization_code",
                "code": code,
            },
            form=True,
        )
        self.token = token["access_token"]
        self.wait_started()

    def finish_onboarding(self) -> None:
        """Complete non-user onboarding steps for browser-driven scenarios."""
        onboarding = {
            item["step"]: item["done"]
            for item in self.request("GET", "/api/onboarding")
        }
        if not onboarding.get("core_config", False):
            self.request("POST", "/api/onboarding/core_config", {})
        if not onboarding.get("integration", False):
            self.request(
                "POST",
                "/api/onboarding/integration",
                {"client_id": CLIENT_ID, "redirect_uri": CLIENT_ID},
            )
        if not onboarding.get("analytics", False):
            self.request("POST", "/api/onboarding/analytics", {})

    def state(self, entity_id: str) -> dict[str, Any]:
        """Return one entity's current state object."""
        return self.request("GET", f"/api/states/{entity_id}")

    def device_ids(self, *entity_ids: str) -> list[str | None]:
        """Return the ID of each entity's device, or None for one without a device."""
        ids = ", ".join(f"device_id('{entity_id}')" for entity_id in entity_ids)
        template = f"{{{{ [{ids}] | to_json }}}}"
        return self.request("POST", "/api/template", {"template": template})

    def wait_state(
        self,
        entity_id: str,
        predicate: Callable[[dict[str, Any]], bool],
        description: str,
        timeout: float = 20,
    ) -> dict[str, Any]:
        """Poll an entity until a semantic assertion becomes true."""
        deadline = time.monotonic() + timeout
        last: dict[str, Any] | None = None
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                last = self.state(entity_id)
                if predicate(last):
                    return last
            except REQUEST_ERRORS as err:
                if not poll_tolerates(err, missing_ok=True):
                    raise
                last_error = err
            time.sleep(0.2)
        raise AssertionError(
            f"Timed out waiting for {entity_id} to be {description}; last={last}"
            + (f"; last error: {last_error}" if last_error else "")
        )

    def call_service(self, domain: str, service: str, data: dict[str, Any]) -> Any:
        """Call a Home Assistant service and wait for its blocking response."""
        return self.request("POST", f"/api/services/{domain}/{service}", data)

    def set_state(
        self,
        entity_id: str,
        state: str | float | bool,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        """Drive a simulated entity through the testbed's public service."""
        self.call_service(
            "molight_testbed",
            "set_state",
            {
                "entity_id": entity_id,
                "state": state,
                "attributes": attributes or {},
            },
        )

    def set_available(self, entity_id: str, available: bool) -> None:
        """Drive simulated availability through the testbed service."""
        self.call_service(
            "molight_testbed",
            "set_available",
            {"entity_id": entity_id, "available": available},
        )

    def set_behavior(self, entity_id: str, **behavior: Any) -> None:
        """Change how a simulated light reports back after commands."""
        self.call_service(
            "molight_testbed",
            "set_behavior",
            {"entity_id": entity_id, "behavior": behavior},
        )

    def set_startup_delay(self, entity_id: str, seconds: float) -> None:
        """Hold a simulated entity back for this long at the next startup."""
        self.call_service(
            "molight_testbed",
            "set_startup_delay",
            {"entity_id": entity_id, "seconds": seconds},
        )

    def change_entity_id(self, entity_id: str, new_entity_id: str) -> None:
        """Change an entity ID, as the entity settings dialog does."""
        self.call_service(
            "molight_testbed",
            "change_entity_id",
            {"entity_id": entity_id, "new_entity_id": new_entity_id},
        )

    def disable_entity(self, entity_id: str) -> None:
        """Disable an entity, as the entity settings dialog does."""
        self.call_service("molight_testbed", "disable_entity", {"entity_id": entity_id})

    def park_select(self, entity_id: str, parked: bool) -> None:
        """Hold a simulated select's calls, or let the held ones finish."""
        self.call_service(
            "molight_testbed",
            "park_select",
            {"entity_id": entity_id, "parked": parked},
        )

    def slow_virtual_lights(self, seconds: float) -> None:
        """Make MoLight's virtual lights take this long to load; 0 ends it."""
        self.call_service(
            "molight_testbed", "slow_virtual_lights", {"seconds": seconds}
        )

    def set_device(self, entity_ids: list[str], device: str | None) -> None:
        """Put simulated entities on one device, or take them off theirs."""
        data: dict[str, Any] = {"entity_id": entity_ids}
        if device:
            data["device"] = device
        self.call_service("molight_testbed", "set_device", data)

    def call_service_in_background(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> Callable[[], None]:
        """Start a service call that answers only once the test lets it.

        Returns a function that waits for the answer and raises its error.
        """
        errors: list[BaseException] = []

        def call() -> None:
            try:
                self.call_service(domain, service, data)
            except BaseException as err:  # noqa: BLE001 - re-raised by finish
                errors.append(err)

        thread = threading.Thread(target=call, daemon=True)
        thread.start()

        def finish() -> None:
            thread.join(REQUEST_TIMEOUT + 5)
            if thread.is_alive():
                raise AssertionError(f"{domain}.{service} never answered: {data}")
            if errors:
                raise errors[0]

        return finish

    def fire_event(
        self,
        entity_id: str,
        event_type: str,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        """Fire an event from a simulated event entity."""
        self.call_service(
            "molight_testbed",
            "fire_event",
            {
                "entity_id": entity_id,
                "event_type": event_type,
                "attributes": attributes or {},
            },
        )

    def start_flow(self, *, options_entry_id: str | None = None) -> dict[str, Any]:
        """Start a MoLight config flow or an entry's options flow."""
        if options_entry_id:
            return self.request(
                "POST",
                "/api/config/config_entries/options/flow",
                {"handler": options_entry_id},
            )
        return self.request(
            "POST", "/api/config/config_entries/flow", {"handler": "molight"}
        )

    def continue_flow(
        self,
        result: dict[str, Any],
        data: dict[str, Any],
        *,
        options: bool = False,
    ) -> dict[str, Any]:
        """Submit the current config or options flow form."""
        kind = "options/" if options else ""
        return self.request(
            "POST",
            f"/api/config/config_entries/{kind}flow/{result['flow_id']}",
            data,
        )

    def abort_flow(self, result: dict[str, Any], *, options: bool = False) -> None:
        """Abandon an in-progress config or options flow left on a rejected form."""
        kind = "options/" if options else ""
        self.request(
            "DELETE", f"/api/config/config_entries/{kind}flow/{result['flow_id']}"
        )

    def molight_entries(self) -> list[dict[str, Any]]:
        """Return live MoLight config entries from Home Assistant."""
        return self.request("GET", "/api/config/config_entries/entry?domain=molight")

    def remove_entry(self, entry_id: str) -> Any:
        """Remove a temporary config entry through Home Assistant's API."""
        return self.request("DELETE", f"/api/config/config_entries/entry/{entry_id}")


def parse_ts(value: str | None) -> datetime | None:
    """Parse a MoLight timestamp attribute."""
    return datetime.fromisoformat(value) if value else None


def checkpoint(message: str) -> None:
    """Narrate one completed step so a failure is easy to place."""
    print(f"  ok: {message}", flush=True)


def expect_step(result: dict[str, Any], step_id: str) -> None:
    """Assert that a backend config flow reached the expected step."""
    if result.get("step_id") != step_id:
        raise AssertionError(f"Expected flow step {step_id!r}, got {result}")


def start_create(client: HomeAssistantClient, entity_type: str) -> dict[str, Any]:
    """Start the Create a single entity branch and choose one entity type."""
    result = client.start_flow()
    expect_step(result, "user")
    result = client.continue_flow(result, {"next_step_id": "create"})
    expect_step(result, "create")
    return client.continue_flow(result, {"entity_type": entity_type})


def create_entry(
    client: HomeAssistantClient,
    entity_type: str,
    payload: dict[str, Any],
    description: str,
) -> str:
    """Create one single-form MoLight entry through the backend config flow."""
    result = start_create(client, entity_type)
    expect_step(result, entity_type)
    return finish_creation(client.continue_flow(result, payload), description)


def create_virtual_schedule(
    client: HomeAssistantClient,
    name: str = "E2E Schedule",
    entity_id: str = "e2e_schedule",
    invert: bool = False,
    source: str = RAW_SCHEDULE,
) -> str:
    """Create a binary sensor schedule through its API flow."""
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "binary_sensor"})
    expect_step(result, "schedule_source")
    result = client.continue_flow(
        result,
        {
            "name": name,
            "schedule_source": source,
            "schedule_invert": invert,
            "advanced": {"entity_id": entity_id},
        },
    )
    return finish_creation(result, name)


def wait_inverted_schedule(client: HomeAssistantClient, raw_state: str) -> None:
    """Assert the inverted schedule mirrors the opposite of its source."""
    expected = "off" if raw_state == "on" else "on"
    client.wait_state(
        INVERTED_SCHEDULE,
        lambda state: (
            state["state"] == expected
            and state["attributes"].get("inverted") is True
            and state["attributes"].get("source_entity") == RAW_SCHEDULE
        ),
        f"{expected} while its source is {raw_state}, reporting inversion",
    )


def run_inverted_schedule_scenario(client: HomeAssistantClient) -> None:
    """An inverted binary sensor schedule is on exactly when its source is off."""
    entry_id = create_virtual_schedule(
        client, "E2E Inverted Schedule", "e2e_inverted_schedule", invert=True
    )
    assert_entry_loaded(client, entry_id)
    client.wait_state(RAW_SCHEDULE, lambda state: state["state"] == "off", "off")
    wait_inverted_schedule(client, "off")
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_inverted_schedule(client, "on")
    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    wait_inverted_schedule(client, "off")
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)
    client.remove_entry(entry_id)
    wait_entity_absent(client, INVERTED_SCHEDULE)
    wait_entry_removed(client, entry_id, "Temporary inverted schedule")
    checkpoint("inverted binary sensor schedule mirrors the opposite of its source")


def create_virtual_occupancy(
    client: HomeAssistantClient,
    name: str = "E2E Occupancy",
    source: str = RAW_MOTION,
    entity_id: str = "e2e_occupancy",
    timeout: int = 1,
) -> str:
    """Create a Virtual Occupancy Sensor wrapping a simulated motion sensor."""
    return create_entry(
        client,
        "occupancy",
        {
            "name": name,
            "occupancy_source": source,
            "occupancy_timeout": timeout,
            "advanced": {
                "false_detection_grace": 0,
                "clear_after_unavailable_timeout": 1,
                "entity_id": entity_id,
            },
        },
        name,
    )


def create_virtual_illuminance(
    client: HomeAssistantClient,
    name: str = "E2E Illuminance",
    entity_id: str = "e2e_illuminance",
) -> str:
    """Create a MoLight illuminance threshold wrapping the simulated lux sensor."""
    return create_entry(
        client,
        "illuminance",
        {
            "name": name,
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 1,
            "advanced": {"entity_id": entity_id},
        },
        name,
    )


def run_cold_illuminance_scenario(client: HomeAssistantClient) -> None:
    """A new illuminance sensor stays unavailable until its source reports.

    The first reading is judged against the bare threshold; only later ones
    use the hysteresis band.
    """
    client.set_available(RAW_ILLUMINANCE, False)
    client.wait_state(
        RAW_ILLUMINANCE, lambda state: state["state"] == "unavailable", "unavailable"
    )
    entry_id = create_virtual_illuminance(
        client, "E2E Cold Illuminance", "e2e_cold_illuminance"
    )
    assert_entry_loaded(client, entry_id)
    assert_state_stays(
        client,
        COLD_ILLUMINANCE,
        lambda state: state["state"] == "unavailable",
        "unavailable before its source has ever reported",
    )
    client.set_state(RAW_ILLUMINANCE, 10)  # inside the band, at the bare threshold
    client.set_available(RAW_ILLUMINANCE, True)
    client.wait_state(
        COLD_ILLUMINANCE,
        lambda state: state["state"] == "on",
        "bright: the first reading is judged against the bare threshold",
    )
    client.set_state(RAW_ILLUMINANCE, 9.5)
    assert_state_stays(
        client,
        COLD_ILLUMINANCE,
        lambda state: state["state"] == "on",
        "bright inside the hysteresis band",
    )
    client.set_state(RAW_ILLUMINANCE, 8.9)
    client.wait_state(COLD_ILLUMINANCE, lambda state: state["state"] == "off", "dark")
    client.set_state(RAW_ILLUMINANCE, 10.5)
    assert_state_stays(
        client,
        COLD_ILLUMINANCE,
        lambda state: state["state"] == "off",
        "dark inside the hysteresis band",
    )
    client.set_state(RAW_ILLUMINANCE, 11)
    client.wait_state(COLD_ILLUMINANCE, lambda state: state["state"] == "on", "bright")
    client.set_state(RAW_ILLUMINANCE, 5)
    client.remove_entry(entry_id)
    wait_entity_absent(client, COLD_ILLUMINANCE)
    wait_entry_removed(client, entry_id, "Temporary cold illuminance")
    checkpoint(
        "illuminance sensor starts unavailable, first reading uses the bare threshold"
    )


def light_settings(brightness: int, *, inside: bool) -> dict[str, Any]:
    """Build one settings set with deliberately distinct illuminance/door modes."""
    return {
        **(EMPTY_INSIDE_LIGHT_SECTIONS if inside else EMPTY_LIGHT_SECTIONS),
        "turn_off_timeout": 30,
        "sensors": {
            "occupancy_sensor": VIRTUAL_OCCUPANCY,
            "illuminance_sensor": VIRTUAL_ILLUMINANCE,
            "illuminance_mode": "control" if inside else "gate_only",
            "door_sensor": RAW_DOOR,
            "door_mode": "open_close" if inside else "open",
        },
        "behavior": {
            "auto_on_brightness": brightness,
            "auto_on_transition": 1,
            "turn_on_selection_entities": [TURN_ON_SELECT],
        },
    }


def flat_light_settings(payload: dict[str, Any]) -> dict[str, Any]:
    """Flatten a sectioned light form into the settings set MoLight stores."""
    flat: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    return {key: value for key, value in flat.items() if key not in LIGHT_ENTRY_KEYS}


SCHEDULED_INSIDE_SETTINGS = {
    **flat_light_settings(light_settings(80, inside=True)),
    "turn_on_selection_option": "Cozy",
    "turn_on_selection_source_entity": SOURCE_SELECT,
}


def submit_selection(
    client: HomeAssistantClient, result: dict[str, Any]
) -> dict[str, Any]:
    """Finish the turn-on selection step of one settings set."""
    expect_step(result, "scheduled_light_selection")
    return client.continue_flow(
        result,
        {
            "turn_on_selection_option": "Cozy",
            "turn_on_selection_source_entity": SOURCE_SELECT,
        },
    )


def create_scheduled_light(client: HomeAssistantClient) -> str:
    """Create a Virtual Scheduled Light through the backend config flow."""
    result = start_create(client, "scheduled_light")
    expect_step(result, "scheduled_light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Scheduled",
            "lights": [RAW_LIGHT],
            "schedule_sensor": VIRTUAL_SCHEDULE,
            "schedule_end_action": "keep",
            "advanced": {"entity_id": "e2e_scheduled"},
        },
    )
    expect_step(result, "scheduled_light_outside")
    result = submit_selection(
        client, client.continue_flow(result, light_settings(30, inside=False))
    )
    expect_step(result, "scheduled_light_inside")
    result = submit_selection(
        client, client.continue_flow(result, light_settings(80, inside=True))
    )
    return finish_creation(result, "Virtual Scheduled Light")


def create_timeout_light(
    client: HomeAssistantClient, turn_off_timeout: int = 4, stage: int = 1
) -> str:
    """Create one short-lived light for a real timeout and off warning sequence."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Timer",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": turn_off_timeout,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {
                "false_detection_off_delay": 0,
                "auto_on_brightness": 60,
            },
            "warning": {
                "effect_duration": stage,
                "effect_brightness": 10,
                "warn_duration": stage,
                "warn_brightness": 20,
            },
            "advanced": {"entity_id": "e2e_timer"},
        },
        "Timer light",
    )


def create_auto_off_light(client: HomeAssistantClient) -> str:
    """Create a short-timeout light for the Auto-off switch's restored state."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Auto-off",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 3,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "warning": {},
            "advanced": {"entity_id": "e2e_auto_off"},
        },
        "Auto-off light",
    )


def create_restart_warning_light(client: HomeAssistantClient) -> str:
    """Create a light whose live warn stage spans a container restart."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Restart Warning",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 10,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "warning": {
                "effect_duration": 0,
                "warn_duration": 10,
                "warn_brightness": 20,
            },
            "advanced": {"entity_id": "e2e_restart_warning"},
        },
        "Restart-warning light",
    )


def create_multi_light(client: HomeAssistantClient) -> str:
    """Create an isolated mixed-capability virtual light."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Multi",
            "lights": [RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_multi"},
        },
        "Multi-light",
    )


def create_remote(client: HomeAssistantClient) -> str:
    """Create a current-release remote with single and double bindings."""
    return create_entry(
        client,
        "remote",
        {
            "name": "E2E Remote",
            "target_lights": [VIRTUAL_MULTI_LIGHT],
            "brightness_step": 20,
            **EMPTY_REMOTE_SECTIONS,
            "turn_on": {"on_buttons_single": [EVENT_BUTTON]},
            "turn_off": {"off_buttons_double": [EVENT_BUTTON]},
        },
        "Remote",
    )


def edit_remote(client: HomeAssistantClient, entry_id: str) -> None:
    """Replace the current remote's bindings through its options flow."""
    result = client.start_flow(options_entry_id=entry_id)
    expect_step(result, "remote")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Remote Edited",
            "target_lights": [VIRTUAL_MULTI_LIGHT],
            "brightness_step": 20,
            **EMPTY_REMOTE_SECTIONS,
            "toggle": {"toggle_buttons_double": [EVENT_BUTTON]},
            "brightness_up": {"brightness_up_buttons_single": [EVENT_BUTTON]},
        },
        options=True,
    )
    if result.get("type") != "create_entry":
        raise AssertionError(f"Remote options failed: {result}")


def create_removal_light(client: HomeAssistantClient) -> str:
    """Create a surviving light that references the removable sensor."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Removal Light",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            "sensors": {"occupancy_sensor": REMOVAL_OCCUPANCY},
            "behavior": {"auto_on_brightness": 50},
            "warning": {},
            "advanced": {"entity_id": "e2e_removal_light"},
        },
        "Removal light",
    )


def edit_scheduled_light(client: HomeAssistantClient, entry_id: str) -> None:
    """Complete the live options flow and prove the entry reloads in place."""
    result = client.start_flow(options_entry_id=entry_id)
    expect_step(result, "scheduled_light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Scheduled Edited",
            "lights": [RAW_LIGHT],
            "schedule_sensor": VIRTUAL_SCHEDULE,
            "schedule_end_action": "keep",
        },
        options=True,
    )
    expect_step(result, "scheduled_light_outside")
    result = client.continue_flow(
        result, light_settings(30, inside=False), options=True
    )
    expect_step(result, "scheduled_light_selection")
    result = client.continue_flow(
        result,
        {
            "turn_on_selection_option": "Cozy",
            "turn_on_selection_source_entity": SOURCE_SELECT,
        },
        options=True,
    )
    expect_step(result, "scheduled_light_inside")
    result = client.continue_flow(result, light_settings(80, inside=True), options=True)
    expect_step(result, "scheduled_light_selection")
    result = client.continue_flow(
        result,
        {
            "turn_on_selection_option": "Cozy",
            "turn_on_selection_source_entity": SOURCE_SELECT,
        },
        options=True,
    )
    if result.get("type") != "create_entry":
        raise AssertionError(f"Virtual Scheduled Light options failed: {result}")


def convert_light(
    client: HomeAssistantClient,
    direction: str,
    expected_step: str,
    entity_id: str = VIRTUAL_LIGHT,
) -> None:
    """Convert the live entry in place using MoLight's backend flow."""
    result = client.start_flow()
    result = client.continue_flow(result, {"next_step_id": "convert_lights"})
    expect_step(result, "convert_lights")
    result = client.continue_flow(result, {"next_step_id": direction})
    expect_step(result, direction)
    result = client.continue_flow(result, {"convert_lights": [entity_id]})
    expect_step(result, expected_step)
    result = client.continue_flow(result, {"confirm_conversion": True})
    if result.get("type") != "abort" or result.get("reason") != "conversion_done":
        raise AssertionError(f"Light conversion failed: {result}")


def wait_active_settings(
    client: HomeAssistantClient, settings_set: str
) -> dict[str, Any]:
    """Wait for a Virtual Scheduled Light to expose the selected settings."""
    return client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("active_settings") == settings_set
            and state["attributes"].get("active_settings_schedule") == VIRTUAL_SCHEDULE
            and state["attributes"].get("schedule_end_off_pending") is False
        ),
        f"using the {settings_set} settings of {VIRTUAL_SCHEDULE}, "
        "no schedule end off pending",
    )


def reset_trigger(client: HomeAssistantClient) -> None:
    """Return occupancy, door, illuminance, and lights to a dark/off baseline."""
    client.set_state(RAW_MOTION, "off")
    client.set_state(RAW_DOOR, "off")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "off", "off")
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "off", "dark"
    )
    client.call_service("light", "turn_off", {"entity_id": VIRTUAL_LIGHT})
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "off")


def set_timer_motion(client: HomeAssistantClient, on: bool) -> None:
    """Drive the occupancy source dedicated to the timer-style lights."""
    state = "on" if on else "off"
    client.set_state(RAW_TIMER_MOTION, state)
    client.wait_state(
        VIRTUAL_TIMER_OCCUPANCY, lambda current: current["state"] == state, state
    )


def trigger_and_assert(
    client: HomeAssistantClient,
    brightness: int,
    selection: str,
    source: str = SOURCE_SELECT,
) -> None:
    """Trigger occupancy and assert routed light/select service effects."""
    # Move the select entity off the expected option and note the last occupancy
    # turn-on, so neither wait below can pass on what an earlier turn-on left behind.
    options = client.state(TURN_ON_SELECT)["attributes"]["options"]
    decoy = next(option for option in options if option != selection)
    client.call_service(
        "select", "select_option", {"entity_id": TURN_ON_SELECT, "option": decoy}
    )
    client.wait_state(TURN_ON_SELECT, lambda state: state["state"] == decoy, decoy)
    occupancy_on_before = client.state(VIRTUAL_LIGHT)["attributes"].get(
        "last_on_occupancy"
    )
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(
        RAW_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == brightness
            and command_data(state).get("transition") == 1
        ),
        f"on at brightness {brightness} with the auto-on transition",
    )
    client.wait_state(
        TURN_ON_SELECT,
        lambda state: state["state"] == selection,
        f"selected as {selection}",
    )
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("last_turn_on_selection_option") == selection
            and state["attributes"].get("last_turn_on_selection_source") == source
            and state["attributes"].get("last_on_occupancy")
            not in (None, occupancy_on_before)
        ),
        f"reporting the {selection!r} selection from {source} and a new occupancy "
        "turn-on",
    )


def wait_machine_state(
    client: HomeAssistantClient,
    machine_state: str,
    entity_id: str = VIRTUAL_LIGHT,
) -> dict[str, Any]:
    """Wait for the virtual light's internal state-machine diagnostic."""
    return client.wait_state(
        entity_id,
        lambda state: state["attributes"].get("molight_state") == machine_state,
        f"in {machine_state} state",
    )


def expect_rejection(
    client: HomeAssistantClient,
    result: dict[str, Any],
    code: str | tuple[str, ...],
    *,
    options: bool = False,
) -> None:
    """Assert a submitted form came back with an expected error, then abandon it."""
    codes = (code,) if isinstance(code, str) else code
    errors = result.get("errors") or {}
    if result.get("type") != "form" or not any(c in errors.values() for c in codes):
        raise AssertionError(f"Expected the form to reject with {codes!r}: {result}")
    client.abort_flow(result, options=options)


def submit_create(
    client: HomeAssistantClient, entity_type: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Submit one single-form creation and return the raw flow result."""
    result = start_create(client, entity_type)
    expect_step(result, entity_type)
    return client.continue_flow(result, payload)


def run_config_flow_rejections(client: HomeAssistantClient) -> None:
    """The forms reject settings the runtime could not honor."""
    on_off_light = {
        "name": "E2E Rejected",
        "lights": [RAW_MULTI_ON_OFF],
        "turn_off_timeout": 30,
        **EMPTY_LIGHT_SECTIONS,
        "advanced": {},
    }
    for behavior, code in (
        ({"auto_on_rgb_color": [255, 0, 0]}, "color_unsupported"),
        ({"auto_on_brightness": 50}, "brightness_unsupported"),
        ({"auto_on_transition": 1}, "transition_unsupported"),
    ):
        result = submit_create(client, "light", {**on_off_light, "behavior": behavior})
        expect_rejection(client, result, code)

    result = submit_create(
        client,
        "illuminance",
        {
            "name": "E2E Rejected Illuminance",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 10,
            "advanced": {},
        },
    )
    expect_rejection(client, result, "hysteresis_too_large")

    slow_entry_id = create_virtual_occupancy(
        client, "E2E Slow Occupancy", RAW_REMOVAL_MOTION, "e2e_slow_occupancy", 30
    )
    assert_entry_loaded(client, slow_entry_id)
    result = submit_create(
        client,
        "light",
        {
            "name": "E2E Rejected",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": "binary_sensor.e2e_slow_occupancy"},
            "advanced": {},
        },
    )
    expect_rejection(client, result, "turn_off_timeout_too_short")
    client.remove_entry(slow_entry_id)
    wait_entry_removed(client, slow_entry_id, "Temporary slow occupancy")

    result = submit_create(
        client,
        "light",
        {
            "name": "E2E Rejected",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_scheduled"},
        },
    )
    expect_rejection(client, result, "entity_id_conflict")

    result = submit_create(
        client,
        "light",
        {
            "name": "E2E Rejected",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"schedule_sensor": RAW_DOOR, "schedule_mode": "gate_turn_off"},
            "advanced": {},
        },
    )
    expect_rejection(client, result, "schedule_sensor_not_schedule")

    remote = {
        "name": "E2E Rejected Remote",
        "target_lights": [VIRTUAL_LIGHT],
        "brightness_step": 20,
        **EMPTY_REMOTE_SECTIONS,
    }
    for bindings, code in (
        ({}, "buttons_required"),
        (
            {"preset_1": {"preset_1_buttons_single": [EVENT_BUTTON]}},
            "preset_values_required",
        ),
        (
            {
                "turn_on": {"on_buttons_single": [EVENT_BUTTON]},
                "turn_off": {"off_buttons_single": [EVENT_BUTTON]},
            },
            "button_click_conflict",
        ),
    ):
        result = submit_create(client, "remote", {**remote, **bindings})
        expect_rejection(client, result, code)
    checkpoint(
        "forms reject unusable color/brightness/transition, wide hysteresis, short "
        "timeouts, entity ID clashes, non-schedule pickers, and bad remote bindings"
    )


def start_menu(client: HomeAssistantClient, *steps: str) -> dict[str, Any]:
    """Walk the Add-integration menus to a named step."""
    result = client.start_flow()
    expect_step(result, "user")
    for step in steps:
        result = client.continue_flow(result, {"next_step_id": step})
    return result


def expect_abort(result: dict[str, Any], reason: str) -> dict[str, str]:
    """Assert a flow finished with one abort reason; return its placeholders."""
    if result.get("type") != "abort" or result.get("reason") != reason:
        raise AssertionError(f"Expected the flow to abort with {reason!r}: {result}")
    return result.get("description_placeholders") or {}


def entry_id_by_title(client: HomeAssistantClient, title: str) -> str:
    matches = [e for e in client.molight_entries() if e.get("title") == title]
    if len(matches) != 1:
        raise AssertionError(f"Expected one entry titled {title!r}: {matches}")
    return matches[0]["entry_id"]


def remove_entry_and_entity(
    client: HomeAssistantClient, entry_id: str, entity_id: str
) -> None:
    client.remove_entry(entry_id)
    wait_entity_absent(client, entity_id)
    wait_entry_removed(client, entry_id, f"Temporary {entity_id}")


def form_suggested(result: dict[str, Any], field: str) -> Any:
    """Return a form field's suggested value (what the checklist pre-selects)."""
    for item in result.get("data_schema") or []:
        if item.get("name") == field:
            return (item.get("description") or {}).get("suggested_value")
    raise AssertionError(f"Form has no field {field!r}: {result}")


def discover_lights_filtered(
    client: HomeAssistantClient, areas: list[str], labels: list[str]
) -> dict[str, Any]:
    """Open light discovery with filters and return the selection step."""
    result = start_menu(client, "discover_light")
    expect_step(result, "discover_light")
    return client.continue_flow(
        result,
        {"filter_areas": areas, "filter_labels": labels, "preselect_all": True},
    )


def run_discovery_scenarios(client: HomeAssistantClient) -> None:
    """Discovery offers only unwrapped sources, applies affixes, reports its count."""
    result = start_menu(client, "discover_occupancy")
    expect_step(result, "discover_occupancy")
    result = client.continue_flow(
        result, {"filter_areas": [], "filter_labels": [], "preselect_all": True}
    )
    expect_step(result, "discover_occupancy_select")
    result = client.continue_flow(
        result,
        {
            "selected_entities": [RAW_REMOVAL_MOTION],
            "affix_prefix": "v_",
            "affix_suffix": "",
            "affix_target": "entity_id",
        },
    )
    expect_step(result, "discover_occupancy_defaults")
    result = client.continue_flow(
        result,
        {
            "occupancy_timeout": 2,
            "advanced": {
                "false_detection_grace": 0,
                "clear_after_unavailable_timeout": 1,
            },
        },
    )
    placeholders = expect_abort(result, "discovery_done")
    if placeholders.get("count") != "1":
        raise AssertionError(f"Discovery did not report one created entry: {result}")
    client.wait_state(
        "binary_sensor.v_e2e_removal_motion",
        lambda state: state["attributes"].get("friendly_name") == "E2E Removal Motion",
        "created with the prefixed entity ID and the source's name",
    )
    # Every candidate is now wrapped, so a second discovery has nothing to offer.
    expect_abort(start_menu(client, "discover_occupancy"), "no_candidates")
    # The base fixtures wrap the only lux sensor; shard c discovers it unwrapped.
    expect_abort(start_menu(client, "discover_illuminance"), "no_candidates")
    remove_entry_and_entity(
        client,
        entry_id_by_title(client, "E2E Removal Motion"),
        "binary_sensor.v_e2e_removal_motion",
    )

    # Area and label filters narrow the checklist to the matching lights only;
    # both at once must match an area and a label, which nothing does here.
    for filters, expected in (
        ((["e2e_kitchen"], []), [RAW_MULTI_DIMMER]),
        (([], ["e2e_porch"]), [RAW_MULTI_RGB]),
    ):
        result = discover_lights_filtered(client, *filters)
        expect_step(result, "discover_light_select")
        offered = sorted(form_suggested(result, "selected_entities") or [])
        if offered != expected:
            raise AssertionError(f"Filter {filters} offered {offered}, not {expected}")
        client.abort_flow(result)
    expect_rejection(
        client,
        discover_lights_filtered(client, ["e2e_kitchen"], ["e2e_porch"]),
        "no_filter_matches",
    )

    result = start_menu(client, "discover_light")
    expect_step(result, "discover_light")
    result = client.continue_flow(
        result, {"filter_areas": [], "filter_labels": [], "preselect_all": False}
    )
    expect_step(result, "discover_light_select")
    result = client.continue_flow(
        result,
        {
            "selected_entities": [RAW_MULTI_DIMMER],
            "affix_prefix": "",
            "affix_suffix": " V",
            "affix_target": "name",
        },
    )
    expect_step(result, "discover_light_defaults")
    result = client.continue_flow(
        result, {"turn_off_timeout": 30, **EMPTY_LIGHT_SECTIONS}
    )
    placeholders = expect_abort(result, "discovery_done")
    if placeholders.get("count") != "1":
        raise AssertionError(f"Light discovery did not report one entry: {result}")
    client.wait_state(
        "light.e2e_multi_dimmer_v",
        lambda state: state["attributes"].get("friendly_name") == "E2E Multi Dimmer V",
        "created with the suffixed name and the derived entity ID",
    )
    remove_entry_and_entity(
        client,
        entry_id_by_title(client, "E2E Multi Dimmer V"),
        "light.e2e_multi_dimmer_v",
    )
    checkpoint(
        "discovery wraps only unwrapped, enabled sources, filters by area/label, "
        "applies affixes, reports its count"
    )


def run_assign_scenarios(client: HomeAssistantClient) -> None:
    """Bulk assignment assigns, removes, and skips lights per the timeout check."""
    light_a = create_entry(
        client,
        "light",
        {
            "name": "E2E Assign A",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_assign_a"},
        },
        "Assign light A",
    )
    light_b = create_entry(
        client,
        "light",
        {
            "name": "E2E Assign B",
            "lights": [RAW_MULTI_ON_OFF],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_assign_b"},
        },
        "Assign light B",
    )
    slow = create_virtual_occupancy(
        client, "E2E Slow Occupancy", RAW_REMOVAL_MOTION, "e2e_slow_occupancy", 20
    )
    for entry_id in (light_a, light_b, slow):
        assert_entry_loaded(client, entry_id)

    def assign(step: str, form: dict[str, Any], lights: list[str]) -> dict[str, str]:
        result = start_menu(client, "assign_sensor", step)
        expect_step(result, step)
        result = client.continue_flow(result, form)
        expect_step(result, "assign_lights")
        result = client.continue_flow(result, {"assign_lights": lights})
        reason = (
            "assign_done_skipped"
            if result.get("reason") == "assign_done_skipped"
            else "assign_done"
        )
        return expect_abort(result, reason)

    summary = assign(
        "assign_occupancy",
        {
            "assign_sensor": "binary_sensor.e2e_slow_occupancy",
            "assign_role": "occupancy",
        },
        ["light.e2e_assign_a", "light.e2e_assign_b"],
    )
    if summary.get("assigned") != "1" or "E2E Assign B" not in summary.get(
        "skipped", ""
    ):
        raise AssertionError(f"Occupancy assignment summary unexpected: {summary}")
    wait_stored_entry(
        light_a,
        lambda cfg: cfg.get("occupancy_sensor") == "binary_sensor.e2e_slow_occupancy",
        "assigned the slow occupancy sensor",
    )
    wait_stored_entry(
        light_b,
        lambda cfg: not cfg.get("occupancy_sensor"),
        "skipped (timeout check)",
    )
    summary = assign(
        "assign_occupancy",
        {
            "assign_sensor": "binary_sensor.e2e_slow_occupancy",
            "assign_role": "occupancy",
        },
        [],
    )
    if summary.get("removed") != "1" or summary.get("assigned") != "0":
        raise AssertionError(f"Occupancy removal summary unexpected: {summary}")
    wait_stored_entry(light_a, lambda cfg: not cfg.get("occupancy_sensor"), "removed")

    # The maintain role fills its own key, under the same timeout check.
    summary = assign(
        "assign_occupancy",
        {
            "assign_sensor": "binary_sensor.e2e_slow_occupancy",
            "assign_role": "maintain",
        },
        ["light.e2e_assign_a", "light.e2e_assign_b"],
    )
    if summary.get("assigned") != "1" or "E2E Assign B" not in summary.get(
        "skipped", ""
    ):
        raise AssertionError(f"Maintain assignment summary unexpected: {summary}")
    wait_stored_entry(
        light_a,
        lambda cfg: (
            cfg.get("maintain_occupancy_sensor") == "binary_sensor.e2e_slow_occupancy"
            and not cfg.get("occupancy_sensor")
        ),
        "assigned the slow occupancy sensor as its maintain occupancy sensor only",
    )
    wait_stored_entry(
        light_b,
        lambda cfg: not cfg.get("maintain_occupancy_sensor"),
        "left without a maintain occupancy sensor (timeout check)",
    )
    summary = assign(
        "assign_occupancy",
        {
            "assign_sensor": "binary_sensor.e2e_slow_occupancy",
            "assign_role": "maintain",
        },
        [],
    )
    if summary.get("removed") != "1" or summary.get("assigned") != "0":
        raise AssertionError(f"Maintain removal summary unexpected: {summary}")
    wait_stored_entry(
        light_a,
        lambda cfg: not cfg.get("maintain_occupancy_sensor"),
        "without its maintain occupancy sensor",
    )

    summary = assign(
        "assign_illuminance",
        {"assign_sensor": VIRTUAL_ILLUMINANCE, "illuminance_mode": "gate_only"},
        ["light.e2e_assign_a"],
    )
    if summary.get("assigned") != "1":
        raise AssertionError(f"Illuminance assignment summary unexpected: {summary}")
    wait_stored_entry(
        light_a,
        lambda cfg: (
            cfg.get("illuminance_sensor") == VIRTUAL_ILLUMINANCE
            and cfg.get("illuminance_mode") == "gate_only"
        ),
        "assigned the illuminance sensor in Gate only mode",
    )
    summary = assign(
        "assign_schedule",
        {"assign_sensor": VIRTUAL_SCHEDULE, "schedule_mode": "gate_keep"},
        ["light.e2e_assign_a"],
    )
    if summary.get("assigned") != "1":
        raise AssertionError(f"Schedule assignment summary unexpected: {summary}")
    wait_stored_entry(
        light_a,
        lambda cfg: (
            cfg.get("schedule_sensor") == VIRTUAL_SCHEDULE
            and cfg.get("schedule_mode") == "gate_keep"
        ),
        "assigned the schedule in gate_keep mode",
    )
    for entry_id, entity_id in (
        (light_a, "light.e2e_assign_a"),
        (light_b, "light.e2e_assign_b"),
        (slow, "binary_sensor.e2e_slow_occupancy"),
    ):
        remove_entry_and_entity(client, entry_id, entity_id)
    checkpoint(
        "bulk assignment assigns both occupancy roles, removes, skips by the timeout "
        "check, sets modes"
    )


def set_hold(client: HomeAssistantClient, on: bool) -> None:
    """Drive the keep-on entity (the otherwise idle removal-motion sensor)."""
    state = "on" if on else "off"
    client.set_state(RAW_REMOVAL_MOTION, state)
    client.wait_state(
        HOLD_LIGHT,
        lambda current: current["attributes"].get("auto_off_held") is on,
        f"{'held' if on else 'released'} by the keep-on entity",
    )


def run_keep_on_entity_scenarios(client: HomeAssistantClient) -> None:
    """A keep-on entity suspends automatic turn-offs; release re-checks the rules."""
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Hold",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 4,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "keep_on_entities": [RAW_REMOVAL_MOTION],
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_hold"},
        },
        "Hold light",
    )
    assert_entry_loaded(client, entry_id)
    client.wait_state(HOLD_LIGHT, lambda state: state["state"] == "off", "off")

    # Held: turn-ons still work, the timer never starts, manual off still works.
    set_hold(client, True)
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", HOLD_LIGHT)
    set_timer_motion(client, False)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the timeout while the keep-on entity holds auto-off",
        duration=6,
    )
    client.call_service("light", "turn_off", {"entity_id": HOLD_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", HOLD_LIGHT)

    # Release with nobody there: a fresh timer starts, then the light goes off.
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    assert_state_stays(
        client, RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on", duration=5
    )
    set_hold(client, False)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: the release started a fresh timer rather than turning off at once",
        duration=2.5,
    )
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=10
    )
    wait_machine_state(client, "idle", HOLD_LIGHT)

    # Release while occupied: being occupied keeps the light on.
    set_hold(client, True)
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_hold(client, False)
    assert_state_stays(
        client,
        HOLD_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
        ),
        "occupied after the release while occupied",
        duration=5,
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", HOLD_LIGHT)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=10
    )

    # A keep-on entity dropping to unavailable holds its last known value.
    set_hold(client, True)
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    client.set_available(RAW_REMOVAL_MOTION, False)
    client.wait_state(
        RAW_REMOVAL_MOTION, lambda state: state["state"] == "unavailable", "unavailable"
    )
    assert_state_stays(
        client,
        HOLD_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("auto_off_held") is True
        ),
        "held while the keep-on entity is unavailable",
        duration=5,
    )
    client.set_available(RAW_REMOVAL_MOTION, True)
    client.wait_state(RAW_REMOVAL_MOTION, lambda state: state["state"] == "on", "on")
    set_hold(client, False)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=10
    )
    wait_machine_state(client, "idle", HOLD_LIGHT)
    remove_entry_and_entity(client, entry_id, HOLD_LIGHT)
    print(
        "PASS: keep-on entity holds auto-off, also while briefly unavailable, "
        "and release re-checks"
    )


def run_illuminance_and_door_scenarios(client: HomeAssistantClient) -> None:
    """Exercise each settings set's own illuminance and door behavior live."""
    reset_trigger(client)
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)

    # Outside settings: illuminance Gate only mode suppresses the initial occupancy
    # turn-on and going dark admits it, but going bright again does not force
    # an already-on light off.
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off while bright occupancy is gated",
    )
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "off", "dark"
    )
    client.wait_state(
        RAW_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(30)
        ),
        "on at the outside settings' brightness after going dark",
    )
    wait_machine_state(client, "occupied")
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "on",
        "on under the outside settings' illuminance Gate only mode",
    )

    reset_trigger(client)
    client.set_state(RAW_DOOR, "on")
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "on", "door-lit")
    wait_machine_state(client, "active")
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: state["attributes"].get("molight_state") == "active",
        "timer-driven while the outside settings' door remains open",
    )
    first_open = client.state(VIRTUAL_LIGHT)["attributes"].get("last_on_door")
    client.set_state(RAW_DOOR, "off")
    client.set_state(RAW_DOOR, "on")
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("last_on_door") not in (None, first_open)
            and state["attributes"].get("molight_state") == "active"
        ),
        "re-triggered by re-opening the momentary door",
    )
    reset_trigger(client)

    # Inside settings: control-mode illuminance forces an occupied light off
    # when it goes bright, and an Open & close door holds until closing
    # starts the turn-off timer. These contrasts prove the settings switch together.
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off while the inside settings' illuminance sensor is bright",
    )
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "off", "dark"
    )
    client.wait_state(
        RAW_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(80)
        ),
        "on at the inside settings' brightness after going dark",
    )
    wait_machine_state(client, "occupied")
    # The hysteresis band (threshold 10, band 1) keeps the light from flapping:
    # 10.5 is still dark, 11 is bright (forced off), 9.5 is still bright, 8.9
    # is dark again and turns the occupied room's light on again.
    client.set_state(RAW_ILLUMINANCE, 10.5)
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "on",
        "on: a reading inside the hysteresis band does not read as bright",
    )
    client.set_state(RAW_ILLUMINANCE, 11)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )
    client.wait_state(
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "forced off by the inside settings' control illuminance",
    )
    client.set_state(RAW_ILLUMINANCE, 9.5)
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off: a reading inside the hysteresis band does not read as dark",
    )
    client.set_state(RAW_ILLUMINANCE, 8.9)
    client.wait_state(
        VIRTUAL_ILLUMINANCE, lambda state: state["state"] == "off", "dark"
    )
    client.wait_state(
        RAW_LIGHT,
        lambda state: state["state"] == "on",
        "on: going dark while occupied turns the light on again",
    )
    wait_machine_state(client, "occupied")
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "forced off again by going bright",
    )

    reset_trigger(client)
    client.set_state(RAW_DOOR, "on")
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "on", "door-lit")
    wait_machine_state(client, "occupied")
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: state["attributes"].get("molight_state") == "occupied",
        "held while the inside settings' door remains open",
    )
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.set_state(RAW_DOOR, "off")
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: state["attributes"].get("molight_state") == "occupied",
        "occupied: closing the door defers to the occupied sensor",
    )
    client.set_state(RAW_MOTION, "off")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "countdown")
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "on", "counting down")
    reset_trigger(client)

    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)


def run_sensor_briefly_unavailable_scenarios(client: HomeAssistantClient) -> None:
    """A door or lux sensor briefly unavailable and back unchanged is no event."""
    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(
        client, ACTIVE_SETTINGS_INSIDE
    )  # inside: door_mode open_close, control
    client.set_state(RAW_DOOR, "on")
    held = client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("last_on_door") is not None
        ),
        "on and held by the open door",
    )
    last_on_door = held["attributes"]["last_on_door"]
    last_on_illuminance = held["attributes"].get("last_on_illuminance")
    machine_state = held["attributes"]["molight_state"]

    client.set_available(RAW_DOOR, False)
    client.wait_state(
        RAW_DOOR, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.set_available(RAW_DOOR, True)
    client.wait_state(RAW_DOOR, lambda state: state["state"] == "on", "recovered open")
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("last_on_door") == last_on_door
            and state["attributes"].get("molight_state") == machine_state
        ),
        "unchanged: the door, briefly unavailable, was not read as a fresh opening",
    )

    client.set_available(RAW_ILLUMINANCE, False)
    client.wait_state(
        RAW_ILLUMINANCE, lambda state: state["state"] == "unavailable", "unavailable"
    )
    assert_state_stays(
        client,
        VIRTUAL_ILLUMINANCE,
        lambda state: state["state"] == "off",
        "dark: the illuminance sensor keeps its last known value while its source "
        "is out",
    )
    client.set_available(RAW_ILLUMINANCE, True)
    client.wait_state(
        RAW_ILLUMINANCE, lambda state: state["state"] == "5.0", "recovered"
    )
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("last_on_illuminance") == last_on_illuminance
            and state["attributes"].get("molight_state") == machine_state
        ),
        "unchanged: the lux sensor, briefly unavailable, was not read as a "
        "fresh dark edge",
    )

    client.set_state(RAW_DOOR, "off")
    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)
    checkpoint("door and lux sensors briefly unavailable are not read as changes")


def wait_timer_stage(
    client: HomeAssistantClient, stage: str, target_brightness: int
) -> None:
    """Observe one effect or warn stage on both the virtual and real lights."""
    client.wait_state(
        VIRTUAL_TIMER_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == stage
            and state["attributes"].get("warning_active") is True
            and state["attributes"].get("pre_warn_brightness") == pct(60)
        ),
        f"in the {stage} stage with its pre-warning look saved",
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == target_brightness
        ),
        f"showing the {stage} brightness {target_brightness}",
    )


def run_timeout_warning_scenario(
    client: HomeAssistantClient,
    timer_entry_id: str,
    bulb: str = "instant bulb",
    turn_off_timeout: int = 4,
) -> None:
    """Run one real countdown/effect/warn/off sequence and cancel another."""
    client.call_service("light", "turn_off", {"entity_id": VIRTUAL_TIMER_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    set_timer_motion(client, True)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "on at the configured auto-on brightness",
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", VIRTUAL_TIMER_LIGHT)
    wait_timer_stage(client, "effect", pct(10))
    wait_timer_stage(client, "warn", pct(20))
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    final = wait_machine_state(client, "idle", VIRTUAL_TIMER_LIGHT)
    if final["attributes"].get("warning_active") is not False:
        raise AssertionError(
            f"warning_active remained set after final turn-off: {final}"
        )

    set_timer_motion(client, True)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "re-trigger test initially on",
    )
    set_timer_motion(client, False)
    wait_timer_stage(client, "effect", pct(10))
    set_timer_motion(client, True)
    restored = wait_machine_state(client, "occupied", VIRTUAL_TIMER_LIGHT)
    if (
        restored["attributes"].get("warning_active") is not False
        or restored["attributes"].get("pre_warn_brightness") is not None
    ):
        raise AssertionError(
            f"Re-trigger left warning_active or the pre-warning look: {restored}"
        )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "restored to its pre-warning brightness",
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "on at restored brightness past the cancelled warning finish time",
        duration=turn_off_timeout,
    )

    extend = {"entity_id": VIRTUAL_TIMER_LIGHT, "duration": {"minutes": 30}}
    client.call_service("molight", "extend_timer", extend)
    occupied = client.wait_state(
        VIRTUAL_TIMER_LIGHT,
        lambda state: (
            state["attributes"].get("extended_until") is not None
            and state["attributes"].get("molight_state") == "occupied"
            and state["attributes"].get("finishes_at") is None
        ),
        "occupied with an extended end and no timer",
    )
    extended_until = datetime.fromisoformat(occupied["attributes"]["extended_until"])
    left = extended_until - datetime.now(UTC)
    if not timedelta(minutes=29) < left <= timedelta(minutes=30):
        raise AssertionError(f"Extended end is not 30 minutes away: {occupied}")

    set_timer_motion(client, False)
    counting = wait_machine_state(client, "countdown", VIRTUAL_TIMER_LIGHT)
    finishes_at = datetime.fromisoformat(counting["attributes"]["finishes_at"])
    if finishes_at < extended_until:
        raise AssertionError(f"The timer finishes before the extended end: {counting}")
    client.call_service(
        "molight",
        "extend_timer",
        {"entity_id": VIRTUAL_TIMER_LIGHT, "duration": {"minutes": 30}},
    )
    extended = (finishes_at + timedelta(minutes=30)).isoformat()
    client.wait_state(
        VIRTUAL_TIMER_LIGHT,
        lambda state: (
            state["attributes"].get("finishes_at") == extended
            and state["attributes"].get("molight_state") == "countdown"
        ),
        f"counting down to {extended}, 30 minutes later",
    )
    client.call_service("light", "turn_off", {"entity_id": VIRTUAL_TIMER_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    client.remove_entry(timer_entry_id)
    wait_entry_removed(client, timer_entry_id, "Temporary timer-light")
    print(
        f"PASS: countdown, effect and warn stages, final off, re-trigger cancel and "
        f"extended timer ({bulb})"
    )


def create_physical_light(client: HomeAssistantClient) -> str:
    """Create a light whose RGB member is driven like a wall switch."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Physical",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 10,
            "sensors": {},
            "behavior": {"auto_on_brightness": 60, "auto_off_transition": 1},
            "warning": {
                "effect_duration": 0,
                "warn_duration": 8,
                "warn_brightness": 20,
                "warn_rgb_color": [255, 0, 0],
            },
            "advanced": {"entity_id": "e2e_physical"},
        },
        "Physical light",
    )


def run_physical_change_scenarios(client: HomeAssistantClient) -> None:
    """Prove that physical changes to the real light drive the state machine."""
    entry_id = create_physical_light(client)
    assert_entry_loaded(client, entry_id)
    client.wait_state(PHYSICAL_LIGHT, lambda state: state["state"] == "off", "off")

    client.set_state(
        RAW_MULTI_RGB, "on", {"brightness": pct(60), "rgb_color": [0, 0, 255]}
    )
    started = wait_machine_state(client, "active", PHYSICAL_LIGHT)
    if (
        started["attributes"].get("last_on_physical") is None
        or started["attributes"].get("last_on_virtual") is not None
    ):
        raise AssertionError(
            f"Physical turn-on was not recorded as physical: {started}"
        )

    # A physical dim two seconds in restarts the ten-second timer.
    assert_state_stays(
        client, RAW_MULTI_RGB, lambda state: state["state"] == "on", "on", duration=2
    )
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": 100})
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: (
            state["attributes"].get("last_brightness_change_physical") is not None
            and state["attributes"].get("last_brightness_change_virtual") is None
        ),
        "recording the physical dim",
    )
    # The warning follows the restarted 10 s timer; a physical dim during it
    # cancels the warning and restores the pre-warning color.
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: (
            state["attributes"].get("warning_active") is True
            and (
                hs := (state["attributes"].get("pre_warn_color") or {}).get("hs_color")
            )
            and abs(hs[0] - 240) < 1
            and abs(hs[1] - 100) < 1
        ),
        "in its warning with the pre-warning blue saved",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["attributes"].get("brightness") == pct(20)
            and list(state["attributes"].get("rgb_color") or []) == [255, 0, 0]
        ),
        "showing the warn brightness and color",
    )
    # Outlast the original finish time, and the five seconds during which HA keeps
    # MoLight's command context on the member's state writes (a physical change
    # inside that window reads as MoLight's own echo).
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on past the original finish time after the physical dim restarted the timer",
        duration=6.5,
    )
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": 120})
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: (
            state["attributes"].get("warning_active") is False
            and state["attributes"].get("pre_warn_color") is None
            and state["attributes"].get("molight_state") == "active"
        ),
        "out of its warning with the timer running again",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["attributes"].get("brightness") == 120
            and list(state["attributes"].get("rgb_color") or []) == [0, 0, 255]
        ),
        "restored to the pre-warning color at the physically dimmed brightness",
    )
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on after the dim restarted the timer",
        duration=3,
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "off" and command_data(state).get("transition") == 1
        ),
        "off with the auto-off transition",
        timeout=25,  # the restarted 10 s timer plus the 8 s warning
    )
    wait_machine_state(client, "idle", PHYSICAL_LIGHT)
    # Again outlast HA's context window after MoLight's own turn-off, or the
    # physical turn-on below would read as MoLight's echo.
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off after the timer finished",
        duration=5.5,
    )

    # A member outage while on is not a state change; recovery is a real event.
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": pct(60)})
    wait_machine_state(client, "active", PHYSICAL_LIGHT)
    client.set_available(RAW_MULTI_RGB, False)
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "unavailable", "unavailable"
    )
    assert_state_stays(
        client,
        PHYSICAL_LIGHT,
        lambda state: state["attributes"].get("molight_state") == "active",
        "in active state while its member is unavailable",
    )
    client.set_available(RAW_MULTI_RGB, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and state["attributes"]["testbed_last_command"]["service"] != "turn_off"
        ),
        "back on without having been commanded off during the outage",
    )
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
        ),
        "on and active after its member recovered",
    )

    client.call_service("light", "turn_off", {"entity_id": PHYSICAL_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    client.remove_entry(entry_id)
    wait_entry_removed(client, entry_id, "Temporary physical-change light")
    print("PASS: physical on, dim, dim-during-warning, and member outage handled")


def run_fast_physical_scenarios(client: HomeAssistantClient) -> None:
    """Physical changes inside HA's 5 s command-context window must still count.

    Home Assistant stamps MoLight's service-call context on a member for 5 s,
    so a physical change in that window arrives under MoLight's own context.
    MoLight judges such reports against what it asked for, so a contradicting
    one still counts as a real change.
    """
    entry_id = create_physical_light(client)
    assert_entry_loaded(client, entry_id)
    client.wait_state(PHYSICAL_LIGHT, lambda state: state["state"] == "off", "off")

    # Physical on one second after MoLight turned the light off.
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": pct(60)})
    wait_machine_state(client, "active", PHYSICAL_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": PHYSICAL_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", PHYSICAL_LIGHT)
    assert_state_stays(
        client, RAW_MULTI_RGB, lambda state: state["state"] == "off", "off", duration=1
    )
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": pct(60)})
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
        ),
        "on and active after a physical on 1 s after MoLight's own turn-off",
        timeout=10,
    )

    # Physical dim one second into the warning, while MoLight's warn command
    # context is still fresh on the member.
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: state["attributes"].get("warning_active") is True,
        "in its warning",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["attributes"].get("brightness") == pct(20),
        "showing the warn brightness",
    )
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["attributes"].get("brightness") == pct(20),
        "at the warn brightness",
        duration=1,
    )
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": 120})
    client.wait_state(
        PHYSICAL_LIGHT,
        lambda state: (
            state["attributes"].get("warning_active") is False
            and state["attributes"].get("molight_state") == "active"
        ),
        "out of its warning after a physical dim 1 s into it",
        timeout=10,
    )

    client.call_service("light", "turn_off", {"entity_id": PHYSICAL_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    client.remove_entry(entry_id)
    wait_entry_removed(client, entry_id, "Temporary physical-change light")
    print("PASS: physical changes inside the command-context window were honored")


def create_schedule_end_action_light(
    client: HomeAssistantClient, schedule_end_action: str
) -> str:
    """Create a Virtual Scheduled Light, inside settings occupied, outside inert."""
    result = start_create(client, "scheduled_light")
    expect_step(result, "scheduled_light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E End Action",
            "lights": [RAW_MULTI_RGB],
            "schedule_sensor": END_SCHEDULE,
            "schedule_end_action": schedule_end_action,
            "advanced": {"entity_id": "e2e_end_action"},
        },
    )
    expect_step(result, "scheduled_light_outside")
    result = client.continue_flow(
        result,
        {
            **EMPTY_LIGHT_SECTIONS,
            "turn_off_timeout": 4,
            "behavior": {"auto_on_brightness": 50},
        },
    )
    expect_step(result, "scheduled_light_inside")
    result = client.continue_flow(
        result,
        {
            **EMPTY_INSIDE_LIGHT_SECTIONS,
            "turn_off_timeout": 30,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60, "auto_off_transition": 1},
        },
    )
    return finish_creation(result, f"At schedule end {schedule_end_action} light")


def run_schedule_end_action_scenarios(client: HomeAssistantClient) -> None:
    """Leave the schedule window with the light on under each At schedule end choice."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    assert_entry_loaded(client, schedule_entry_id)
    for schedule_end_action in ("turn_off", "switch", "keep"):
        entry_id = create_schedule_end_action_light(client, schedule_end_action)
        assert_entry_loaded(client, entry_id)
        client.set_state(RAW_REMOVAL_MOTION, "on")
        client.wait_state(END_SCHEDULE, lambda state: state["state"] == "on", "on")
        client.wait_state(
            SCHEDULE_END_ACTION_LIGHT,
            lambda state: (
                state["attributes"].get("active_settings") == ACTIVE_SETTINGS_INSIDE
            ),
            "using the inside settings",
        )
        set_timer_motion(client, True)
        client.wait_state(
            RAW_MULTI_RGB,
            lambda state: (
                state["state"] == "on"
                and state["attributes"].get("brightness") == pct(60)
            ),
            "on at the inside settings' brightness",
        )
        wait_machine_state(client, "occupied", SCHEDULE_END_ACTION_LIGHT)
        # Leave the window during the inside settings' 30 s timer, so keep
        # and switch are told apart by which timer the light runs on.
        set_timer_motion(client, False)
        wait_machine_state(client, "countdown", SCHEDULE_END_ACTION_LIGHT)

        ended = time.monotonic()
        client.set_state(RAW_REMOVAL_MOTION, "off")
        client.wait_state(END_SCHEDULE, lambda state: state["state"] == "off", "off")
        client.wait_state(
            SCHEDULE_END_ACTION_LIGHT,
            lambda state: (
                state["attributes"].get("active_settings") == ACTIVE_SETTINGS_OUTSIDE
            ),
            "using the outside settings after the window ended",
        )
        if schedule_end_action == "turn_off":
            client.wait_state(
                RAW_MULTI_RGB,
                lambda state: (
                    state["state"] == "off"
                    and command_data(state).get("transition") == 1
                ),
                "off at the window end with the outgoing settings' transition",
            )
            wait_machine_state(client, "idle", SCHEDULE_END_ACTION_LIGHT)
        elif schedule_end_action == "switch":
            # Recalculated against the outside settings: their 4 s timeout, not
            # the inside timer, now decides when the light goes off.
            assert_state_stays(
                client,
                RAW_MULTI_RGB,
                lambda state: state["state"] == "on",
                "on until the outside settings' timer finishes",
                duration=max(0, ended + 3 - time.monotonic()),
            )
            client.wait_state(
                RAW_MULTI_RGB,
                lambda state: state["state"] == "off",
                "off after the outside settings' timer",
                timeout=10,
            )
            wait_machine_state(client, "idle", SCHEDULE_END_ACTION_LIGHT)
        else:
            assert_state_stays(
                client,
                RAW_MULTI_RGB,
                lambda state: state["state"] == "on",
                "on: keep preserves the inside timer past the outside timeout",
                duration=6,
            )
            wait_machine_state(client, "countdown", SCHEDULE_END_ACTION_LIGHT)

        client.call_service(
            "light", "turn_off", {"entity_id": SCHEDULE_END_ACTION_LIGHT}
        )
        client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
        client.remove_entry(entry_id)
        wait_entity_absent(client, SCHEDULE_END_ACTION_LIGHT)
        wait_entry_removed(
            client, entry_id, f"Temporary At schedule end {schedule_end_action} light"
        )
    client.remove_entry(schedule_entry_id)
    wait_entity_absent(client, END_SCHEDULE)
    wait_entry_removed(client, schedule_entry_id, "Temporary end schedule")
    print(
        "PASS: At schedule end choices turn_off, switch, and keep behaved "
        "at the boundary"
    )


def create_gate_mode_light(client: HomeAssistantClient, schedule_mode: str) -> str:
    """Create a regular Virtual Light gated by the dedicated end schedule."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Gate Mode",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 12,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "schedule_sensor": END_SCHEDULE,
                "schedule_mode": schedule_mode,
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_gate_mode"},
        },
        f"Gate-mode {schedule_mode} light",
    )


def set_end_schedule(client: HomeAssistantClient, on: bool) -> None:
    """Open or close the dedicated schedule window."""
    state = "on" if on else "off"
    client.set_state(RAW_REMOVAL_MOTION, state)
    client.wait_state(END_SCHEDULE, lambda current: current["state"] == state, state)


def run_follow_mode_scenario(client: HomeAssistantClient) -> None:
    """A follow-mode window owns the light; outside it the sensors are live."""
    entry_id = create_gate_mode_light(client, "follow")
    assert_entry_loaded(client, entry_id)
    set_end_schedule(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "on at the window start",
    )
    wait_machine_state(client, "scheduled", GATE_MODE_LIGHT)
    set_timer_motion(client, True)
    set_timer_motion(client, False)
    assert_state_stays(
        client,
        GATE_MODE_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "scheduled"
            and state["attributes"].get("schedule_window_start") is not None
        ),
        "scheduled with its window marker while occupancy changes are ignored",
    )
    set_end_schedule(client, False)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", GATE_MODE_LIGHT)

    set_timer_motion(client, True)
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "on", "on from motion outside"
    )
    wait_machine_state(client, "occupied", GATE_MODE_LIGHT)
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", GATE_MODE_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": GATE_MODE_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    client.remove_entry(entry_id)
    wait_entity_absent(client, GATE_MODE_LIGHT)
    wait_entry_removed(client, entry_id, "Temporary follow-mode light")


def run_gate_mode_scenario(client: HomeAssistantClient, schedule_mode: str) -> None:
    """Gate, adopt at the start, then apply one end behavior to an on light."""
    entry_id = create_gate_mode_light(client, schedule_mode)
    assert_entry_loaded(client, entry_id)
    set_timer_motion(client, True)
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        f"off: {schedule_mode} gates occupancy outside the window",
    )
    set_end_schedule(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on: standing presence is adopted at the window start",
    )
    wait_machine_state(client, "occupied", GATE_MODE_LIGHT)
    cleared = time.monotonic()
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", GATE_MODE_LIGHT)
    # Six seconds into the 12 s timer a virtual turn-on restarts the timer,
    # so the old latest_occupied_time and the live timer now disagree.
    assert_state_stays(
        client, RAW_MULTI_RGB, lambda state: state["state"] == "on", "on", duration=6
    )
    restarted = time.monotonic()
    client.call_service("light", "turn_on", {"entity_id": GATE_MODE_LIGHT})
    wait_machine_state(client, "active", GATE_MODE_LIGHT)
    assert_state_stays(
        client, RAW_MULTI_RGB, lambda state: state["state"] == "on", "on", duration=1
    )
    set_end_schedule(client, False)
    # The restarted timer cannot finish before this, so an off by then came
    # from the window end.
    restarted_timer = restarted + 11
    if schedule_mode == "gate_turn_off":
        client.wait_state(
            RAW_MULTI_RGB,
            lambda state: state["state"] == "off",
            "off at the window end",
            timeout=max(1, restarted_timer - time.monotonic()),
        )
        wait_machine_state(client, "idle", GATE_MODE_LIGHT)
    elif schedule_mode == "gate_keep":
        assert_state_stays(
            client,
            RAW_MULTI_RGB,
            lambda state: state["state"] == "on",
            "on: gate_keep leaves the restarted timer untouched past the old "
            "latest_occupied_time",
            duration=6,
        )
        client.call_service("light", "turn_off", {"entity_id": GATE_MODE_LIGHT})
    else:
        # gate_switch recalculates the finish time from when occupancy last saw
        # someone, which is already nearly due, not from the virtual turn-on.
        assert_state_stays(
            client,
            RAW_MULTI_RGB,
            lambda state: state["state"] == "on",
            "on until the finish time from latest_occupied_time",
            duration=max(0, cleared + 10 - time.monotonic()),
        )
        client.wait_state(
            RAW_MULTI_RGB,
            lambda state: state["state"] == "off",
            "off soon: gate_switch recalculated the finish time from "
            "latest_occupied_time",
            timeout=max(1, restarted_timer - time.monotonic()),
        )
        wait_machine_state(client, "idle", GATE_MODE_LIGHT)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    client.remove_entry(entry_id)
    wait_entity_absent(client, GATE_MODE_LIGHT)
    wait_entry_removed(client, entry_id, f"Temporary {schedule_mode} light")


def run_schedule_mode_scenarios(client: HomeAssistantClient) -> None:
    """Exercise follow and the three gate modes on a regular Virtual Light."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    assert_entry_loaded(client, schedule_entry_id)
    set_end_schedule(client, False)
    run_follow_mode_scenario(client)
    for schedule_mode in ("gate_turn_off", "gate_keep", "gate_switch"):
        run_gate_mode_scenario(client, schedule_mode)
    client.remove_entry(schedule_entry_id)
    wait_entity_absent(client, END_SCHEDULE)
    wait_entry_removed(client, schedule_entry_id, "Temporary end schedule")
    print(
        "PASS: follow, gate, gate_keep, and gate_switch behaved at both the window "
        "start and window end"
    )


def set_trigger_motion(client: HomeAssistantClient, on: bool) -> None:
    """Drive the occupancy source wrapped by the temporary trigger sensor."""
    state = "on" if on else "off"
    client.set_state(RAW_REMOVAL_MOTION, state)
    client.wait_state(
        TRIGGER_OCCUPANCY, lambda current: current["state"] == state, state
    )


def run_combined_and_maintain_scenarios(client: HomeAssistantClient) -> None:
    """Combined trigger/maintain occupancy, a maintain-held light, and dropout."""
    trigger_entry_id = create_virtual_occupancy(
        client, "E2E Trigger Occupancy", RAW_REMOVAL_MOTION, "e2e_trigger_occupancy"
    )
    combined_entry_id = create_entry(
        client,
        "combined_occupancy",
        {
            "name": "E2E Combined",
            "trigger_sensors": [TRIGGER_OCCUPANCY],
            "maintain_sensors": [VIRTUAL_TIMER_OCCUPANCY],
            "advanced": {"entity_id": "e2e_combined"},
        },
        "Combined occupancy",
    )
    light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Maintain",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 4,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": TRIGGER_OCCUPANCY,
                "maintain_occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_maintain"},
        },
        "Maintain light",
    )
    for entry_id in (trigger_entry_id, combined_entry_id, light_entry_id):
        assert_entry_loaded(client, entry_id)

    # A sensor in both maintain fields alone neither starts occupancy nor turns the
    # light on.
    set_timer_motion(client, True)
    assert_state_stays(
        client,
        COMBINED_OCCUPANCY,
        lambda state: state["state"] == "off",
        "off: a maintain sensor cannot start occupancy",
    )
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off: a maintain occupancy sensor never turns the light on",
    )

    # The trigger starts both; clearing it leaves that sensor holding.
    set_trigger_motion(client, True)
    client.wait_state(COMBINED_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", MAINTAIN_LIGHT)
    set_trigger_motion(client, False)
    assert_state_stays(
        client,
        COMBINED_OCCUPANCY,
        lambda state: state["state"] == "on",
        "on: the maintain sensor extends occupancy",
    )
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on past the timeout while the maintain occupancy sensor holds it",
        duration=5,
    )
    wait_machine_state(client, "occupied", MAINTAIN_LIGHT)

    # Both clear: the combined sensor clears and the light runs its timer.
    set_timer_motion(client, False)
    combined = client.wait_state(
        COMBINED_OCCUPANCY, lambda state: state["state"] == "off", "off"
    )
    if (
        combined["attributes"].get("latest_occupied_time") is None
        or combined["attributes"].get("last_clear_false_detection") is not False
    ):
        raise AssertionError(f"Combined clear was not a genuine visit: {combined}")
    constituents = [
        parse_ts(client.state(entity_id)["attributes"].get("latest_occupied_time"))
        for entity_id in (TRIGGER_OCCUPANCY, VIRTUAL_TIMER_OCCUPANCY)
    ]
    if parse_ts(combined["attributes"]["latest_occupied_time"]) != max(
        ts for ts in constituents if ts is not None
    ):
        raise AssertionError(
            f"Combined latest_occupied_time is not the constituents' max: {combined}"
        )
    wait_machine_state(client, "countdown", MAINTAIN_LIGHT)
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "off", "off", timeout=10
    )
    wait_machine_state(client, "idle", MAINTAIN_LIGHT)

    # Dropout: the only on constituent leaves the state machine.
    set_trigger_motion(client, True)
    client.wait_state(COMBINED_OCCUPANCY, lambda state: state["state"] == "on", "on")
    before = client.state(COMBINED_OCCUPANCY)["attributes"]["latest_occupied_time"]
    client.remove_entry(trigger_entry_id)
    wait_entity_absent(client, TRIGGER_OCCUPANCY)
    cleared = client.wait_state(
        COMBINED_OCCUPANCY,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("latest_occupied_time") != before
            and state["attributes"].get("last_clear_false_detection") is False
        ),
        "cleared with latest_occupied_time advanced to the dropout",
    )
    if cleared["attributes"].get("latest_occupied_time") is None:
        raise AssertionError(f"Dropout clear lost latest_occupied_time: {cleared}")

    client.set_state(RAW_REMOVAL_MOTION, "off")
    for entry_id, entity_id in (
        (light_entry_id, MAINTAIN_LIGHT),
        (combined_entry_id, COMBINED_OCCUPANCY),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")
    print("PASS: combined trigger/maintain occupancy, maintain hold, and dropout clear")


def command_data(state: dict[str, Any]) -> dict[str, Any]:
    """Return the payload most recently received by one testbed light."""
    command = state["attributes"].get("testbed_last_command") or {}
    return command.get("data") or {}


def has_color_command(data: dict[str, Any]) -> bool:
    """Return whether a native or canonical color field reached a member."""
    return any(
        key in data
        for key in (
            "hs_color",
            "rgb_color",
            "rgbw_color",
            "rgbww_color",
            "xy_color",
            "color_temp_kelvin",
        )
    )


def assert_multi_light_routing(client: HomeAssistantClient) -> None:
    """Prove that brightness, color, and transition reach only capable members."""
    client.call_service(
        "light",
        "turn_on",
        {
            "entity_id": VIRTUAL_MULTI_LIGHT,
            "brightness": 128,
            "hs_color": [120, 50],
            "transition": 2,
        },
    )
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: all(
            state["attributes"].get(key) is not None
            for key in (
                "last_on_virtual",
                "last_brightness_change_virtual",
                "last_color_change_virtual",
            )
        ),
        "recording the virtual turn-on, brightness, and color changes",
    )
    client.wait_state(
        RAW_MULTI_ON_OFF,
        lambda state: (
            state["state"] == "on"
            and command_data(state).get("brightness") is None
            and not has_color_command(command_data(state))
            and command_data(state).get("transition") is None
        ),
        "on without unsupported brightness, color, or transition",
    )
    client.wait_state(
        RAW_MULTI_DIMMER,
        lambda state: (
            state["state"] == "on"
            and command_data(state).get("brightness") == 128
            and not has_color_command(command_data(state))
            and command_data(state).get("transition") is None
        ),
        "on with brightness but no unsupported color or transition",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and command_data(state).get("brightness") == 128
            and list(command_data(state).get("rgb_color") or []) == [128, 255, 128]
            and command_data(state).get("transition") == 2
        ),
        "on with brightness, the converted color, and the transition",
    )

    client.call_service(
        "light", "turn_off", {"entity_id": VIRTUAL_MULTI_LIGHT, "transition": 1}
    )
    for entity_id in (RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER):
        client.wait_state(
            entity_id,
            lambda state: (
                state["state"] == "off"
                and command_data(state).get("transition") is None
            ),
            "off without an unsupported transition",
        )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "off" and command_data(state).get("transition") == 1
        ),
        "off with the forwarded transition",
    )


def assert_fuzzy_member_reporting(client: HomeAssistantClient) -> None:
    """Prove quantized, XY-reported member echoes are not read as a person's changes."""
    client.set_behavior(RAW_MULTI_RGB, brightness_levels=100, xy_color=True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: "xy" in state["attributes"].get("supported_color_modes", []),
        "offering XY color",
    )
    before = client.state(VIRTUAL_MULTI_LIGHT)["attributes"]
    client.call_service(
        "light",
        "turn_on",
        {"entity_id": VIRTUAL_MULTI_LIGHT, "brightness": 100, "hs_color": [120, 50]},
    )
    member = client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and abs(int(state["attributes"].get("brightness") or 0) - 100) <= 2
            and "xy_color" in command_data(state)
        ),
        "on near the requested brightness with the color delivered as XY",
    )
    rgb = list(member["attributes"].get("rgb_color") or [])
    if len(rgb) != 3 or any(
        abs(a - b) > 6 for a, b in zip(rgb, [128, 255, 128], strict=True)
    ):
        raise AssertionError(f"XY member did not report the requested color: {member}")
    assert_state_stays(
        client,
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("last_brightness_change_physical")
            == before.get("last_brightness_change_physical")
            and state["attributes"].get("last_color_change_physical")
            == before.get("last_color_change_physical")
        ),
        "active without reading the fuzzy echo as a person's change",
        duration=2,
    )
    client.call_service("light", "turn_off", {"entity_id": VIRTUAL_MULTI_LIGHT})
    wait_multi_members_off(client)
    client.set_behavior(RAW_MULTI_RGB, brightness_levels=0, xy_color=False)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: "rgb" in state["attributes"].get("supported_color_modes", []),
        "offering RGB again",
    )


def prepare_multi_light_restart(client: HomeAssistantClient) -> None:
    """Verify full capabilities, then persist one unavailable RGB member."""
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            set(state["attributes"].get("supported_color_modes", [])) == {"hs"}
            and int(state["attributes"].get("supported_features", 0)) > 0
        ),
        "offering the mixed group's color capabilities and transition support",
    )
    assert_multi_light_routing(client)
    assert_fuzzy_member_reporting(client)

    client.set_available(RAW_MULTI_RGB, False)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "unavailable",
        "unavailable",
    )
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            state["state"] == "off"
            and set(state["attributes"].get("supported_color_modes", [])) == {"hs"}
            and int(state["attributes"].get("supported_features", 0)) > 0
        ),
        "off while retaining last-known capabilities before restart",
    )


def verify_and_remove_multi_light(client: HomeAssistantClient) -> None:
    """Check post-restart capabilities, recover routing, and remove the fixture."""
    entries = client.molight_entries()
    matches = [entry for entry in entries if entry.get("title") == "E2E Multi"]
    if len(matches) != 1 or matches[0].get("state") != "loaded":
        raise AssertionError(f"Expected one loaded E2E Multi entry: {matches}")
    entry_id = matches[0]["entry_id"]

    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "unavailable",
        "persisted unavailable",
    )
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            state["state"] == "off"
            and set(state["attributes"].get("supported_color_modes", []))
            == {"brightness"}
            and int(state["attributes"].get("supported_features", 0)) == 0
        ),
        "settled off with the available members' brightness-only capabilities",
        timeout=WAIT_TIMEOUT,
    )

    client.set_available(RAW_MULTI_RGB, True)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "recovered")
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            state["state"] == "off"
            and set(state["attributes"].get("supported_color_modes", [])) == {"hs"}
            and int(state["attributes"].get("supported_features", 0)) > 0
        ),
        "offering recovered color capabilities and transition support",
    )
    assert_multi_light_routing(client)

    client.remove_entry(entry_id)
    wait_entry_removed(client, entry_id, "Temporary multi-light")
    print("PASS: mixed light capabilities, routing, restart, and recovery")


def wait_remote_action(
    client: HomeAssistantClient,
    action: str,
    click: str,
    event_type: str,
    sensor: str = REMOTE_LAST_ACTION,
) -> dict[str, Any]:
    """Wait for the remote's Last Action sensor to record one binding."""
    return client.wait_state(
        sensor,
        lambda state: (
            state["state"] == action
            and state["attributes"].get("button") == EVENT_BUTTON
            and state["attributes"].get("click") == click
            and state["attributes"].get("event_type") == event_type
        ),
        f"recording {action} from a {click} click",
    )


def wait_multi_members_off(client: HomeAssistantClient) -> None:
    """Wait for the remote's target light and its available members to report off."""
    client.wait_state(VIRTUAL_MULTI_LIGHT, lambda state: state["state"] == "off", "off")
    for entity_id in (RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB):
        state = client.state(entity_id)
        if state["state"] != "unavailable":
            client.wait_state(entity_id, lambda item: item["state"] == "off", "off")


def turn_off_multi_members(client: HomeAssistantClient) -> None:
    """Return the remote's temporary target light and its available members to off."""
    client.call_service("light", "turn_off", {"entity_id": VIRTUAL_MULTI_LIGHT})
    wait_multi_members_off(client)


def create_preset_remote(
    client: HomeAssistantClient, bindings: dict[str, dict[str, Any]]
) -> str:
    """Create a temporary remote on the multi light with the given bindings."""
    return create_entry(
        client,
        "remote",
        {
            "name": "E2E Preset Remote",
            "target_lights": [VIRTUAL_MULTI_LIGHT],
            "brightness_step": 20,
            **EMPTY_REMOTE_SECTIONS,
            **bindings,
        },
        "Preset remote",
    )


def wait_multi_brightness(client: HomeAssistantClient, brightness: int) -> None:
    """Wait for the multi light and its dimmer member to show one brightness."""
    for entity_id in (VIRTUAL_MULTI_LIGHT, RAW_MULTI_DIMMER):
        client.wait_state(
            entity_id,
            lambda state: (
                state["state"] == "on"
                and state["attributes"].get("brightness") == brightness
            ),
            f"on at brightness {brightness}",
        )


def remove_preset_remote(client: HomeAssistantClient, entry_id: str) -> None:
    client.remove_entry(entry_id)
    wait_entity_absent(client, PRESET_REMOTE_LAST_ACTION)
    wait_entry_removed(client, entry_id, "Temporary preset remote")


def run_remote_step_and_preset_scenarios(client: HomeAssistantClient) -> None:
    """Brightness steps by the configured percent; presets apply their values."""
    entry_id = create_preset_remote(
        client,
        {
            "brightness_down": {"brightness_down_buttons_single": [EVENT_BUTTON]},
            "preset_1": {
                "preset_1_buttons_double": [EVENT_BUTTON],
                "preset_1_brightness": 40,
                "preset_1_rgb_color": [0, 0, 255],
            },
        },
    )
    assert_entry_loaded(client, entry_id)
    turn_off_multi_members(client)
    client.call_service(
        "light", "turn_on", {"entity_id": VIRTUAL_MULTI_LIGHT, "brightness": 128}
    )
    wait_multi_brightness(client, 128)
    # HA steps in whole percent of the current brightness: 50 % -> 30 % -> 10 % -> off.
    for expected in (pct(30), pct(10)):
        client.fire_event(EVENT_BUTTON, "short_release")
        wait_remote_action(
            client,
            "brightness_down",
            "single",
            "short_release",
            PRESET_REMOTE_LAST_ACTION,
        )
        wait_multi_brightness(client, expected)
    client.fire_event(EVENT_BUTTON, "short_release")
    wait_multi_members_off(client)  # stepping below the minimum turns it off

    client.fire_event(EVENT_BUTTON, "multi_press_2")
    wait_remote_action(
        client, "preset_1", "double", "multi_press_2", PRESET_REMOTE_LAST_ACTION
    )
    wait_multi_brightness(client, pct(40))
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(40)
            and list(state["attributes"].get("rgb_color") or []) == [0, 0, 255]
        ),
        "on at the preset brightness and RGB color",
    )
    turn_off_multi_members(client)
    remove_preset_remote(client, entry_id)

    entry_id = create_preset_remote(
        client,
        {
            "preset_2": {
                "preset_2_buttons_single": [EVENT_BUTTON],
                "preset_2_brightness": 70,
                "preset_2_color_temp": 3000,
            },
            "brightness_up": {"brightness_up_buttons_double": [EVENT_BUTTON]},
        },
    )
    assert_entry_loaded(client, entry_id)
    client.fire_event(EVENT_BUTTON, "short_release")
    wait_remote_action(
        client, "preset_2", "single", "short_release", PRESET_REMOTE_LAST_ACTION
    )
    wait_multi_brightness(client, pct(70))
    member = client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(70)
            and state["attributes"].get("rgb_color") is not None
        ),
        "on at the preset brightness with a converted color temperature",
    )
    red, _green, blue = member["attributes"]["rgb_color"]
    if not red > blue:
        raise AssertionError(f"3000 K preset did not read as a warm color: {member}")
    client.fire_event(EVENT_BUTTON, "multi_press_2")
    wait_remote_action(
        client, "brightness_up", "double", "multi_press_2", PRESET_REMOTE_LAST_ACTION
    )
    wait_multi_brightness(client, pct(90))
    turn_off_multi_members(client)
    client.fire_event(EVENT_BUTTON, "multi_press_2")
    wait_multi_brightness(client, 51)  # stepping up from off turns on one step dim
    turn_off_multi_members(client)
    remove_preset_remote(client, entry_id)
    print(
        "PASS: remote brightness steps are exact and presets apply brightness and color"
    )


def exercise_created_remote(client: HomeAssistantClient) -> None:
    """Exercise the remote's initial on-single and off-double bindings."""
    turn_off_multi_members(client)
    client.fire_event(EVENT_BUTTON, "short_release")
    wait_remote_action(client, "turn_on", "single", "short_release")
    client.wait_state(VIRTUAL_MULTI_LIGHT, lambda state: state["state"] == "on", "on")

    client.fire_event(EVENT_BUTTON, "multi_press_2")
    wait_remote_action(client, "turn_off", "double", "multi_press_2")
    wait_multi_members_off(client)


def exercise_edited_remote(client: HomeAssistantClient) -> None:
    """Exercise edited brightness-single and toggle-double bindings."""
    turn_off_multi_members(client)
    client.fire_event(EVENT_BUTTON, "short_release")
    wait_remote_action(client, "brightness_up", "single", "short_release")
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            state["state"] == "on"
            and 1 <= int(state["attributes"].get("brightness", 0)) <= 52
        ),
        "on at one 20-percent brightness step",
    )
    client.wait_state(
        RAW_MULTI_DIMMER,
        lambda state: (
            state["state"] == "on"
            and 1 <= int(state["attributes"].get("brightness", 0)) <= 52
        ),
        "receiving the remote brightness step",
    )

    client.fire_event(EVENT_BUTTON, "multi_press_2")
    wait_remote_action(client, "toggle", "double", "multi_press_2")
    wait_multi_members_off(client)
    client.fire_event(EVENT_BUTTON, "multi_press_2")
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: state["state"] == "on",
        "on again after a second toggle double click",
    )
    turn_off_multi_members(client)


def prepare_current_remote(client: HomeAssistantClient) -> str:
    """Create, exercise, edit, and persist the current-release remote."""
    entry_id = create_remote(client)
    wait_entry_loaded(client, entry_id)
    client.wait_state(REMOTE_LAST_ACTION, lambda _state: True, "available")
    exercise_created_remote(client)

    edit_remote(client, entry_id)
    wait_entry_loaded(client, entry_id)
    client.wait_state(
        REMOTE_LAST_ACTION,
        lambda state: (
            state["state"] == "unknown"
            and state["attributes"].get("friendly_name")
            == "E2E Remote Edited Last Action"
        ),
        "reloaded with its edited name and a fresh diagnostic state",
    )
    exercise_edited_remote(client)
    print("PASS: current remote creation, editing, events, and diagnostics")
    return entry_id


def verify_current_remote_after_restart(
    client: HomeAssistantClient, entry_id: str, restart_kind: str
) -> None:
    """Verify edited bindings rebuild without replaying a stale action."""
    wait_entry_loaded(client, entry_id)
    client.wait_state(
        REMOTE_LAST_ACTION,
        lambda state: state["state"] == "unknown",
        f"starting without a stale action after {restart_kind}",
        timeout=WAIT_TIMEOUT,
    )
    if client.device_ids(REMOTE_LAST_ACTION) == [None]:
        raise AssertionError("The remote's Last Action sensor is on no device")
    assert_state_stays(
        client,
        VIRTUAL_MULTI_LIGHT,
        lambda state: state["state"] == "off",
        f"off without a replayed button event after {restart_kind}",
    )
    exercise_edited_remote(client)


def finish_current_remote_target_light_cleanup(
    client: HomeAssistantClient, entry_id: str
) -> None:
    """Prove target removal makes the surviving remote inert, then remove it."""
    wait_entry_loaded(client, entry_id)
    wait_entity_absent(client, VIRTUAL_MULTI_LIGHT)
    client.wait_state(
        REMOTE_LAST_ACTION,
        lambda state: state["state"] == "unknown",
        "reloaded without its removed target",
    )

    client.fire_event(EVENT_BUTTON, "short_release")
    assert_state_stays(
        client,
        REMOTE_LAST_ACTION,
        lambda state: state["state"] == "unknown",
        "inert after its target is removed",
    )
    for entity_id in (RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB):
        assert_state_stays(
            client,
            entity_id,
            lambda state: state["state"] == "off",
            "off after an event from the targetless remote",
            duration=0.5,
        )

    client.remove_entry(entry_id)
    wait_entity_absent(client, REMOTE_LAST_ACTION)
    wait_entry_removed(client, entry_id, "Temporary current-release remote")
    print("PASS: remote bindings survived restarts and target cleanup was clean")


def prepare_removal_reference_cleanup(client: HomeAssistantClient) -> dict[str, str]:
    """Remove a referenced sensor and prove its surviving light reloads cleanly."""
    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.call_service("light", "turn_off", {"entity_id": RAW_TIMER_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    sensor_entry_id = create_virtual_occupancy(
        client, "E2E Removed Occupancy", RAW_REMOVAL_MOTION, "e2e_removed_occupancy"
    )
    light_entry_id = create_removal_light(client)
    wait_entry_loaded(client, sensor_entry_id)
    wait_entry_loaded(client, light_entry_id)

    client.set_state(RAW_REMOVAL_MOTION, "on")
    client.wait_state(REMOVAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(50)
        ),
        "on through the sensor reference",
    )
    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.wait_state(REMOVAL_OCCUPANCY, lambda state: state["state"] == "off", "off")
    client.call_service("light", "turn_off", {"entity_id": REMOVAL_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    client.remove_entry(sensor_entry_id)
    wait_entity_absent(client, REMOVAL_OCCUPANCY)
    wait_entry_loaded(client, light_entry_id)
    client.wait_state(REMOVAL_LIGHT, lambda state: state["state"] == "off", "reloaded")
    wait_entry_removed(client, sensor_entry_id, "Removed sensor")

    client.set_state(RAW_REMOVAL_MOTION, "on")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the removed sensor's source turns on",
    )

    snapshot = {
        "sensor_entry_id": sensor_entry_id,
        "light_entry_id": light_entry_id,
    }
    print("PASS: sensor removal cleaned its surviving light's live reference")
    return snapshot


def verify_removal_reference_cleanup(
    client: HomeAssistantClient, snapshot: dict[str, str], restart_kind: str
) -> None:
    """Prove that a removed sensor and its reference stay gone after a restart."""
    entries = client.molight_entries()
    if any(entry["entry_id"] == snapshot["sensor_entry_id"] for entry in entries):
        raise AssertionError(
            f"Removed sensor resurrected after {restart_kind}: {entries}"
        )
    wait_entry_loaded(client, snapshot["light_entry_id"])
    wait_entity_absent(client, REMOVAL_OCCUPANCY)
    client.wait_state(
        REMOVAL_LIGHT,
        lambda state: state["state"] == "off",
        f"off after {restart_kind}",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        RAW_REMOVAL_MOTION,
        lambda state: state["state"] == "on",
        f"persisted on after {restart_kind}",
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        f"off without a resurrected reference after {restart_kind}",
    )
    assert_removal_storage_clean(snapshot)


def finish_removal_reference_cleanup(
    client: HomeAssistantClient, snapshot: dict[str, str]
) -> None:
    """Verify post-restart cleanup, then remove the surviving temporary light."""
    verify_removal_reference_cleanup(client, snapshot, "a full container restart")

    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.set_state(RAW_REMOVAL_MOTION, "on")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the removed source is toggled post-restart",
    )
    client.set_state(RAW_REMOVAL_MOTION, "off")

    client.remove_entry(snapshot["light_entry_id"])
    wait_entity_absent(client, REMOVAL_LIGHT)
    wait_entry_removed(
        client, snapshot["light_entry_id"], "Temporary removal-test light"
    )
    print("PASS: removed sensor and reference stayed absent across storage restart")


def assert_entry_loaded(client: HomeAssistantClient, entry_id: str) -> None:
    """Assert a particular MoLight config entry is still loaded."""
    entries = client.molight_entries()
    matches = [entry for entry in entries if entry["entry_id"] == entry_id]
    if len(matches) != 1 or matches[0].get("state") != "loaded":
        raise AssertionError(f"MoLight entry is not loaded: {matches}")


def save_fixtures(fixtures: dict[str, Any]) -> None:
    """Record the fixture entries a phase leaves behind for later phases."""
    FIXTURES_SNAPSHOT.write_text(json.dumps(fixtures, indent=2, sort_keys=True) + "\n")


def load_fixtures() -> dict[str, Any]:
    """Read the fixture entries recorded by the previous phase."""
    return json.loads(FIXTURES_SNAPSHOT.read_text())


def expect_fixtures_loaded(client: HomeAssistantClient) -> dict[str, Any]:
    """Require exactly the recorded fixture entries to be loaded."""
    fixtures = load_fixtures()
    wait_entries_loaded(client, set(fixtures["entries"].values()))
    return fixtures


def wait_entries_loaded(
    client: HomeAssistantClient, expected_ids: set[str], timeout: float = WAIT_TIMEOUT
) -> list[dict[str, Any]]:
    """Wait for startup to finish loading an exact set of MoLight entries."""
    deadline = time.monotonic() + timeout
    entries: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        entries = client.molight_entries()
        if {entry["entry_id"] for entry in entries} == expected_ids and all(
            entry.get("state") == "loaded" for entry in entries
        ):
            return entries
        time.sleep(0.2)
    raise AssertionError(
        f"MoLight entries did not load as the expected set {sorted(expected_ids)}:"
        f" {entries}"
    )


def wait_entry_loaded(
    client: HomeAssistantClient, entry_id: str, timeout: float = WAIT_TIMEOUT
) -> dict[str, Any]:
    """Wait for one config entry to finish a reload without constraining peers."""
    deadline = time.monotonic() + timeout
    matches: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        matches = [
            entry for entry in client.molight_entries() if entry["entry_id"] == entry_id
        ]
        if len(matches) == 1 and matches[0].get("state") == "loaded":
            return matches[0]
        time.sleep(0.2)
    raise AssertionError(f"MoLight entry did not finish loading: {matches}")


def wait_entity_absent(
    client: HomeAssistantClient, entity_id: str, timeout: float = 20
) -> None:
    """Wait until Home Assistant returns 404 for a removed entity."""
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        try:
            last = client.state(entity_id)
        except ApiError as err:
            if err.status == 404:
                return
            raise
        time.sleep(0.2)
    raise AssertionError(f"Removed entity remained in Home Assistant: {last}")


def wait_entry_removed(
    client: HomeAssistantClient, entry_id: str, description: str, timeout: float = 20
) -> None:
    """Wait until a removed config entry disappears from the live API."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(entry["entry_id"] != entry_id for entry in client.molight_entries()):
            return
        time.sleep(0.2)
    raise AssertionError(f"{description} config entry was not removed")


def stored_config_entries() -> list[dict[str, Any]]:
    """Read Home Assistant's persisted config-entry records.

    HA rewrites the file on every change, so a read can land on a missing or
    half-written file; retry briefly rather than fail on that instant.
    """
    deadline = time.monotonic() + 5
    while True:
        try:
            payload = json.loads(CONFIG_ENTRIES_STORAGE.read_text())
            return payload["data"]["entries"]
        except (FileNotFoundError, json.JSONDecodeError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)


def assert_removal_storage_clean(snapshot: dict[str, str]) -> None:
    """Assert the removed entry and the light's reference to it are absent on disk."""
    entries = stored_config_entries()
    if any(entry["entry_id"] == snapshot["sensor_entry_id"] for entry in entries):
        raise AssertionError("Removed sensor config entry remained in storage")
    matches = [
        entry for entry in entries if entry["entry_id"] == snapshot["light_entry_id"]
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"Surviving removal-test light missing from storage: {matches}"
        )
    # HA retains the entry's immutable original data; non-empty options fully
    # replace it at runtime and are where reference cleanup is persisted.
    cfg = matches[0]["options"] or matches[0]["data"]
    if REMOVAL_OCCUPANCY in json.dumps(cfg, sort_keys=True):
        raise AssertionError(
            f"Removed sensor reference remained in the entry settings: {cfg}"
        )


def wait_stored_entry(
    entry_id: str,
    predicate: Callable[[dict[str, Any]], bool],
    description: str,
    timeout: float = 20,
) -> dict[str, Any]:
    """Poll persisted config entries until one's entry settings match."""
    deadline = time.monotonic() + timeout
    cfg: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        for entry in stored_config_entries():
            if entry["entry_id"] == entry_id:
                cfg = entry["options"] or entry["data"]
        if cfg is not None and predicate(cfg):
            return cfg
        time.sleep(0.2)
    raise AssertionError(
        f"Entry settings of {entry_id} never became {description}; last={cfg}"
    )


def assert_subset(actual: dict[str, Any], expected: dict[str, Any], what: str) -> None:
    """Assert every expected key is stored with the expected value."""
    mismatched = {
        key: (value, actual.get(key))
        for key, value in expected.items()
        if actual.get(key) != value
    }
    if mismatched:
        raise AssertionError(f"{what} differ (expected, stored): {mismatched}")


def assert_converted_to_regular(
    entry_id: str, schedule_sensor: str, schedule_mode: str, settings: dict[str, Any]
) -> None:
    """Assert a converted entry stores the inside settings as a schedule-gated light."""
    cfg = wait_stored_entry(
        entry_id,
        lambda cfg: cfg.get("entity_type") == "light",
        "a regular Virtual Light",
    )
    assert_subset(
        cfg,
        {
            **settings,
            "schedule_sensor": schedule_sensor,
            "schedule_mode": schedule_mode,
        },
        "Converted light settings",
    )
    leftovers = [
        key
        for key in ("outside_schedule_settings", "inside_schedule_settings")
        if key in cfg
    ]
    if leftovers:
        raise AssertionError(f"Converted light kept settings set sections: {leftovers}")


def assert_converted_to_scheduled(
    entry_id: str,
    schedule_sensor: str,
    schedule_end_action: str,
    settings: dict[str, Any],
) -> None:
    """Assert a converted entry keeps old settings inside and strips inputs outside."""
    cfg = wait_stored_entry(
        entry_id,
        lambda cfg: cfg.get("entity_type") == "scheduled_light",
        "a Virtual Scheduled Light",
    )
    assert_subset(
        cfg,
        {
            "schedule_sensor": schedule_sensor,
            "schedule_end_action": schedule_end_action,
        },
        "Converted light schedule settings",
    )
    assert_subset(
        cfg.get("inside_schedule_settings", {}),
        settings,
        "Converted inside settings",
    )
    outside = cfg.get("outside_schedule_settings", {})
    retained = {
        key: value
        for key, value in settings.items()
        if key not in CONVERSION_INPUT_KEYS
    }
    assert_subset(outside, retained, "Converted outside settings")
    inputs = [key for key in CONVERSION_INPUT_KEYS if key in outside]
    if inputs:
        raise AssertionError(
            f"Converted outside settings kept automatic inputs: {inputs}"
        )


def assert_state_stays(
    client: HomeAssistantClient,
    entity_id: str,
    predicate: Callable[[dict[str, Any]], bool],
    description: str,
    duration: float = 1.5,
) -> None:
    """Assert an entity continuously avoids an unwanted delayed state change."""
    deadline = time.monotonic() + duration
    last: dict[str, Any] | None = None
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            last = client.state(entity_id)
        except REQUEST_ERRORS as err:
            if not poll_tolerates(err, missing_ok=False):
                raise
            last_error = err
            time.sleep(0.2)
            continue
        if not predicate(last):
            raise AssertionError(
                f"Expected {entity_id} to stay {description}; observed {last}"
            )
        time.sleep(0.2)
    if last is None:
        raise AssertionError(
            f"Never observed {entity_id} while checking it stays {description}"
            f"; last error: {last_error}"
        )


def finish_creation(result: dict[str, Any], description: str) -> str:
    """Return a newly-created entry id or fail with the whole flow result."""
    if result.get("type") != "create_entry":
        raise AssertionError(f"{description} creation failed: {result}")
    return result["result"]["entry_id"]


def create_base_fixtures(client: HomeAssistantClient) -> dict[str, str]:
    """Create the shared fixtures every restart phase relies on."""
    fixtures: dict[str, str] = {
        "schedule": create_virtual_schedule(client),
        "occupancy": create_virtual_occupancy(client),
        "timer_occupancy": create_virtual_occupancy(
            client, "E2E Timer Occupancy", RAW_TIMER_MOTION, "e2e_timer_occupancy"
        ),
        "illuminance": create_virtual_illuminance(client),
    }
    fixtures["light"] = create_scheduled_light(client)
    assert_entry_loaded(client, fixtures["light"])
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)
    checkpoint(
        "schedule, occupancy, illuminance, and Virtual Scheduled Light fixtures created"
    )
    return fixtures


def run_bootstrap() -> None:
    """Create the base fixtures on a fresh HA for the independent restart lane."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "available")
    fixtures = create_base_fixtures(client)
    save_fixtures({"entries": fixtures, "removed_sensor": None})
    print("PASS: base fixtures created for the restart lane")


def run_primary() -> None:
    """Run creation, behavior, editing, conversion, and core-restart checks."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "available")

    fixtures = create_base_fixtures(client)
    light_entry_id = fixtures["light"]
    run_inverted_schedule_scenario(client)
    run_config_flow_rejections(client)
    run_discovery_scenarios(client)
    run_assign_scenarios(client)
    run_illuminance_and_door_scenarios(client)
    checkpoint(
        "illuminance Gate only/Control and door On open/Open & close behavior "
        "per settings set"
    )
    run_sensor_briefly_unavailable_scenarios(client)

    reset_trigger(client)
    client.call_service(
        "select",
        "select_option",
        {"entity_id": SOURCE_SELECT, "option": "Focus"},
    )
    trigger_and_assert(client, pct(30), "Focus")

    reset_trigger(client)
    client.set_available(SOURCE_SELECT, False)
    trigger_and_assert(client, pct(30), "Cozy", source="fixed")
    reset_trigger(client)
    client.set_available(SOURCE_SELECT, True)
    # An option source value that the select entity does not offer also falls back
    # to the fixed/fallback option.
    client.set_state(SOURCE_SELECT, "Party")
    trigger_and_assert(client, pct(30), "Cozy", source="fixed")
    reset_trigger(client)
    # With the select entity unavailable no option can be resolved: MoLight
    # warns (allow-listed) and still turns the lights on.
    client.set_available(TURN_ON_SELECT, False)
    client.wait_state(
        TURN_ON_SELECT, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(
        RAW_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(30)
        ),
        "on without a resolvable turn-on selection",
    )
    client.set_available(TURN_ON_SELECT, True)
    reset_trigger(client)
    # A physical member turn-on applies no selection at all.
    client.call_service(
        "select", "select_option", {"entity_id": TURN_ON_SELECT, "option": "Night"}
    )
    client.wait_state(TURN_ON_SELECT, lambda state: state["state"] == "Night", "Night")
    selection_before = client.state(VIRTUAL_LIGHT)["attributes"].get(
        "last_turn_on_selection_option"
    )
    client.set_state(RAW_LIGHT, "on", {"brightness": 100})
    wait_machine_state(client, "active")
    assert_state_stays(
        client,
        TURN_ON_SELECT,
        lambda state: state["state"] == "Night",
        "untouched: a physical turn-on applies no selection",
    )
    if (
        client.state(VIRTUAL_LIGHT)["attributes"].get("last_turn_on_selection_option")
        != selection_before
    ):
        raise AssertionError("A physical turn-on was recorded as a selection turn-on")
    reset_trigger(client)
    checkpoint(
        "turn-on selection follows its option source entity, falls back when that "
        "is unavailable or unmatched, warns without its select entity, ignores "
        "physical turn-ons"
    )
    client.call_service(
        "select",
        "select_option",
        {"entity_id": SOURCE_SELECT, "option": "Night"},
    )

    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    trigger_and_assert(client, pct(80), "Night")
    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)
    checkpoint("settings sets switch with the schedule's source")

    edit_scheduled_light(client, light_entry_id)
    assert_entry_loaded(client, light_entry_id)
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("friendly_name") == "E2E Scheduled Edited"
        ),
        "renamed without changing entity ID",
    )
    checkpoint("options edit renamed the light without changing its entity ID")

    convert_light(client, "convert_to_regular", "confirm_convert_to_regular")
    assert_entry_loaded(client, light_entry_id)
    assert_converted_to_regular(
        light_entry_id, VIRTUAL_SCHEDULE, "gate_keep", SCHEDULED_INSIDE_SETTINGS
    )
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: "active_settings" not in state["attributes"],
        "a regular Virtual Light after conversion",
    )
    reset_trigger(client)
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off outside the window: the converted light kept its schedule gate",
    )
    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    trigger_and_assert(client, pct(80), "Night")
    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")

    checkpoint(
        "converted to a gate_keep light: settings stored, gated outside, lit inside"
    )

    convert_light(client, "convert_to_scheduled", "confirm_convert_to_scheduled")
    assert_entry_loaded(client, light_entry_id)
    assert_converted_to_scheduled(
        light_entry_id, VIRTUAL_SCHEDULE, "keep", SCHEDULED_INSIDE_SETTINGS
    )
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)
    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off: conversion left the outside settings without an occupancy input",
    )

    client.set_behavior(RAW_LIGHT, latency=0.5, report_steps=True, transition_steps=3)
    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    before = client.state(VIRTUAL_LIGHT)["attributes"]
    trigger_and_assert(client, pct(80), "Night")
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "occupied"
            and state["attributes"].get("last_brightness_change_physical")
            == before.get("last_brightness_change_physical")
        ),
        "occupied without reading its own stepwise fade as a physical dim",
        duration=2.5,
    )
    client.set_behavior(RAW_LIGHT, latency=0, report_steps=False, transition_steps=0)
    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    checkpoint("automatic fade on a slow, stepwise-reporting bulb")

    reset_trigger(client)
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    trigger_and_assert(client, pct(80), "Night")

    checkpoint(
        "converted back to a Virtual Scheduled Light: settings stored, "
        "outside settings inert"
    )

    removal_snapshot = prepare_removal_reference_cleanup(client)
    fixtures["removal_light"] = removal_snapshot["light_entry_id"]
    multi_entry_id = create_multi_light(client)
    assert_entry_loaded(client, multi_entry_id)
    fixtures["multi"] = multi_entry_id
    run_remote_step_and_preset_scenarios(client)
    remote_entry_id = prepare_current_remote(client)
    fixtures["remote"] = remote_entry_id
    prepare_multi_light_restart(client)

    client.restart_core()
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("active_settings") == ACTIVE_SETTINGS_INSIDE
        ),
        "restored inside the active schedule after a core restart",
        timeout=WAIT_TIMEOUT,
    )
    assert_entry_loaded(client, light_entry_id)
    assert_entry_loaded(client, multi_entry_id)
    client.wait_state(
        VIRTUAL_MULTI_LIGHT,
        lambda state: (
            state["state"] == "off"
            and set(state["attributes"].get("supported_color_modes", []))
            == {"brightness"}
        ),
        "restored with its RGB member unavailable after a core restart",
        timeout=WAIT_TIMEOUT,
    )
    verify_current_remote_after_restart(
        client, remote_entry_id, "a Home Assistant core restart"
    )
    verify_removal_reference_cleanup(
        client, removal_snapshot, "a Home Assistant core restart"
    )
    checkpoint(
        "core restart restored the Virtual Scheduled Light, multi light, remote, "
        "and cleanup"
    )
    save_fixtures(
        {"entries": fixtures, "removed_sensor": removal_snapshot["sensor_entry_id"]}
    )
    print("PASS: live creation, behavior, options, conversion, and core restart")


def run_browser_prepare() -> None:
    """Prepare the minimal persisted fixture needed by the browser smoke test."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    client.finish_onboarding()
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "available")
    # Off, so the smoke test knows which settings its Virtual Scheduled Light uses.
    client.set_state(RAW_SCHEDULE, "off")
    create_virtual_schedule(client)
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    print("PASS: browser fixture and owner account are ready")


def run_container_restart_verification() -> None:
    """Verify the persisted fixture and MoLight's restored state after the restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    fixtures = expect_fixtures_loaded(client)
    entries: dict[str, str] = fixtures["entries"]
    verify_current_remote_after_restart(
        client, entries["remote"], "a full container restart"
    )
    verify_and_remove_multi_light(client)
    finish_current_remote_target_light_cleanup(client, entries["remote"])
    finish_removal_reference_cleanup(
        client,
        {
            "sensor_entry_id": fixtures["removed_sensor"],
            "light_entry_id": entries["removal_light"],
        },
    )
    client.wait_state(
        RAW_SCHEDULE, lambda state: state["state"] == "on", "persisted on"
    )
    client.wait_state(RAW_MOTION, lambda state: state["state"] == "on", "persisted on")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("active_settings") == ACTIVE_SETTINGS_INSIDE
        ),
        "on with the inside settings",
    )
    client.wait_state(
        RAW_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(80)
        ),
        f"persisted on at brightness {pct(80)}",
    )
    removed = {"multi", "remote", "removal_light"}
    fixtures["entries"] = {
        name: entry_id for name, entry_id in entries.items() if name not in removed
    }
    wait_entries_loaded(client, set(fixtures["entries"].values()))
    save_fixtures(fixtures)
    print("PASS: state and entries survived a full container restart")


def run_unavailable_light_prepare() -> None:
    """Persist an unavailable physical light for the next container restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.wait_state(VIRTUAL_LIGHT, lambda _state: True, "loaded")

    reset_trigger(client)
    client.set_available(RAW_LIGHT, False)
    client.wait_state(
        RAW_LIGHT, lambda state: state["state"] == "unavailable", "unavailable"
    )
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: state["state"] == "off",
        "off when its physical member disappears",
    )
    print("PASS: unavailable physical-light startup fixture prepared")


def run_unavailable_light_recovery() -> None:
    """Recover an unreadable member, then prepare unavailable sensors."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.wait_state(
        RAW_LIGHT, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: state["state"] == "off",
        "off after unreadable-member startup",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        VIRTUAL_LIGHT,
        lambda state: (
            state["state"] == "off"
            and "hs" not in state["attributes"].get("supported_color_modes", [])
        ),
        "off without offering color before its member reports",
    )

    client.set_available(RAW_LIGHT, True)
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "recovered off")
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            "hs" in state["attributes"].get("supported_color_modes", [])
            and int(state["attributes"].get("supported_features", 0)) > 0
        ),
        "offering recovered color capabilities and transition support",
    )
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off after capability recovery",
    )

    client.set_state(RAW_MOTION, "off")
    client.set_state(RAW_SCHEDULE, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "off", "off")
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    client.set_available(RAW_MOTION, False)
    client.set_available(RAW_SCHEDULE, False)
    client.wait_state(
        RAW_MOTION, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.wait_state(
        VIRTUAL_SCHEDULE,
        lambda state: state["state"] == "unavailable",
        "unavailable",
    )
    print("PASS: late light capabilities recovered and the light stayed off")


def run_unavailable_sensors_motion_first() -> None:
    """Recover occupancy before schedule, then prepare the reverse order."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.wait_state(
        RAW_MOTION, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.wait_state(
        VIRTUAL_SCHEDULE,
        lambda state: state["state"] == "unavailable",
        "unavailable",
    )
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off during unavailable-sensor startup",
    )

    client.set_available(RAW_MOTION, True)
    client.wait_state(
        RAW_MOTION, lambda state: state["state"] == "off", "recovered off"
    )
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "off", "off")
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off after occupancy recovers off",
    )

    client.set_available(RAW_SCHEDULE, True)
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_active_settings(client, ACTIVE_SETTINGS_INSIDE)
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "off",
        "off after the same schedule window recovers",
    )

    client.set_state(RAW_MOTION, "on")
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "on", "on")
    # A recovery inside the clear-after-unavailable timeout cancels the clear.
    client.set_available(RAW_MOTION, False)
    client.set_available(RAW_MOTION, True)
    assert_state_stays(
        client,
        VIRTUAL_OCCUPANCY,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("last_clear_unavailable") is False
        ),
        "on: a recovery inside the clear-after-unavailable timeout cancelled the clear",
        duration=2,
    )
    # A source that stays unavailable clears after the timeout, flagged as such,
    # with latest_occupied_time advanced rather than a false-detection verdict.
    client.set_available(RAW_MOTION, False)
    client.wait_state(
        VIRTUAL_OCCUPANCY,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("last_clear_unavailable") is True
            and state["attributes"].get("last_clear_false_detection") is False
            and state["attributes"].get("latest_occupied_time") is not None
        ),
        "cleared by the clear-after-unavailable timeout",
    )
    client.set_available(RAW_SCHEDULE, False)
    client.set_state(RAW_MOTION, "off")
    client.set_state(RAW_SCHEDULE, "off")
    client.wait_state(
        RAW_MOTION, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.wait_state(
        VIRTUAL_SCHEDULE,
        lambda state: state["state"] == "unavailable",
        "unavailable",
    )
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "on",
        "on while both sources go unavailable again (no false turn-off)",
    )
    print("PASS: motion-first recovery caused no replay or false schedule boundary")


def run_unavailable_sensors_schedule_first() -> None:
    """Recover a missed schedule end before occupancy without turning off."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.wait_state(
        RAW_MOTION, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.wait_state(
        VIRTUAL_SCHEDULE,
        lambda state: state["state"] == "unavailable",
        "unavailable",
    )
    client.wait_state(
        VIRTUAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("active_settings") == ACTIVE_SETTINGS_INSIDE
        ),
        "restored on with its last known active settings",
        timeout=WAIT_TIMEOUT,
    )

    client.set_available(RAW_SCHEDULE, True)
    client.wait_state(VIRTUAL_SCHEDULE, lambda state: state["state"] == "off", "off")
    wait_active_settings(client, ACTIVE_SETTINGS_OUTSIDE)
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "on",
        "on across the Keep state schedule boundary",
    )

    client.set_available(RAW_MOTION, True)
    client.wait_state(
        RAW_MOTION, lambda state: state["state"] == "off", "recovered off"
    )
    client.wait_state(VIRTUAL_OCCUPANCY, lambda state: state["state"] == "off", "off")
    assert_state_stays(
        client,
        RAW_LIGHT,
        lambda state: state["state"] == "on",
        "on after occupancy recovers off",
    )
    client.call_service("light", "turn_off", {"entity_id": VIRTUAL_LIGHT})
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "off")
    print(
        "PASS: schedule-first recovery preserved the active settings and keep-on "
        "behavior"
    )


def run_auto_off_prepare() -> None:
    """Disable auto-off and prove it holds the light past its turn-off timeout."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)

    set_timer_motion(client, False)
    client.call_service("light", "turn_off", {"entity_id": RAW_TIMER_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    entry_id = create_auto_off_light(client)
    assert_entry_loaded(client, entry_id)
    client.wait_state(VIRTUAL_AUTO_OFF_LIGHT, lambda _state: True, "loaded")
    client.wait_state(AUTO_OFF_SWITCH, lambda state: state["state"] == "on", "on")

    client.call_service("switch", "turn_off", {"entity_id": AUTO_OFF_SWITCH})
    client.wait_state(AUTO_OFF_SWITCH, lambda state: state["state"] == "off", "off")
    client.wait_state(
        VIRTUAL_AUTO_OFF_LIGHT,
        lambda state: state["attributes"].get("auto_off_held") is True,
        "holding automatic turn-offs",
    )

    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the disabled three-second turn-off timeout",
        duration=5,
    )

    AUTO_OFF_SNAPSHOT.write_text(json.dumps({"entry_id": entry_id}))
    print("PASS: disabled auto-off held the light past its turn-off timeout")


def run_auto_off_restart() -> None:
    """Verify disabled state restoration, then re-enable and observe turn-off.

    The light's entities are also still on one device.
    """
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(AUTO_OFF_SNAPSHOT.read_text())

    wait_entry_loaded(client, snapshot["entry_id"])
    client.wait_state(AUTO_OFF_SWITCH, lambda state: state["state"] == "off", "off")
    client.wait_state(
        VIRTUAL_AUTO_OFF_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("auto_off_held") is True
        ),
        "on with automatic turn-off still held after restart",
        timeout=WAIT_TIMEOUT,
    )
    devices = client.device_ids(
        VIRTUAL_AUTO_OFF_LIGHT, AUTO_OFF_SWITCH, AUTO_OFF_EVENTS
    )
    if None in devices or len(set(devices)) != 1:
        raise AssertionError(f"The light's entities are not on one device: {devices}")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on while the restored switch remains disabled",
        duration=4,
    )

    client.call_service("switch", "turn_on", {"entity_id": AUTO_OFF_SWITCH})
    client.wait_state(AUTO_OFF_SWITCH, lambda state: state["state"] == "on", "on")
    client.wait_state(
        VIRTUAL_AUTO_OFF_LIGHT,
        lambda state: state["attributes"].get("auto_off_held") is False,
        "running the turn-off timer after re-enable",
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the fresh timer",
        timeout=10,
    )
    wait_machine_state(client, "idle", VIRTUAL_AUTO_OFF_LIGHT)

    client.remove_entry(snapshot["entry_id"])
    wait_entity_absent(client, VIRTUAL_AUTO_OFF_LIGHT)
    wait_entity_absent(client, AUTO_OFF_SWITCH)
    print("PASS: auto-off switch restored disabled and resumed its timer when enabled")


def run_restart_warning_prepare() -> None:
    """Enter a live warn stage and leave it active for a container restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)

    set_timer_motion(client, False)
    client.call_service("light", "turn_off", {"entity_id": RAW_TIMER_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    entry_id = create_restart_warning_light(client)
    wait_entry_loaded(client, entry_id)
    client.wait_state(VIRTUAL_RESTART_WARNING_LIGHT, lambda _state: True, "loaded")

    set_timer_motion(client, True)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "on at the configured auto-on brightness",
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", VIRTUAL_RESTART_WARNING_LIGHT)
    warning = client.wait_state(
        VIRTUAL_RESTART_WARNING_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "warn"
            and state["attributes"].get("warning_active") is True
            and state["attributes"].get("pre_warn_brightness") == pct(60)
        ),
        "in warning with its pre-warning look saved",
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(20)
        ),
        f"showing the warn brightness {pct(20)}",
    )
    if warning["state"] != "on":
        raise AssertionError(f"Warn-stage virtual light was not on: {warning}")

    RESTART_WARNING_SNAPSHOT.write_text(json.dumps({"entry_id": entry_id}))
    print("PASS: live warn stage prepared for a container restart")


def run_restart_warning_verify() -> None:
    """Verify a restart during a warning restores the pre-warning brightness,
    and a fresh warning completes without turning on again."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(RESTART_WARNING_SNAPSHOT.read_text())

    wait_entry_loaded(client, snapshot["entry_id"])
    restored = client.wait_state(
        VIRTUAL_RESTART_WARNING_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("warning_active") is False
            and state["attributes"].get("pre_warn_brightness") is None
        ),
        "restored active with warning_active and the pre-warning look cleared",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "restored to its pre-warning brightness",
    )
    if restored["attributes"].get("brightness") != pct(60):
        raise AssertionError(f"Virtual brightness was not safely restored: {restored}")

    warning = client.wait_state(
        VIRTUAL_RESTART_WARNING_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "warn"
            and state["attributes"].get("warning_active") is True
            and state["attributes"].get("pre_warn_brightness") == pct(60)
        ),
        "running a fresh warning after the restored timer",
        timeout=20,
    )
    if warning["state"] != "on":
        raise AssertionError(f"Restored warning unexpectedly turned off: {warning}")
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the restored timeout and warning",
        timeout=15,
    )
    final = wait_machine_state(client, "idle", VIRTUAL_RESTART_WARNING_LIGHT)
    if (
        final["state"] != "off"
        or final["attributes"].get("warning_active") is not False
        or final["attributes"].get("pre_warn_brightness") is not None
    ):
        raise AssertionError(f"Restored warning did not finish cleanly: {final}")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off without turning on again after the restored warning",
        duration=2.5,
    )
    assert_state_stays(
        client,
        VIRTUAL_RESTART_WARNING_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
        ),
        "idle after the restored warning",
        duration=2.5,
    )

    client.remove_entry(snapshot["entry_id"])
    wait_entity_absent(client, VIRTUAL_RESTART_WARNING_LIGHT)
    wait_entity_absent(client, RESTART_WARNING_SWITCH)
    print(
        "PASS: restarted warning restored safely, completed, and did not turn on again"
    )


LOG_RECORD = re.compile(
    r"^(?P<at>\d{4}-\d{2}-\d{2} \S+) (?P<level>[A-Z]+) \(.*?\) \[(?P<logger>[^\]]+)\] "
)
MOLIGHT_LOG = re.compile(r"molight", re.IGNORECASE)
MOLIGHT_TRACEBACK = re.compile(r"custom_components/molight")
# Known-benign warnings that mention MoLight; anything else at WARNING fails.
ALLOWED_WARNINGS = (
    "We found a custom integration molight",
    # Deliberately provoked by the reference-cleanup scenario.
    "has no schedule; using outside-schedule settings",
    # Deliberately provoked by the turn-on selection scenario (select unavailable).
    "Turn-on selection entity select.e2e_turn_on_selection is unavailable",
    # Deliberately provoked by the faulty-member scenario (testbed `reject`).
    "Unable to turn on light.e2e_multi_on_off",
    "Unable to turn off light.e2e_multi_on_off",
)


def log_records(content: str) -> list[tuple[str, str, str]]:
    """Group a log file into (level, first line, full record) entries."""
    records: list[tuple[str, str, list[str]]] = []
    for line in content.splitlines():
        match = LOG_RECORD.match(line)
        if match:
            records.append((match.group("level"), line, [line]))
        elif records:
            records[-1][2].append(line)
    return [(level, first, "\n".join(lines)) for level, first, lines in records]


# Known-benign errors, matched against the whole record; anything else fails.
ALLOWED_ERRORS = (
    # Deliberately provoked by the faulty-member scenario (testbed `reject`).
    "rejected the command (testbed)",
)


def log_failures(content: str) -> list[str]:
    """Return the first line of every MoLight error, warning, or traceback."""
    failures: list[str] = []
    for level, first, record in log_records(content):
        if level in ("ERROR", "CRITICAL"):
            bad = (
                MOLIGHT_LOG.search(first) or MOLIGHT_TRACEBACK.search(record)
            ) and not any(allowed in record for allowed in ALLOWED_ERRORS)
        elif level == "WARNING":
            bad = (
                MOLIGHT_LOG.search(first) or MOLIGHT_TRACEBACK.search(record)
            ) and not any(allowed in first for allowed in ALLOWED_WARNINGS)
        else:
            bad = MOLIGHT_TRACEBACK.search(record)
        if bad:
            failures.append(first)
    return failures


def set_grace_motion(client: HomeAssistantClient, on: bool) -> None:
    """Drive the source wrapped by the false-detection occupancy sensor."""
    state = "on" if on else "off"
    client.set_state(RAW_REMOVAL_MOTION, state)
    client.wait_state(GRACE_OCCUPANCY, lambda current: current["state"] == state, state)


def run_false_detection_prepare() -> None:
    """Classify a blip as false and a real visit as genuine, then leave occupied."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    sensor_entry_id = create_entry(
        client,
        "occupancy",
        {
            "name": "E2E Grace Occupancy",
            "occupancy_source": RAW_REMOVAL_MOTION,
            "occupancy_timeout": 2,
            "advanced": {
                "false_detection_grace": 1,
                "clear_after_unavailable_timeout": 1,
                "entity_id": "e2e_grace_occupancy",
            },
        },
        "Grace occupancy",
    )
    light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Grace",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": GRACE_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60, "false_detection_off_delay": 1},
            "advanced": {"entity_id": "e2e_grace"},
        },
        "Grace light",
    )
    wait_entry_loaded(client, sensor_entry_id)
    wait_entry_loaded(client, light_entry_id)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    # A blip shorter than timeout + grace is a false detection: not counted as
    # presence, and the light it lit goes off after the off delay.
    set_grace_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_grace_motion(client, False)
    client.wait_state(
        GRACE_OCCUPANCY,
        lambda state: (
            state["attributes"].get("last_clear_false_detection") is True
            and state["attributes"].get("false_detection_count") == 1
            and state["attributes"].get("latest_occupied_time") is None
        ),
        "flagging the blip as a false detection without advancing occupancy",
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the false-detection off delay, well before the turn-off timeout",
        timeout=4,
    )
    wait_machine_state(client, "idle", GRACE_LIGHT)

    # A visit longer than timeout + grace is genuine: the turn-off timer runs.
    set_grace_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on",
        duration=3.5,
    )
    cleared_at = datetime.now(UTC)
    set_grace_motion(client, False)
    genuine = client.wait_state(
        GRACE_OCCUPANCY,
        lambda state: (
            state["attributes"].get("last_clear_false_detection") is False
            and state["attributes"].get("false_detection_count") == 1
            and state["attributes"].get("latest_occupied_time") is not None
            and state["attributes"].get("last_on_time") is not None
        ),
        "clearing a genuine visit",
    )
    # The clear back-dates latest_occupied_time by the 2 s occupancy timeout.
    latest = parse_ts(genuine["attributes"]["latest_occupied_time"])
    skew = abs((latest - cleared_at).total_seconds() + 2)
    if skew > 1.5:
        raise AssertionError(
            f"latest_occupied_time not back-dated by the timeout: {genuine}"
        )
    wait_machine_state(client, "countdown", GRACE_LIGHT)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the false-detection off delay: a genuine clear gets the timer",
        duration=4,
    )
    client.call_service("light", "turn_off", {"entity_id": GRACE_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    # Leave the room occupied across the restart.
    set_grace_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", GRACE_LIGHT)
    FALSE_DETECTION_SNAPSHOT.write_text(
        json.dumps(
            {"sensor_entry_id": sensor_entry_id, "light_entry_id": light_entry_id}
        )
    )
    print("PASS: false-detection off delay, turn-off timer, occupied for restart")


def run_false_detection_verify() -> None:
    """A visit in progress at startup is not a false detection after a restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(FALSE_DETECTION_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["sensor_entry_id"])
    wait_entry_loaded(client, snapshot["light_entry_id"])
    client.wait_state(GRACE_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(
        GRACE_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
        ),
        "restored on and occupied",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: a visit in progress at startup is not a false detection",
        duration=5,
    )
    set_grace_motion(client, False)
    client.wait_state(
        GRACE_OCCUPANCY,
        lambda state: state["attributes"].get("last_clear_false_detection") is False,
        "clearing without a false-detection flag",
    )
    wait_machine_state(client, "countdown", GRACE_LIGHT)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the false-detection off delay after the post-restart clear",
        duration=4,
    )
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=12
    )
    wait_machine_state(client, "idle", GRACE_LIGHT)
    for entry_id, entity_id in (
        (snapshot["light_entry_id"], GRACE_LIGHT),
        (snapshot["sensor_entry_id"], GRACE_OCCUPANCY),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")
    print("PASS: restart while occupied took the timer, not a false-detection off")


def run_late_source_prepare() -> None:
    """Leave a room occupied; its occupancy source loads late at the next startup."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    sensor_entry_id = create_entry(
        client,
        "occupancy",
        {
            "name": "E2E Late Occupancy",
            "occupancy_source": RAW_REMOVAL_MOTION,
            "occupancy_timeout": 2,
            "advanced": {
                "false_detection_grace": 1,
                "clear_after_unavailable_timeout": 1,
                "entity_id": "e2e_late_occupancy",
            },
        },
        "Late occupancy",
    )
    light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Late",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": LATE_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60, "false_detection_off_delay": 1},
            "advanced": {"entity_id": "e2e_late"},
        },
        "Late light",
    )
    wait_entry_loaded(client, sensor_entry_id)
    wait_entry_loaded(client, light_entry_id)
    client.set_state(RAW_REMOVAL_MOTION, "on")
    client.wait_state(LATE_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", LATE_LIGHT)
    client.set_startup_delay(RAW_REMOVAL_MOTION, 20)
    LATE_SOURCE_SNAPSHOT.write_text(
        json.dumps(
            {"sensor_entry_id": sensor_entry_id, "light_entry_id": light_entry_id}
        )
    )
    print("PASS: occupied room prepared with an occupancy source that loads late")


def run_late_source_verify() -> None:
    """A source that appears well after startup is adopted, not misread as a blip."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(LATE_SOURCE_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["sensor_entry_id"])
    wait_entry_loaded(client, snapshot["light_entry_id"])
    client.wait_state(
        LATE_LIGHT,
        lambda state: state["state"] == "on",
        "restored on",
        timeout=WAIT_TIMEOUT,
    )
    # The source is still absent (HA shows a restored-placeholder unavailable
    # state for a registered entity its platform has not provided yet); the
    # light rides its own timer meanwhile.
    try:
        before = client.state(RAW_REMOVAL_MOTION)
    except ApiError as err:
        if err.status != 404:
            raise
    else:
        if before["state"] != "unavailable":
            raise AssertionError(
                f"The delayed source was already live after startup: {before}"
            )
    client.wait_state(
        RAW_REMOVAL_MOTION,
        lambda state: state["state"] == "on",
        "loaded late with its pre-restart detection",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(LATE_OCCUPANCY, lambda state: state["state"] == "on", "on")
    client.wait_state(
        LATE_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
        ),
        "occupied by the late-loading source",
    )
    # Clearing soon after the late arrival is a person leaving, not a blip:
    # the visit's real start is unknown, so it must not be classified false.
    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.wait_state(
        LATE_OCCUPANCY,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("last_clear_false_detection") is False
        ),
        "cleared without a false-detection flag",
    )
    wait_machine_state(client, "countdown", LATE_LIGHT)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the false-detection off delay after a late-source clear",
        duration=4,
    )
    client.call_service("light", "turn_off", {"entity_id": LATE_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    for entry_id, entity_id in (
        (snapshot["light_entry_id"], LATE_LIGHT),
        (snapshot["sensor_entry_id"], LATE_OCCUPANCY),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")
    print("PASS: a late-loading occupancy source was adopted and cleared normally")


def create_effect_light(client: HomeAssistantClient, warning: dict[str, Any]) -> str:
    """Create a short-timeout light on the RGB member with the given stages."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Effect",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 6,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "warning": warning,
            "advanced": {"entity_id": "e2e_effect"},
        },
        "Effect light",
    )


def wait_member_stage(
    client: HomeAssistantClient,
    stage: str,
    brightness: int | None,
    rgb: list[int] | None,
    transition: float | None,
) -> None:
    """Wait for an effect or warn stage on the virtual light and its look on the
    member."""
    wait_machine_state(client, stage, EFFECT_LIGHT)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            (state["state"] == "off")
            if brightness is None
            else (
                state["state"] == "on"
                and state["attributes"].get("brightness") == brightness
                and (
                    rgb is None
                    or list(state["attributes"].get("rgb_color") or []) == rgb
                )
                and command_data(state).get("transition") == transition
            )
        ),
        f"showing the {stage} stage ({brightness}, {rgb}, transition {transition})",
    )


def run_effect_color_scenarios(client: HomeAssistantClient) -> None:
    """Effect color and transition, a colorless warn stage undoing them, a blink-off."""
    entry_id = create_effect_light(
        client,
        {
            "effect_duration": 3,
            "effect_brightness": 40,
            "effect_rgb_color": [0, 255, 0],
            "effect_transition": 1,
            "warn_duration": 3,
            "warn_transition": 1,
        },
    )
    assert_entry_loaded(client, entry_id)
    set_timer_motion(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "on at the auto-on brightness",
    )
    # Give the light a known color before the sequence so the undo is visible.
    client.call_service(
        "light", "turn_on", {"entity_id": EFFECT_LIGHT, "hs_color": [240, 100]}
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: list(state["attributes"].get("rgb_color") or []) == [0, 0, 255],
        "blue before the sequence",
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", EFFECT_LIGHT)
    wait_member_stage(client, "effect", pct(40), [0, 255, 0], 1)
    client.wait_state(
        EFFECT_LIGHT,
        lambda state: (
            state["attributes"].get("pre_warn_brightness") == pct(60)
            and (
                hs := (state["attributes"].get("pre_warn_color") or {}).get("hs_color")
            )
            and abs(hs[0] - 240) < 1
        ),
        "remembering the pre-warning brightness and blue",
    )
    # A warn stage with no brightness or color of its own falls back to the
    # pre-warning brightness and undoes the effect recolor.
    wait_member_stage(client, "warn", pct(60), [0, 0, 255], 1)
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "off", "off", timeout=10
    )
    wait_machine_state(client, "idle", EFFECT_LIGHT)
    remove_entry_and_entity(client, entry_id, EFFECT_LIGHT)

    entry_id = create_effect_light(
        client,
        {
            "effect_duration": 2,
            "effect_brightness": 0,
            "warn_duration": 3,
            "warn_brightness": 20,
            "warn_rgb_color": [255, 0, 0],
        },
    )
    assert_entry_loaded(client, entry_id)
    set_timer_motion(client, True)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", EFFECT_LIGHT)
    # Effect brightness 0 blinks the members fully off while the virtual stays on.
    wait_member_stage(client, "effect", None, None, None)
    client.wait_state(
        EFFECT_LIGHT,
        lambda state: state["state"] == "on",
        "still on while its members blink off",
    )
    wait_member_stage(client, "warn", pct(20), [255, 0, 0], None)
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "off", "off", timeout=10
    )
    wait_machine_state(client, "idle", EFFECT_LIGHT)
    remove_entry_and_entity(client, entry_id, EFFECT_LIGHT)
    print(
        "PASS: effect color and transitions, colorless warn undo, and blink-off effect"
    )


def run_auto_on_color_scenario(client: HomeAssistantClient) -> None:
    """An automatic turn-on applies the auto-on color; a virtual one does not."""
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Auto Color",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60, "auto_on_rgb_color": [255, 0, 255]},
            "advanced": {"entity_id": "e2e_auto_color"},
        },
        "Auto-color light",
    )
    assert_entry_loaded(client, entry_id)
    set_timer_motion(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(60)
            and list(state["attributes"].get("rgb_color") or []) == [255, 0, 255]
        ),
        "on at the auto-on brightness and color",
    )
    client.wait_state(
        AUTO_COLOR_LIGHT,
        lambda state: state["attributes"].get("last_color_change_virtual") is None,
        "attributing the auto-on color to automation, not a virtual change",
    )
    # Leave the member blue and off, then a virtual turn-on: no auto-on brightness
    # or color.
    client.call_service(
        "light", "turn_on", {"entity_id": AUTO_COLOR_LIGHT, "hs_color": [240, 100]}
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: list(state["attributes"].get("rgb_color") or []) == [0, 0, 255],
        "blue",
    )
    set_timer_motion(client, False)
    client.call_service("light", "turn_off", {"entity_id": AUTO_COLOR_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    client.call_service("light", "turn_on", {"entity_id": AUTO_COLOR_LIGHT})
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and list(state["attributes"].get("rgb_color") or []) == [0, 0, 255]
            and not has_color_command(command_data(state))
            and command_data(state).get("brightness") is None
        ),
        "on after a virtual turn-on with no auto-on color or brightness applied",
    )
    client.call_service("light", "turn_off", {"entity_id": AUTO_COLOR_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    # Clear the color through the options form's Color mode field: its
    # choice wins over the still-prefilled swatch value beside it.
    result = client.start_flow(options_entry_id=entry_id)
    expect_step(result, "light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Auto Color",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {
                "auto_on_brightness": 60,
                "auto_on_color_mode": "none",
                "auto_on_rgb_color": [255, 0, 255],
            },
        },
        options=True,
    )
    if result.get("type") != "create_entry":
        raise AssertionError(f"Clearing the auto-on color failed: {result}")
    checkpoint("auto-on color cleared through the options Color mode field")
    set_timer_motion(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(60)
            and not has_color_command(command_data(state))
        ),
        "on at the auto-on brightness with the cleared color no longer sent",
    )
    set_timer_motion(client, False)
    client.call_service("light", "turn_off", {"entity_id": AUTO_COLOR_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    remove_entry_and_entity(client, entry_id, AUTO_COLOR_LIGHT)
    print("PASS: auto-on color applied to automatic turn-ons only, then cleared")


def set_dusk_lux(client: HomeAssistantClient, bright: bool) -> None:
    """Drive the dusk scenario's illuminance sensor bright or dark."""
    client.set_state(RAW_ILLUMINANCE, 50 if bright else 5)
    client.wait_state(
        DUSK_ILLUMINANCE,
        lambda state: state["state"] == ("on" if bright else "off"),
        "bright" if bright else "dark",
    )


def create_dusk_light(client: HomeAssistantClient, *, occupancy: bool) -> str:
    """Create the dusk light, with or without an occupancy input."""
    sensors: dict[str, Any] = {
        "illuminance_sensor": DUSK_ILLUMINANCE,
        "illuminance_mode": "control",
    }
    if occupancy:
        sensors["occupancy_sensor"] = VIRTUAL_TIMER_OCCUPANCY
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Dusk",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": sensors,
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_dusk"},
        },
        "Dusk light",
    )


def expect_dark_edge_turn_on(client: HomeAssistantClient) -> None:
    """Bright forces the on light off; dark turns it on again for the remainder only."""
    assert_state_stays(
        client, RAW_MULTI_RGB, lambda state: state["state"] == "on", "on", duration=2
    )
    set_dusk_lux(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "forced off by going bright",
    )
    wait_machine_state(client, "idle", DUSK_LIGHT)
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off",
        duration=1.5,
    )
    set_dusk_lux(client, False)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "turned on again by going dark while the timer still had time left",
    )
    client.wait_state(
        DUSK_LIGHT,
        lambda state: (
            state["attributes"].get("last_on_illuminance") is not None
            and state["attributes"].get("molight_state") == "countdown"
        ),
        "counting down the remainder, recorded as an illuminance turn-on",
    )
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on for the remainder of the original timer",
        duration=3,
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off at the original finish time",
        timeout=10,
    )
    wait_machine_state(client, "idle", DUSK_LIGHT)
    # With that timer finished, another dark edge leaves the room dark.
    set_dusk_lux(client, True)
    set_dusk_lux(client, False)
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off: no remaining timer to resume",
        duration=2.5,
    )


def run_dark_arrival_scenarios(client: HomeAssistantClient) -> None:
    """Going dark turns a light on again only with time left on its turn-off timer."""
    sensor_entry_id = create_entry(
        client,
        "illuminance",
        {
            "name": "E2E Dusk Illuminance",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 0,
            "advanced": {"entity_id": "e2e_dusk_illuminance"},
        },
        "Dusk illuminance",
    )
    assert_entry_loaded(client, sensor_entry_id)

    # Without an occupancy input the remainder is what the interrupted
    # timer had left: a never-lit room stays dark, a lit one resumes.
    light_entry_id = create_dusk_light(client, occupancy=False)
    assert_entry_loaded(client, light_entry_id)
    client.wait_state(DUSK_LIGHT, lambda state: state["state"] == "off", "off")
    set_dusk_lux(client, True)
    set_dusk_lux(client, False)
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off: going dark does not light a room that was never lit",
        duration=2.5,
    )
    if client.state(DUSK_LIGHT)["attributes"].get("last_on_illuminance") is not None:
        raise AssertionError("A never-lit room recorded an illuminance turn-on")
    client.call_service("light", "turn_on", {"entity_id": DUSK_LIGHT})
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on after a virtual turn-on",
    )
    wait_machine_state(client, "active", DUSK_LIGHT)
    expect_dark_edge_turn_on(client)
    remove_entry_and_entity(client, light_entry_id, DUSK_LIGHT)

    # With an occupancy input the remainder is anchored to latest_occupied_time.
    light_entry_id = create_dusk_light(client, occupancy=True)
    assert_entry_loaded(client, light_entry_id)
    set_timer_motion(client, True)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", DUSK_LIGHT)
    expect_dark_edge_turn_on(client)
    client.set_state(RAW_ILLUMINANCE, 5)
    remove_entry_and_entity(client, light_entry_id, DUSK_LIGHT)
    remove_entry_and_entity(client, sensor_entry_id, DUSK_ILLUMINANCE)
    print(
        "PASS: going dark turns a light on again only with timer left, recorded as such"
    )


# Schedule boundaries that must fall while Home Assistant is down are placed this
# far ahead: the prepare phase finishes, the host script stops the container
# and the downtime phase starts polling well inside that time.
DOWNTIME_BOUNDARY_LEAD = timedelta(seconds=20)


# How long a real light stays unloaded after startup in the unreadable-member
# scenarios: long enough for Home Assistant to finish starting first.
UNREADABLE_MEMBER_DELAY = 30


def expect_still_loading(client: HomeAssistantClient, entity_id: str) -> None:
    """Assert a delayed entity is still the placeholder its registry entry left."""
    state = client.state(entity_id)
    if state["state"] != "unavailable" or not state["attributes"].get("restored"):
        raise AssertionError(
            f"{entity_id} loaded before the startup decision owed to it could "
            f"be observed: {state}"
        )


def schedule_downtime(first_boundary: datetime, last_boundary: datetime) -> None:
    """Record the schedule boundaries that the host must hold Home Assistant down
    across."""
    DOWNTIME_SNAPSHOT.write_text(
        json.dumps(
            {
                "first_boundary": first_boundary.isoformat(),
                "last_boundary": last_boundary.isoformat(),
            }
        )
    )


def run_downtime() -> None:
    """Hold while Home Assistant is stopped until every schedule boundary has passed.

    The host script runs this between `compose stop` and `compose start`. It
    proves the schedule boundaries were missed: Home Assistant is already down before
    the first boundary and stays down until after the last one.
    """
    client = HomeAssistantClient()
    downtime: dict[str, str] = json.loads(DOWNTIME_SNAPSHOT.read_text())
    first_boundary = datetime.fromisoformat(downtime["first_boundary"])
    last_boundary = datetime.fromisoformat(downtime["last_boundary"])
    until = last_boundary + timedelta(seconds=1)
    checked = datetime.now(UTC)
    if checked >= first_boundary:
        raise AssertionError(
            f"The downtime began late: checked at {checked.isoformat()}, after the "
            f"first schedule boundary at {first_boundary.isoformat()}"
        )
    downtime["down_from"] = checked.isoformat()
    while True:
        answer = client.answer()
        if answer is not None:
            raise AssertionError(
                f"Something answered at {datetime.now(UTC).isoformat()} while "
                f"Home Assistant had to stay down until {until.isoformat()}: "
                f"{answer}"
            )
        checked = datetime.now(UTC)
        if checked >= until:
            break
        time.sleep(0.5)
    downtime["down_until"] = checked.isoformat()
    DOWNTIME_SNAPSHOT.write_text(json.dumps(downtime))
    print(
        f"PASS: Home Assistant stayed down from {downtime['down_from']} to "
        f"{downtime['down_until']}, across the boundaries at "
        f"{downtime['first_boundary']} "
        f"and {downtime['last_boundary']}"
    )


def expect_downtime_held() -> None:
    """Assert the downtime phase held Home Assistant down across the boundaries."""
    downtime: dict[str, str] = json.loads(DOWNTIME_SNAPSHOT.read_text())
    if "down_until" not in downtime:
        raise AssertionError(
            "The downtime phase did not run, so the schedule boundaries at "
            f"{downtime['first_boundary']} and {downtime['last_boundary']} "
            "were not missed "
            "while Home Assistant was down"
        )


def run_follow_restart_prepare() -> None:
    """Create a follow-mode light whose time window starts while HA is down."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    # The isolated HA runs in UTC (configuration.yaml).
    now = datetime.now(UTC).replace(microsecond=0)
    window_start = now + DOWNTIME_BOUNDARY_LEAD
    start = window_start.strftime("%H:%M:%S")
    end = (now + timedelta(seconds=240)).strftime("%H:%M:%S")
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"})
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Follow Schedule",
            "start": {"time": start},
            "end": {"time": end},
            "advanced": {"entity_id": "e2e_follow_schedule"},
        },
    )
    schedule_entry_id = finish_creation(result, "Follow schedule")
    light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Follow",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "schedule_sensor": FOLLOW_SCHEDULE,
                "schedule_mode": "follow",
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_follow"},
        },
        "Follow light",
    )
    wait_entry_loaded(client, schedule_entry_id)
    wait_entry_loaded(client, light_entry_id)
    client.wait_state(FOLLOW_SCHEDULE, lambda state: state["state"] == "off", "off")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")

    # A second follow light whose whole window elapses while HA is down: a
    # start and end both missed must not be caught up at startup.
    cycle_end = window_start + timedelta(seconds=4)
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"})
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Cycle Schedule",
            "start": {"time": start},
            "end": {"time": cycle_end.strftime("%H:%M:%S")},
            "advanced": {"entity_id": "e2e_cycle_schedule"},
        },
    )
    cycle_schedule_entry_id = finish_creation(result, "Cycle schedule")
    cycle_light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Cycle",
            "lights": [RAW_COLOR_TEMP],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "schedule_sensor": CYCLE_SCHEDULE,
                "schedule_mode": "follow",
            },
            "advanced": {"entity_id": "e2e_cycle"},
        },
        "Cycle light",
    )
    wait_entry_loaded(client, cycle_schedule_entry_id)
    wait_entry_loaded(client, cycle_light_entry_id)
    client.wait_state(CYCLE_SCHEDULE, lambda state: state["state"] == "off", "off")
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off")
    schedule_downtime(window_start, cycle_end)
    FOLLOW_RESTART_SNAPSHOT.write_text(
        json.dumps(
            {
                "schedule_entry_id": schedule_entry_id,
                "light_entry_id": light_entry_id,
                "cycle_schedule_entry_id": cycle_schedule_entry_id,
                "cycle_light_entry_id": cycle_light_entry_id,
            }
        )
    )
    print(
        "PASS: follow lights prepared; one window starts, one elapses during the "
        "downtime"
    )


def run_follow_restart_verify() -> None:
    """The start missed while HA was down is applied once; a manual off sticks."""
    expect_downtime_held()
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(FOLLOW_RESTART_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["schedule_entry_id"])
    wait_entry_loaded(client, snapshot["light_entry_id"])
    window = client.wait_state(
        FOLLOW_SCHEDULE,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("current_window_start") is not None
        ),
        "inside the window that started during the downtime",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        FOLLOW_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "scheduled"
            and state["attributes"].get("schedule_window_start")
            == window["attributes"]["current_window_start"]
        ),
        "on and scheduled: the missed window start was applied at startup",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")

    # The window that started and ended while HA was down leaves no trace.
    wait_entry_loaded(client, snapshot["cycle_schedule_entry_id"])
    wait_entry_loaded(client, snapshot["cycle_light_entry_id"])
    client.wait_state(
        CYCLE_SCHEDULE,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("current_window_start") is None
        ),
        "off: the whole window elapsed during the downtime",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        CYCLE_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("schedule_window_start") is None
        ),
        "off and idle with no window marker: a fully missed window is not caught up",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        RAW_COLOR_TEMP,
        lambda state: state["state"] == "off",
        "off: no catch-up for a window that both started and ended while down",
        duration=4,
    )
    for entry_id, entity_id in (
        (snapshot["cycle_light_entry_id"], CYCLE_LIGHT),
        (snapshot["cycle_schedule_entry_id"], CYCLE_SCHEDULE),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")

    # A manual off mid-window hands the light back to its sensors ...
    client.call_service("light", "turn_off", {"entity_id": FOLLOW_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", FOLLOW_LIGHT)
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", FOLLOW_LIGHT)
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", FOLLOW_LIGHT)
    # ... and a manual on mid-window rejoins the window instead of a timer.
    client.call_service("light", "turn_on", {"entity_id": FOLLOW_LIGHT})
    wait_machine_state(client, "scheduled", FOLLOW_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": FOLLOW_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", FOLLOW_LIGHT)
    print(
        "PASS: missed follow start applied once, a fully missed window was not; "
        "manual off/on mid-window behaved"
    )


def run_follow_restart_verify_off() -> None:
    """A restart inside the same window must not re-apply the start after manual off."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(FOLLOW_RESTART_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["schedule_entry_id"])
    wait_entry_loaded(client, snapshot["light_entry_id"])
    client.wait_state(FOLLOW_SCHEDULE, lambda state: state["state"] == "on", "on")
    client.wait_state(
        FOLLOW_LIGHT, lambda _state: True, "present", timeout=WAIT_TIMEOUT
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: the manual off mid-window is respected across the restart",
        duration=4,
    )
    wait_machine_state(client, "idle", FOLLOW_LIGHT)
    for entry_id, entity_id in (
        (snapshot["light_entry_id"], FOLLOW_LIGHT),
        (snapshot["schedule_entry_id"], FOLLOW_SCHEDULE),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")
    print("PASS: a restart inside the window did not re-apply the missed start")


def create_two_settings_set_light(
    client: HomeAssistantClient,
    name: str,
    entity_id: str,
    member: str,
    schedule_sensor: str,
    schedule_end_action: str,
    outside: dict[str, Any],
    inside: dict[str, Any],
) -> str:
    """Create a Virtual Scheduled Light with explicit outside and inside settings."""
    result = start_create(client, "scheduled_light")
    expect_step(result, "scheduled_light")
    result = client.continue_flow(
        result,
        {
            "name": name,
            "lights": [member],
            "schedule_sensor": schedule_sensor,
            "schedule_end_action": schedule_end_action,
            "advanced": {"entity_id": entity_id},
        },
    )
    expect_step(result, "scheduled_light_outside")
    result = client.continue_flow(result, {**EMPTY_LIGHT_SECTIONS, **outside})
    expect_step(result, "scheduled_light_inside")
    result = client.continue_flow(result, {**EMPTY_INSIDE_LIGHT_SECTIONS, **inside})
    return finish_creation(result, name)


def wait_end_light(
    client: HomeAssistantClient, entity_id: str, settings_set: str
) -> None:
    client.wait_state(
        entity_id,
        lambda state: state["attributes"].get("active_settings") == settings_set,
        f"using the {settings_set} settings",
    )


def run_scheduled_light_depth_scenarios(client: HomeAssistantClient) -> None:
    """A Turn off at schedule end pending a hold's release, and Switch state's
    forced-off and adopt branches."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    assert_entry_loaded(client, schedule_entry_id)
    set_end_schedule(client, False)

    # turn_off while Auto-off is held: the schedule end off is pending until the
    # release.
    hold_entry_id = create_two_settings_set_light(
        client,
        "E2E End Hold",
        "e2e_end_hold",
        RAW_MULTI_RGB,
        END_SCHEDULE,
        "turn_off",
        {"turn_off_timeout": 30, "behavior": {"auto_on_brightness": 50}},
        {
            "turn_off_timeout": 30,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
        },
    )
    assert_entry_loaded(client, hold_entry_id)
    for discard_by_manual_off in (False, True):
        set_end_schedule(client, True)
        wait_end_light(client, END_HOLD_LIGHT, ACTIVE_SETTINGS_INSIDE)
        set_timer_motion(client, True)
        client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
        client.call_service("switch", "turn_off", {"entity_id": END_HOLD_SWITCH})
        client.wait_state(
            END_HOLD_LIGHT,
            lambda state: state["attributes"].get("auto_off_held") is True,
            "held",
        )
        set_end_schedule(client, False)
        client.wait_state(
            END_HOLD_LIGHT,
            lambda state: (
                state["attributes"].get("active_settings") == ACTIVE_SETTINGS_OUTSIDE
                and state["attributes"].get("schedule_end_off_pending") is True
                and state["state"] == "on"
            ),
            "outside with the schedule end off pending behind the hold",
        )
        set_timer_motion(client, False)
        assert_state_stays(
            client, RAW_MULTI_RGB, lambda state: state["state"] == "on", "on while held"
        )
        if discard_by_manual_off:
            client.call_service("light", "turn_off", {"entity_id": END_HOLD_LIGHT})
            client.wait_state(
                RAW_MULTI_RGB, lambda state: state["state"] == "off", "off"
            )
            client.wait_state(
                END_HOLD_LIGHT,
                lambda state: (
                    state["attributes"].get("schedule_end_off_pending") is False
                ),
                "pending schedule end off discarded by the manual off",
            )
            client.call_service("switch", "turn_on", {"entity_id": END_HOLD_SWITCH})
            assert_state_stays(
                client,
                RAW_MULTI_RGB,
                lambda state: state["state"] == "off",
                "off: releasing the hold re-applies nothing",
            )
        else:
            client.call_service("switch", "turn_on", {"entity_id": END_HOLD_SWITCH})
            client.wait_state(
                RAW_MULTI_RGB,
                lambda state: state["state"] == "off",
                "off: the pending schedule end off is applied on release",
            )
            client.wait_state(
                END_HOLD_LIGHT,
                lambda state: (
                    state["attributes"].get("schedule_end_off_pending") is False
                ),
                "no longer pending",
            )
    remove_entry_and_entity(client, hold_entry_id, END_HOLD_LIGHT)

    # Standby: the inside settings stay at 20 % instead of turning off.
    standby_entry_id = create_two_settings_set_light(
        client,
        "E2E End Standby",
        "e2e_end_standby",
        RAW_MULTI_RGB,
        END_SCHEDULE,
        "turn_off",
        {"turn_off_timeout": 30},
        {
            "turn_off_timeout": 3,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 100},
            "standby": {"standby_brightness": 20},
        },
    )
    assert_entry_loaded(client, standby_entry_id)

    def at_standby() -> None:
        wait_machine_state(client, "standby", END_STANDBY_LIGHT)
        client.wait_state(
            RAW_MULTI_RGB,
            lambda state: (
                state["state"] == "on" and state["attributes"].get("brightness") == 51
            ),
            "at the 20 % standby brightness",
            timeout=10,
        )

    set_end_schedule(client, True)
    at_standby()
    set_timer_motion(client, True)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["attributes"].get("brightness") == 255,
        "raised to the auto-on brightness",
    )
    set_timer_motion(client, False)
    at_standby()

    # A manual off holds until the next boundary: the next visit ends in off.
    client.call_service("light", "turn_off", {"entity_id": END_STANDBY_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    client.wait_state(
        END_STANDBY_LIGHT,
        lambda state: state["attributes"].get("standby_suppressed") is True,
        "standby suppressed by the manual off",
    )
    set_timer_motion(client, True)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off, not standby, after the manual off",
        timeout=10,
    )

    # The next window starts at standby again, and turn_off ends it.
    set_end_schedule(client, False)
    wait_end_light(client, END_STANDBY_LIGHT, ACTIVE_SETTINGS_OUTSIDE)
    set_end_schedule(client, True)
    at_standby()
    set_end_schedule(client, False)
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "off", "off at the end"
    )
    remove_entry_and_entity(client, standby_entry_id, END_STANDBY_LIGHT)

    # switch: bright control illuminance outside forces off; outside occupancy adopts.
    illuminance_entry_id = create_entry(
        client,
        "illuminance",
        {
            "name": "E2E End Illuminance",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 0,
            "advanced": {"entity_id": "e2e_end_illuminance"},
        },
        "End illuminance",
    )
    switch_entry_id = create_two_settings_set_light(
        client,
        "E2E End Switch",
        "e2e_end_switch",
        RAW_MULTI_RGB,
        END_SCHEDULE,
        "switch",
        {
            "turn_off_timeout": 4,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "illuminance_sensor": END_ILLUMINANCE,
                "illuminance_mode": "control",
            },
            "behavior": {"auto_on_brightness": 50},
        },
        {
            "turn_off_timeout": 30,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
        },
    )
    assert_entry_loaded(client, illuminance_entry_id)
    assert_entry_loaded(client, switch_entry_id)
    for bright in (True, False):
        expected_lux = "on" if bright else "off"
        client.set_state(RAW_ILLUMINANCE, 50 if bright else 5)
        client.wait_state(
            END_ILLUMINANCE,
            lambda state, expected=expected_lux: state["state"] == expected,
            "bright" if bright else "dark",
        )
        set_end_schedule(client, True)
        wait_end_light(client, END_SWITCH_LIGHT, ACTIVE_SETTINGS_INSIDE)
        set_timer_motion(client, True)
        client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
        wait_machine_state(client, "occupied", END_SWITCH_LIGHT)
        set_end_schedule(client, False)
        wait_end_light(client, END_SWITCH_LIGHT, ACTIVE_SETTINGS_OUTSIDE)
        if bright:
            client.wait_state(
                RAW_MULTI_RGB,
                lambda state: state["state"] == "off",
                "forced off: the outside settings are bright in control mode",
            )
            wait_machine_state(client, "idle", END_SWITCH_LIGHT)
            set_timer_motion(client, False)
        else:
            assert_state_stays(
                client,
                END_SWITCH_LIGHT,
                lambda state: (
                    state["state"] == "on"
                    and state["attributes"].get("molight_state") == "occupied"
                ),
                "occupied: outside occupancy adopted the light past the 4 s timeout",
                duration=5,
            )
            set_timer_motion(client, False)
            wait_machine_state(client, "countdown", END_SWITCH_LIGHT)
            client.wait_state(
                RAW_MULTI_RGB, lambda state: state["state"] == "off", "off", timeout=10
            )
    client.set_state(RAW_ILLUMINANCE, 5)
    remove_entry_and_entity(client, switch_entry_id, END_SWITCH_LIGHT)
    remove_entry_and_entity(client, illuminance_entry_id, END_ILLUMINANCE)
    remove_entry_and_entity(client, schedule_entry_id, END_SCHEDULE)
    print(
        "PASS: a Turn off at schedule end pending a hold's release, standby, and "
        "Switch state's forced-off and adopt branches"
    )


def run_end_restart_prepare() -> None:
    """Leave an occupied Virtual Scheduled Light whose turn_off window ends while
    HA is down."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    now = datetime.now(UTC).replace(microsecond=0)
    # Three lights are created and lit before the downtime may begin.
    window_end = now + 2 * DOWNTIME_BOUNDARY_LEAD
    start = (now - timedelta(seconds=60)).strftime("%H:%M:%S")
    end = window_end.strftime("%H:%M:%S")
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"})
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": "E2E End Restart Schedule",
            "start": {"time": start},
            "end": {"time": end},
            "advanced": {"entity_id": "e2e_end_restart_schedule"},
        },
    )
    schedule_entry_id = finish_creation(result, "End-restart schedule")
    light_entry_id = create_two_settings_set_light(
        client,
        "E2E End Restart",
        "e2e_end_restart",
        RAW_TIMER_LIGHT,
        END_RESTART_SCHEDULE,
        "turn_off",
        {"turn_off_timeout": 30, "behavior": {"auto_on_brightness": 50}},
        {
            "turn_off_timeout": 30,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
        },
    )
    wait_entry_loaded(client, schedule_entry_id)
    wait_entry_loaded(client, light_entry_id)
    client.wait_state(END_RESTART_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_end_light(client, END_RESTART_LIGHT, ACTIVE_SETTINGS_INSIDE)
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", END_RESTART_LIGHT)
    late = prepare_late_end_lights(client)
    schedule_downtime(window_end, window_end)
    END_RESTART_SNAPSHOT.write_text(
        json.dumps(
            {
                "schedule_entry_id": schedule_entry_id,
                "light_entry_id": light_entry_id,
                **late,
            }
        )
    )
    print(
        "PASS: occupied Virtual Scheduled Light prepared; its window ends during the "
        "downtime"
    )


def prepare_late_end_lights(client: HomeAssistantClient) -> dict[str, Any]:
    """Light a turn_off light and a follow light whose members will load late."""
    late_entry_id = create_two_settings_set_light(
        client,
        "E2E End Late",
        "e2e_end_late",
        RAW_MULTI_DIMMER,
        END_RESTART_SCHEDULE,
        "turn_off",
        {"turn_off_timeout": 120},
        {"turn_off_timeout": 120},
    )
    follow_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E End Follow Late",
            "lights": [RAW_MULTI_ON_OFF],
            "turn_off_timeout": 120,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "schedule_sensor": END_RESTART_SCHEDULE,
                "schedule_mode": "follow",
            },
            "advanced": {"entity_id": "e2e_end_follow_late"},
        },
        "Late follow light",
    )
    wait_entry_loaded(client, late_entry_id)
    wait_entry_loaded(client, follow_entry_id)
    wait_end_light(client, END_LATE_LIGHT, ACTIVE_SETTINGS_INSIDE)
    client.call_service(
        "light", "turn_on", {"entity_id": END_LATE_LIGHT, "brightness": pct(50)}
    )
    client.wait_state(
        RAW_MULTI_DIMMER,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(50)
        ),
        "on at 50 %",
    )
    client.wait_state(RAW_MULTI_ON_OFF, lambda state: state["state"] == "on", "on")
    follow = client.wait_state(
        END_FOLLOW_LATE_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "scheduled"
            and state["attributes"].get("schedule_window_start") is not None
        ),
        "scheduled in the window",
    )
    client.set_startup_delay(RAW_MULTI_DIMMER, UNREADABLE_MEMBER_DELAY)
    client.set_startup_delay(RAW_MULTI_ON_OFF, UNREADABLE_MEMBER_DELAY)
    return {
        "late_entry_id": late_entry_id,
        "follow_entry_id": follow_entry_id,
        "follow_marker": follow["attributes"]["schedule_window_start"],
        "late_last_on_physical": client.state(END_LATE_LIGHT)["attributes"].get(
            "last_on_physical"
        ),
        "follow_last_on_physical": follow["attributes"].get("last_on_physical"),
    }


def expect_late_end_owed(client: HomeAssistantClient, snapshot: dict[str, Any]) -> None:
    """Both lights seeded off with their missed end kept for the unreadable member."""
    client.wait_state(
        END_LATE_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("active_settings") == ACTIVE_SETTINGS_OUTSIDE
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("schedule_end_off_pending") is True
        ),
        "off with its missed schedule end off owed to the unreadable member",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        END_FOLLOW_LATE_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("schedule_window_start")
            == snapshot["follow_marker"]
        ),
        "off with its missed window end owed to the unreadable member",
        timeout=WAIT_TIMEOUT,
    )
    # Still absent after both were observed, so neither decision was made
    # with the member readable.
    expect_still_loading(client, RAW_MULTI_DIMMER)
    expect_still_loading(client, RAW_MULTI_ON_OFF)


def expect_late_end_applied(
    client: HomeAssistantClient, snapshot: dict[str, Any]
) -> None:
    """A member that loads lit is turned off, never adopted with a timer."""
    for member in (RAW_MULTI_DIMMER, RAW_MULTI_ON_OFF):
        client.wait_state(
            member,
            lambda state: (
                state["state"] == "off"
                and (state["attributes"].get("testbed_last_command") or {}).get(
                    "service"
                )
                == "turn_off"
            ),
            "turned off by the missed end once it loaded lit",
            timeout=WAIT_TIMEOUT,
        )
    client.wait_state(
        END_LATE_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("schedule_end_off_pending") is False
            and state["attributes"].get("last_on_physical")
            == snapshot["late_last_on_physical"]
        ),
        "off with the missed end settled and no physical turn-on recorded",
    )
    client.wait_state(
        END_FOLLOW_LATE_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("schedule_window_start") is None
            and state["attributes"].get("last_on_physical")
            == snapshot["follow_last_on_physical"]
        ),
        "off with the ended window dropped and no physical turn-on recorded",
    )
    for member in (RAW_MULTI_DIMMER, RAW_MULTI_ON_OFF):
        assert_state_stays(
            client,
            member,
            lambda state: state["state"] == "off",
            "off: the unreadable member is not turned on again",
            duration=2,
        )


def run_end_restart_verify() -> None:
    """A turn_off boundary missed during the downtime is caught up exactly once."""
    expect_downtime_held()
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, Any] = json.loads(END_RESTART_SNAPSHOT.read_text())
    for key in ("schedule_entry_id", "light_entry_id", "late_entry_id"):
        wait_entry_loaded(client, snapshot[key])
    wait_entry_loaded(client, snapshot["follow_entry_id"])
    client.wait_state(
        END_RESTART_SCHEDULE,
        lambda state: state["state"] == "off",
        "off",
        timeout=WAIT_TIMEOUT,
    )
    expect_late_end_owed(client, snapshot)
    client.wait_state(
        END_RESTART_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("active_settings") == ACTIVE_SETTINGS_OUTSIDE
            and state["attributes"].get("schedule_end_off_pending") is False
            and state["attributes"].get("molight_state") == "idle"
        ),
        "off on the outside settings: the missed window end was caught up",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    # The light stays off under the outside settings until its next sensor edge.
    set_timer_motion(client, False)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: a light that the boundary turned off stays off",
        duration=2,
    )
    print("PASS: a turn_off boundary missed during the downtime was caught up once")
    expect_late_end_applied(client, snapshot)
    for entry_id, entity_id in (
        (snapshot["light_entry_id"], END_RESTART_LIGHT),
        (snapshot["late_entry_id"], END_LATE_LIGHT),
        (snapshot["follow_entry_id"], END_FOLLOW_LATE_LIGHT),
        (snapshot["schedule_entry_id"], END_RESTART_SCHEDULE),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")
    print(
        "PASS: a schedule end missed during the downtime turned off the members "
        "that loaded late and lit"
    )


def near(value: str | None, expected: datetime, tolerance: float = 2.0) -> bool:
    """Whether a timestamp attribute is within tolerance seconds of expected."""
    parsed = parse_ts(value)
    return parsed is not None and abs((parsed - expected).total_seconds()) <= tolerance


DISCOVERED_ILLUMINANCE = "binary_sensor.v_e2e_illuminance"


def run_illuminance_discovery_scenario(client: HomeAssistantClient) -> None:
    """Illuminance discovery wraps a lux sensor with its checked defaults."""
    lux_before = client.state(RAW_ILLUMINANCE)["state"]
    result = start_menu(client, "discover_illuminance")
    expect_step(result, "discover_illuminance")
    result = client.continue_flow(
        result, {"filter_areas": [], "filter_labels": [], "preselect_all": True}
    )
    expect_step(result, "discover_illuminance_select")
    offered = form_suggested(result, "selected_entities") or []
    if offered != [RAW_ILLUMINANCE]:
        raise AssertionError(f"Illuminance discovery offered {offered}")
    result = client.continue_flow(
        result,
        {
            "selected_entities": [RAW_ILLUMINANCE],
            "affix_prefix": "v_",
            "affix_suffix": "",
            "affix_target": "entity_id",
        },
    )
    expect_step(result, "discover_illuminance_defaults")
    result = client.continue_flow(
        result, {"illuminance_threshold": 20, "illuminance_hysteresis": 20}
    )
    if (result.get("errors") or {}).get("illuminance_hysteresis") != (
        "hysteresis_too_large"
    ):
        raise AssertionError(f"A band that never goes dark was accepted: {result}")
    result = client.continue_flow(
        result, {"illuminance_threshold": 20, "illuminance_hysteresis": 5}
    )
    placeholders = expect_abort(result, "discovery_done")
    if placeholders.get("count") != "1":
        raise AssertionError(f"Illuminance discovery did not report one: {result}")
    client.wait_state(
        DISCOVERED_ILLUMINANCE,
        lambda state: state["attributes"].get("friendly_name") == "E2E Illuminance",
        "created with the prefixed entity ID and the source's name",
    )
    # Bright from 25 lx and dark below 15 lx: 18 and 22 hold the current state.
    for lux, expected, holds in (
        (100, "on", False),
        (18, "on", True),
        (12, "off", False),
        (22, "off", True),
    ):
        client.set_state(RAW_ILLUMINANCE, lux)
        client.wait_state(
            RAW_ILLUMINANCE,
            lambda state, lux=lux: state["state"] in {str(lux), f"{lux}.0"},
            f"at {lux} lx",
        )
        description = f"{expected} at {lux} lx with the discovered 20 +/- 5 lx band"
        if holds:
            assert_state_stays(
                client,
                DISCOVERED_ILLUMINANCE,
                lambda state, expected=expected: state["state"] == expected,
                description,
                duration=1,
            )
        else:
            client.wait_state(
                DISCOVERED_ILLUMINANCE,
                lambda state, expected=expected: state["state"] == expected,
                description,
            )
    expect_abort(start_menu(client, "discover_illuminance"), "no_candidates")
    remove_entry_and_entity(
        client, entry_id_by_title(client, "E2E Illuminance"), DISCOVERED_ILLUMINANCE
    )
    if lux_before not in {"unknown", "unavailable"}:
        client.set_state(RAW_ILLUMINANCE, float(lux_before))
    print(
        "PASS: illuminance discovery rejected a latched band and applied its defaults"
    )


def run_entity_id_taken_scenario(client: HomeAssistantClient) -> None:
    """A taken entity ID is rejected, and the form returns prefilled for a new one."""
    payload = {
        "name": "E2E Rename",
        "occupancy_source": RAW_MOTION,
        "occupancy_timeout": 1,
        "advanced": {"false_detection_grace": 0, "clear_after_unavailable_timeout": 1},
    }
    first = finish_creation(
        submit_create(client, "occupancy", payload), "First E2E Rename"
    )
    client.wait_state("binary_sensor.e2e_rename", lambda _state: True, "created")
    result = submit_create(client, "occupancy", payload)
    expect_step(result, "confirm_entity_id")
    result = client.continue_flow(result, {"next_step_id": "entity_id_change"})
    expect_step(result, "occupancy")
    for field in ("name", "occupancy_source"):
        if form_suggested(result, field) != payload[field]:
            raise AssertionError(f"The returned form lost its {field}: {result}")
    result = client.continue_flow(
        result,
        {**payload, "advanced": {**payload["advanced"], "entity_id": "e2e_renamed"}},
    )
    second = finish_creation(result, "Renamed E2E Rename")
    client.wait_state(
        "binary_sensor.e2e_renamed",
        lambda state: state["attributes"].get("friendly_name") == "E2E Rename",
        "created under the new entity ID",
    )
    wait_entity_absent(client, "binary_sensor.e2e_rename_2")
    remove_entry_and_entity(client, first, "binary_sensor.e2e_rename")
    remove_entry_and_entity(client, second, "binary_sensor.e2e_renamed")
    print("PASS: changing a taken entity ID returned the prefilled form")


def run_entity_id_change_scenarios(client: HomeAssistantClient) -> None:
    """Entity IDs changed in the registry are followed, without acting on the room."""
    client.set_state(RAW_MOTION, "off")
    occupancy_id = create_virtual_occupancy(
        client, "E2E Rn Occupancy", RAW_MOTION, "e2e_rn_occupancy"
    )
    light_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Rn",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 3,
            "sensors": {"occupancy_sensor": ENTITY_ID_CHANGE_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "warning": {},
            "advanced": {"entity_id": "e2e_rn"},
        },
        "E2E Rn Light",
    )
    for entry_id in (occupancy_id, light_id):
        assert_entry_loaded(client, entry_id)

    def change_entity_id_and_wait(
        old_entity_id: str, new_entity_id: str, expected: str
    ) -> None:
        client.change_entity_id(old_entity_id, new_entity_id)
        client.wait_state(
            new_entity_id,
            lambda state: state["state"] == expected,
            f"{expected} as {new_entity_id}",
        )
        wait_entity_absent(client, old_entity_id)

    # The occupancy sensor changes entity ID mid-visit: the light stays
    # occupied and hears the clear under the new one.
    client.set_state(RAW_MOTION, "on")
    wait_machine_state(client, "occupied", ENTITY_ID_CHANGE_LIGHT)
    change_entity_id_and_wait(
        ENTITY_ID_CHANGE_OCCUPANCY, ENTITY_ID_CHANGE_PRESENCE, "on"
    )
    wait_stored_entry(
        light_id,
        lambda cfg: cfg.get("occupancy_sensor") == ENTITY_ID_CHANGE_PRESENCE,
        "rewritten to the occupancy sensor's new entity ID",
    )
    wait_machine_state(client, "occupied", ENTITY_ID_CHANGE_LIGHT)
    assert_state_stays(
        client,
        ENTITY_ID_CHANGE_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
            and state["attributes"].get("last_off_manual") is None
        ),
        "on and occupied through its occupancy sensor's entity ID change",
        duration=2,
    )
    client.set_state(RAW_MOTION, "off")
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the clear heard under the new entity ID",
        timeout=15,
    )
    wait_machine_state(client, "idle", ENTITY_ID_CHANGE_LIGHT)

    # A light turned off manually in an occupied room stays off while its real
    # light, the motion source and the occupancy sensor all have their entity
    # IDs changed.
    client.set_state(RAW_MOTION, "on")
    wait_machine_state(client, "occupied", ENTITY_ID_CHANGE_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": ENTITY_ID_CHANGE_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    turned_off = wait_machine_state(client, "idle", ENTITY_ID_CHANGE_LIGHT)[
        "attributes"
    ]["last_off_manual"]
    change_entity_id_and_wait(RAW_TIMER_LIGHT, ENTITY_ID_CHANGE_BULB, "off")
    change_entity_id_and_wait(RAW_MOTION, ENTITY_ID_CHANGE_MOTION, "on")
    change_entity_id_and_wait(
        ENTITY_ID_CHANGE_PRESENCE, ENTITY_ID_CHANGE_OCCUPANCY, "on"
    )
    wait_stored_entry(
        light_id,
        lambda cfg: (
            cfg.get("lights") == [ENTITY_ID_CHANGE_BULB]
            and cfg.get("occupancy_sensor") == ENTITY_ID_CHANGE_OCCUPANCY
        ),
        "rewritten to the real light's and sensor's new entity IDs",
    )
    wait_stored_entry(
        occupancy_id,
        lambda cfg: cfg.get("occupancy_source") == ENTITY_ID_CHANGE_MOTION,
        "rewritten to the motion source's new entity ID",
    )
    wait_machine_state(client, "idle", ENTITY_ID_CHANGE_LIGHT)
    assert_state_stays(
        client,
        ENTITY_ID_CHANGE_BULB,
        lambda state: state["state"] == "off",
        "off: an entity ID change is not a new visit",
        duration=3,
    )
    state = client.state(ENTITY_ID_CHANGE_LIGHT)
    if state["attributes"].get("last_off_manual") != turned_off:
        raise AssertionError(f"The entity ID changes moved the manual off: {state}")
    if client.state(ENTITY_ID_CHANGE_OCCUPANCY)["state"] != "on":
        raise AssertionError(
            "The occupancy sensor lost its visit to the entity ID changes"
        )

    # The next visit arrives through the new entity IDs and lights the bulb.
    client.set_state(ENTITY_ID_CHANGE_MOTION, "off")
    client.wait_state(
        ENTITY_ID_CHANGE_OCCUPANCY, lambda state: state["state"] == "off", "clear"
    )
    client.set_state(ENTITY_ID_CHANGE_MOTION, "on")
    client.wait_state(
        ENTITY_ID_CHANGE_BULB,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        "lit under its new entity ID by the next visit",
    )
    wait_machine_state(client, "occupied", ENTITY_ID_CHANGE_LIGHT)
    client.set_state(ENTITY_ID_CHANGE_MOTION, "off")
    client.wait_state(
        ENTITY_ID_CHANGE_BULB, lambda state: state["state"] == "off", "off", timeout=15
    )

    # Back to the entity IDs the other scenarios use.
    change_entity_id_and_wait(ENTITY_ID_CHANGE_BULB, RAW_TIMER_LIGHT, "off")
    change_entity_id_and_wait(ENTITY_ID_CHANGE_MOTION, RAW_MOTION, "off")
    wait_stored_entry(
        light_id,
        lambda cfg: cfg.get("lights") == [RAW_TIMER_LIGHT],
        "rewritten back to the real light's first entity ID",
    )

    # The light's own Auto-off switch changes entity ID while off: the hold is kept.
    def held(expected: bool) -> Callable[[dict[str, Any]], bool]:
        return lambda state: state["attributes"].get("auto_off_held") is expected

    client.call_service("switch", "turn_off", {"entity_id": ENTITY_ID_CHANGE_SWITCH})
    client.wait_state(ENTITY_ID_CHANGE_LIGHT, held(True), "held by its Auto-off switch")
    change_entity_id_and_wait(ENTITY_ID_CHANGE_SWITCH, ENTITY_ID_CHANGE_HOLD, "off")
    assert_state_stays(
        client,
        ENTITY_ID_CHANGE_LIGHT,
        held(True),
        "held through its switch's entity ID change",
    )
    client.call_service("switch", "turn_on", {"entity_id": ENTITY_ID_CHANGE_HOLD})
    client.wait_state(
        ENTITY_ID_CHANGE_LIGHT, held(False), "released under the new entity ID"
    )

    # The occupancy sensor is disabled mid-visit: it stops holding the light,
    # which turns off after its timeout instead of staying on.
    client.set_state(RAW_MOTION, "on")
    wait_machine_state(client, "occupied", ENTITY_ID_CHANGE_LIGHT)
    client.disable_entity(ENTITY_ID_CHANGE_OCCUPANCY)
    wait_entity_absent(client, ENTITY_ID_CHANGE_OCCUPANCY)
    wait_machine_state(client, "active", ENTITY_ID_CHANGE_LIGHT)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after a timeout once its occupancy sensor was disabled",
        timeout=15,
    )
    state = wait_machine_state(client, "idle", ENTITY_ID_CHANGE_LIGHT)
    if state["attributes"].get("last_off_manual") != turned_off:
        raise AssertionError(f"The disabled sensor read as a manual off: {state}")
    client.set_state(RAW_MOTION, "off")
    remove_entry_and_entity(client, light_id, ENTITY_ID_CHANGE_LIGHT)
    client.remove_entry(occupancy_id)
    wait_entry_removed(client, occupancy_id, "The disabled occupancy sensor")
    print("PASS: entity ID changes were followed without acting on the room")


def run_illuminance_source_scenario(client: HomeAssistantClient) -> None:
    """A changed source starts over instead of keeping the old source's reading."""
    lux_before = client.state(RAW_ILLUMINANCE)["state"]

    def set_lux(lux: float) -> None:
        client.set_state(RAW_ILLUMINANCE, lux)
        client.wait_state(
            RAW_ILLUMINANCE,
            lambda state: float(state["state"]) == lux,
            f"at {lux} lx",
        )

    def choose_source(source: str) -> None:
        result = client.start_flow(options_entry_id=entry_id)
        expect_step(result, "illuminance")
        result = client.continue_flow(
            result,
            {
                "name": "E2E Src Illuminance",
                "illuminance_source": source,
                "illuminance_threshold": 10,
                "illuminance_hysteresis": 1,
            },
            options=True,
        )
        finish_options(result, "Illuminance source")

    set_lux(50)
    entry_id = create_virtual_illuminance(
        client, "E2E Src Illuminance", "e2e_src_illuminance"
    )
    client.wait_state(
        SOURCE_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )
    # 9.5 lx is inside the 9 to 11 lx band: bright only because it was.
    set_lux(9.5)
    assert_state_stays(
        client, SOURCE_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )

    choose_source("sensor.e2e_no_such_lux")
    client.wait_state(
        SOURCE_ILLUMINANCE,
        lambda state: state["state"] == "unavailable",
        "unavailable with a source that has no reading",
    )
    assert_state_stays(
        client,
        SOURCE_ILLUMINANCE,
        lambda state: state["state"] == "unavailable",
        "unavailable, not bright from the old source",
    )
    # Its first reading is judged on the bare threshold, not from bright.
    choose_source(RAW_ILLUMINANCE)
    client.wait_state(
        SOURCE_ILLUMINANCE,
        lambda state: state["state"] == "off",
        "dark at 9.5 lx, judged afresh",
    )
    remove_entry_and_entity(client, entry_id, SOURCE_ILLUMINANCE)
    if lux_before not in {"unknown", "unavailable"}:
        client.set_state(RAW_ILLUMINANCE, float(lux_before))
    print("PASS: a changed illuminance source started over from its own reading")


def create_sun_schedule(
    client: HomeAssistantClient,
    name: str,
    entity_id: str,
    start: dict[str, Any],
    end: dict[str, Any],
) -> str:
    """Create a time-window schedule whose edges are sun events."""
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"})
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": name,
            "start": start,
            "end": end,
            "advanced": {"entity_id": entity_id},
        },
    )
    return finish_creation(result, name)


def run_sun_window_scenario(client: HomeAssistantClient) -> None:
    """Sun event window edges agree with Home Assistant's own sun."""
    night_id = create_sun_schedule(
        client, "E2E Night", "e2e_night", {"sun": "sunset"}, {"sun": "sunrise"}
    )
    daylight_id = create_sun_schedule(
        client,
        "E2E Daylight",
        "e2e_daylight",
        {"sun": "sunrise", "offset": -60},
        {"sun": "sunset", "offset": 60},
    )
    for entry_id in (night_id, daylight_id):
        assert_entry_loaded(client, entry_id)
    hour = timedelta(hours=1)

    minute = timedelta(minutes=1)

    def sun() -> tuple[bool, datetime, datetime]:
        """Whether the sun is down, and its next rising and setting."""
        state = client.state("sun.sun")
        return (
            state["state"] == "below_horizon",
            datetime.fromisoformat(state["attributes"]["next_rising"]),
            datetime.fromisoformat(state["attributes"]["next_setting"]),
        )

    def night_agrees(state: dict[str, Any]) -> bool:
        down, rising, setting = sun()
        return state["state"] == ("on" if down else "off") and near(
            state["attributes"].get("next_change"),
            rising if down else setting,
            60,
        )

    def daylight_agrees(state: dict[str, Any]) -> bool:
        down, rising, setting = sun()
        now = datetime.now(UTC)
        next_change = parse_ts(state["attributes"].get("next_change"))
        if next_change is None:
            return False
        if state["state"] == "off":
            return down and abs(next_change - (rising - hour)) <= minute
        if not down or now >= rising - hour - minute:
            return abs(next_change - (setting + hour)) <= minute
        # Within an hour after sunset, the window ends at that sunset plus an hour.
        return now < next_change <= now + hour + minute

    client.wait_state(
        "binary_sensor.e2e_night",
        night_agrees,
        "on exactly while sun.sun is below the horizon, ending at its next rising",
    )
    client.wait_state(
        "binary_sensor.e2e_daylight",
        daylight_agrees,
        "on from an hour before sunrise to an hour after sunset, per sun.sun",
    )
    remove_entry_and_entity(client, night_id, "binary_sensor.e2e_night")
    remove_entry_and_entity(client, daylight_id, "binary_sensor.e2e_daylight")
    print("PASS: sunrise and sunset window edges, with offsets, matched sun.sun")


def run_time_window_scenario(client: HomeAssistantClient) -> None:
    """A fixed time window starts and ends on its own clock, reporting boundaries."""
    now = datetime.now(UTC).replace(microsecond=0)
    start_at = now + timedelta(seconds=15)
    end_at = now + timedelta(seconds=35)
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"})
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Time Window",
            "start": {"time": start_at.strftime("%H:%M:%S")},
            "end": {"time": end_at.strftime("%H:%M:%S")},
            "advanced": {"entity_id": "e2e_time_window"},
        },
    )
    entry_id = finish_creation(result, "Time-window schedule")
    assert_entry_loaded(client, entry_id)
    client.wait_state(
        TIME_WINDOW_SCHEDULE,
        lambda state: (
            state["state"] == "off"
            and near(state["attributes"].get("next_change"), start_at)
            and state["attributes"].get("current_window_start") is None
            and state["attributes"].get("inverted") is False
        ),
        "off before the window, pointing at its start",
    )
    client.wait_state(
        TIME_WINDOW_SCHEDULE,
        lambda state: (
            state["state"] == "on"
            and near(state["attributes"].get("current_window_start"), start_at)
            and near(state["attributes"].get("next_change"), end_at)
        ),
        "on at the window start, pointing at its end",
        timeout=30,
    )
    if datetime.now(UTC) < start_at - timedelta(seconds=1):
        raise AssertionError("The window started before its start time")
    client.wait_state(
        TIME_WINDOW_SCHEDULE,
        lambda state: (
            state["state"] == "off"
            and near(
                state["attributes"].get("next_change"), start_at + timedelta(days=1)
            )
        ),
        "off at the window end, pointing at tomorrow's start",
        timeout=30,
    )
    if datetime.now(UTC) < end_at - timedelta(seconds=1):
        raise AssertionError("The window ended before its end time")
    remove_entry_and_entity(client, entry_id, TIME_WINDOW_SCHEDULE)
    print(
        "PASS: a fixed time window started and ended on time with its edge attributes"
    )


def run_physical_brightness_scenarios(client: HomeAssistantClient) -> None:
    """Physical brightness 0 counts as off; 0 -> non-zero is a turn-on."""
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Physical Brightness",
            "lights": [RAW_MULTI_DIMMER, RAW_MULTI_ON_OFF],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_physical_brightness"},
        },
        "Physical brightness light",
    )
    assert_entry_loaded(client, entry_id)
    client.wait_state(
        PHYSICAL_BRIGHTNESS_LIGHT, lambda state: state["state"] == "off", "off"
    )

    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 100})
    first_on = client.wait_state(
        PHYSICAL_BRIGHTNESS_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("last_on_physical") is not None
        ),
        "active after a physical turn-on of one member",
    )["attributes"]["last_on_physical"]

    # A member reporting on at brightness 0 counts as off; with the other
    # member off, every real light is off and the virtual light goes idle.
    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 0})
    client.wait_state(
        PHYSICAL_BRIGHTNESS_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("last_brightness_change_physical") is not None
        ),
        "idle: a member physically dimmed to 0 counts as off",
    )

    # 0 -> non-zero on an idle light is a physical turn-on.
    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 120})
    client.wait_state(
        PHYSICAL_BRIGHTNESS_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("last_on_physical") not in (None, first_on)
            and state["attributes"].get("brightness") == 120
        ),
        "active again with a fresh physical turn-on timestamp and the dimmed "
        "brightness",
    )

    # Every member physically switched off -> idle; one still on keeps it on.
    client.set_state(RAW_MULTI_ON_OFF, "on", {})
    client.set_state(RAW_MULTI_DIMMER, "off", {})
    assert_state_stays(
        client,
        PHYSICAL_BRIGHTNESS_LIGHT,
        lambda state: state["state"] == "on",
        "on while one member is still physically on",
    )
    client.set_state(RAW_MULTI_ON_OFF, "off", {})
    client.wait_state(
        PHYSICAL_BRIGHTNESS_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
        ),
        "idle once every member is physically off",
    )
    remove_entry_and_entity(client, entry_id, PHYSICAL_BRIGHTNESS_LIGHT)
    print(
        "PASS: physical brightness 0 reads as off, 0 -> on as a turn-on, all off as "
        "idle"
    )


def run_restart_effect_prepare() -> None:
    """Enter a live effect stage (dim + recolor) and leave it for a restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Restart Effect",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "warning": {
                "effect_duration": 10,
                "effect_brightness": 20,
                "effect_rgb_color": [255, 0, 0],
            },
            "advanced": {"entity_id": "e2e_restart_effect"},
        },
        "Restart-effect light",
    )
    wait_entry_loaded(client, entry_id)
    client.wait_state(
        RESTART_EFFECT_LIGHT, lambda state: state["state"] == "off", "off"
    )
    # A second light runs the same sequence on a member that loads late.
    late_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Restart Effect Late",
            "lights": [RAW_COLOR_TEMP],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "warning": {
                "effect_duration": 10,
                "effect_brightness": 20,
                "effect_color_temp": 5000,
            },
            "advanced": {"entity_id": "e2e_restart_effect_late"},
        },
        "Late restart-effect light",
    )
    wait_entry_loaded(client, late_entry_id)
    client.set_startup_delay(RAW_COLOR_TEMP, UNREADABLE_MEMBER_DELAY)
    set_timer_motion(client, True)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "on", "on")
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "on", "on")
    client.call_service(
        "light", "turn_on", {"entity_id": RESTART_EFFECT_LIGHT, "hs_color": [240, 100]}
    )
    client.call_service(
        "light",
        "turn_on",
        {"entity_id": RESTART_EFFECT_LATE_LIGHT, "color_temp_kelvin": 3000},
    )
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            state["attributes"].get("brightness") == pct(60)
            and state["attributes"].get("color_temp_kelvin") == 3000
        ),
        "3000 K at 60 % before the sequence",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["attributes"].get("brightness") == pct(60)
            and list(state["attributes"].get("rgb_color") or []) == [0, 0, 255]
        ),
        "blue at 60 % before the sequence",
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", RESTART_EFFECT_LIGHT)
    client.wait_state(
        RESTART_EFFECT_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "effect"
            and state["attributes"].get("warning_active") is True
            and state["attributes"].get("pre_warn_brightness") == pct(60)
            and (
                hs := (state["attributes"].get("pre_warn_color") or {}).get("hs_color")
            )
            and abs(hs[0] - 240) < 1
        ),
        "in its effect stage with the pre-warning look saved",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["attributes"].get("brightness") == pct(20)
            and list(state["attributes"].get("rgb_color") or []) == [255, 0, 0]
        ),
        "showing the effect brightness and red",
    )
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            state["attributes"].get("brightness") == pct(20)
            and state["attributes"].get("color_temp_kelvin") == 5000
        ),
        "showing the effect brightness and 5000 K",
    )
    client.wait_state(
        RESTART_EFFECT_LATE_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "effect"
            and state["attributes"].get("pre_warn_brightness") == pct(60)
        ),
        "in its effect stage with the pre-warning look saved",
    )
    RESTART_EFFECT_SNAPSHOT.write_text(
        json.dumps({"entry_id": entry_id, "late_entry_id": late_entry_id})
    )
    print("PASS: live effect stage prepared for a container restart")


def run_restart_effect_verify() -> None:
    """Restored mid-effect, the light gets its pre-warning look back, then finishes."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(RESTART_EFFECT_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["entry_id"])
    wait_entry_loaded(client, snapshot["late_entry_id"])
    # The other light's member has not loaded: it seeds off and keeps the
    # snapshot instead of taking the unreadable member for a finished off.
    client.wait_state(
        RESTART_EFFECT_LATE_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("warning_active") is True
            and state["attributes"].get("pre_warn_brightness") == pct(60)
            and (state["attributes"].get("pre_warn_color") or {}).get(
                "color_temp_kelvin"
            )
            == 3000
        ),
        "off with the pre-warning look kept for the unreadable member",
        timeout=WAIT_TIMEOUT,
    )
    expect_still_loading(client, RAW_COLOR_TEMP)
    client.wait_state(
        RESTART_EFFECT_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("warning_active") is False
            and state["attributes"].get("pre_warn_brightness") is None
            and state["attributes"].get("pre_warn_color") is None
        ),
        "restored active with the interrupted effect undone",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(60)
            and list(state["attributes"].get("rgb_color") or []) == [0, 0, 255]
        ),
        "back at the pre-warning 60 % blue",
        timeout=WAIT_TIMEOUT,
    )
    # A fresh timer runs: effect again, then off, and nothing turns it on again.
    client.wait_state(
        RESTART_EFFECT_LIGHT,
        lambda state: state["attributes"].get("molight_state") == "effect",
        "in a fresh effect stage",
        timeout=20,
    )
    client.wait_state(
        RAW_MULTI_RGB, lambda state: state["state"] == "off", "off", timeout=20
    )
    wait_machine_state(client, "idle", RESTART_EFFECT_LIGHT)
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off (no turn-on)",
        duration=2.5,
    )
    client.remove_entry(snapshot["entry_id"])
    wait_entity_absent(client, RESTART_EFFECT_LIGHT)
    wait_entry_removed(client, snapshot["entry_id"], "Temporary restart-effect light")
    print(
        "PASS: restart mid-effect restored the pre-warning look, then finished cleanly"
    )

    # The unreadable member reports in still showing the effect stage.
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(60)
            and state["attributes"].get("color_temp_kelvin") == 3000
        ),
        "back at the pre-warning 60 % and 3000 K once it loaded",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        RESTART_EFFECT_LATE_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(60)
            and state["attributes"].get("color_temp_kelvin") == 3000
            and state["attributes"].get("warning_active") is False
            and state["attributes"].get("pre_warn_brightness") is None
        ),
        "on at the pre-warning look with the interrupted effect undone",
    )
    client.wait_state(
        RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off", timeout=30
    )
    wait_machine_state(client, "idle", RESTART_EFFECT_LATE_LIGHT)
    remove_entry_and_entity(
        client, snapshot["late_entry_id"], RESTART_EFFECT_LATE_LIGHT
    )
    print(
        "PASS: a member that loaded late after a restart mid-effect got its "
        "pre-warning look back"
    )


def set_door_hold(client: HomeAssistantClient, light: str, on: bool) -> None:
    """Use the idle door sensor as a keep-on entity in the scenarios suite."""
    client.set_state(RAW_DOOR, "on" if on else "off")
    client.wait_state(
        light,
        lambda state: state["attributes"].get("auto_off_held") is on,
        "held" if on else "released",
    )


def run_hold_release_scenarios(client: HomeAssistantClient) -> None:
    """Release under a forced-off rule turns off now; a hold mid-warning cancels it."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    illuminance_entry_id = create_entry(
        client,
        "illuminance",
        {
            "name": "E2E Hold Illuminance",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 0,
            "advanced": {"entity_id": "e2e_hold_illuminance"},
        },
        "Hold illuminance",
    )
    rules_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Hold Rules",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "illuminance_sensor": HOLD_ILLUMINANCE,
                "illuminance_mode": "control",
                "schedule_sensor": END_SCHEDULE,
                "schedule_mode": "gate_turn_off",
                "keep_on_entities": [RAW_DOOR],
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_hold_rules"},
        },
        "Hold-rules light",
    )
    for entry_id in (schedule_entry_id, illuminance_entry_id, rules_entry_id):
        assert_entry_loaded(client, entry_id)
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(HOLD_ILLUMINANCE, lambda state: state["state"] == "off", "dark")
    set_end_schedule(client, True)

    # Held, then bright in control mode: off is suppressed until the release.
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_door_hold(client, HOLD_RULES_LIGHT, True)
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(HOLD_ILLUMINANCE, lambda state: state["state"] == "on", "bright")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: bright-forces-off is suspended while held",
        duration=2,
    )
    set_timer_motion(client, False)
    set_door_hold(client, HOLD_RULES_LIGHT, False)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off on release: bright in control mode applies now",
    )
    wait_machine_state(client, "idle", HOLD_RULES_LIGHT)
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(HOLD_ILLUMINANCE, lambda state: state["state"] == "off", "dark")

    # Held, then the gate window ends: the schedule end off is pending until the
    # release.
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_door_hold(client, HOLD_RULES_LIGHT, True)
    set_end_schedule(client, False)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: the gate window's end is suspended while held",
        duration=2,
    )
    set_timer_motion(client, False)
    set_door_hold(client, HOLD_RULES_LIGHT, False)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off on release: the ended gate window applies now",
    )
    wait_machine_state(client, "idle", HOLD_RULES_LIGHT)
    remove_entry_and_entity(client, rules_entry_id, HOLD_RULES_LIGHT)
    remove_entry_and_entity(client, illuminance_entry_id, HOLD_ILLUMINANCE)
    remove_entry_and_entity(client, schedule_entry_id, END_SCHEDULE)

    # A hold engaged mid-warning cancels it and restores the pre-warning look.
    warn_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Hold Warn",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 6,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "keep_on_entities": [RAW_DOOR],
            },
            "behavior": {"auto_on_brightness": 60},
            "warning": {"warn_duration": 3, "warn_brightness": 20},
            "advanced": {"entity_id": "e2e_hold_warn"},
        },
        "Hold-warn light",
    )
    assert_entry_loaded(client, warn_entry_id)
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["attributes"].get("brightness") == pct(20),
        "dimmed to the warn brightness",
        timeout=15,
    )
    set_door_hold(client, HOLD_WARN_LIGHT, True)
    client.wait_state(
        HOLD_WARN_LIGHT,
        lambda state: (
            state["attributes"].get("warning_active") is False
            and state["attributes"].get("pre_warn_brightness") is None
        ),
        "out of its warning once held",
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["attributes"].get("brightness") == pct(60),
        "restored to the pre-warning brightness",
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the old finish time while held",
        duration=5,
    )
    set_door_hold(client, HOLD_WARN_LIGHT, False)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the fresh timer that the release started",
        timeout=15,
    )
    wait_machine_state(client, "idle", HOLD_WARN_LIGHT)
    remove_entry_and_entity(client, warn_entry_id, HOLD_WARN_LIGHT)
    print(
        "PASS: hold release applies ended-window/bright offs; a hold cancels a warning"
    )


def run_hold_restart_prepare() -> None:
    """Leave a held-on light whose keep-on entity is unavailable across a restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Hold Boot",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 4,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "keep_on_entities": [RAW_REMOVAL_MOTION],
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_hold_boot"},
        },
        "Hold-boot light",
    )
    wait_entry_loaded(client, entry_id)
    client.set_state(RAW_REMOVAL_MOTION, "on")
    client.wait_state(
        HOLD_BOOT_LIGHT,
        lambda state: state["attributes"].get("auto_off_held") is True,
        "held",
    )
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, False)
    client.set_available(RAW_REMOVAL_MOTION, False)
    assert_state_stays(
        client,
        HOLD_BOOT_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("auto_off_held") is True
        ),
        "still held: an unavailable keep-on entity keeps its last known value",
        duration=5,
    )
    HOLD_RESTART_SNAPSHOT.write_text(json.dumps({"entry_id": entry_id}))
    print(
        "PASS: held light prepared with its keep-on entity unavailable for the restart"
    )


def run_hold_restart_verify() -> None:
    """A keep-on entity unavailable at startup counts as not holding."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(HOLD_RESTART_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["entry_id"])
    client.wait_state(
        HOLD_BOOT_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("auto_off_held") is False
        ),
        "restored on but not held: the keep-on entity is unavailable at startup",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the fresh timer that an unheld restored light gets",
        timeout=12,
    )
    wait_machine_state(client, "idle", HOLD_BOOT_LIGHT)
    client.set_available(RAW_REMOVAL_MOTION, True)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.remove_entry(snapshot["entry_id"])
    wait_entity_absent(client, HOLD_BOOT_LIGHT)
    wait_entry_removed(client, snapshot["entry_id"], "Temporary hold-boot light")
    print(
        "PASS: an unavailable keep-on entity at startup did not hold the restored light"
    )


def create_grace_occupancy(
    client: HomeAssistantClient, name: str, source: str, entity_id: str
) -> str:
    """Create an occupancy sensor that classifies blips as false detections."""
    return create_entry(
        client,
        "occupancy",
        {
            "name": name,
            "occupancy_source": source,
            "occupancy_timeout": 2,
            "advanced": {
                "false_detection_grace": 1,
                "clear_after_unavailable_timeout": 1,
                "entity_id": entity_id,
            },
        },
        name,
    )


def set_source(client: HomeAssistantClient, raw: str, virtual: str, on: bool) -> None:
    """Drive an occupancy source and wait for its virtual sensor to read it."""
    state = "on" if on else "off"
    client.set_state(raw, state)
    client.wait_state(virtual, lambda current: current["state"] == state, state)


def run_maintain_scenarios(client: HomeAssistantClient) -> None:
    """Maintain holds a manually lit light; only false-detection clears from both
    sensors get the off delay."""
    manual_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Maintain Manual",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 4,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"maintain_occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_maintain_manual"},
        },
        "Maintain-manual light",
    )
    assert_entry_loaded(client, manual_entry_id)
    client.call_service("light", "turn_on", {"entity_id": MAINTAIN_MANUAL_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "active", MAINTAIN_MANUAL_LIGHT)
    set_timer_motion(client, True)
    wait_machine_state(client, "occupied", MAINTAIN_MANUAL_LIGHT)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the timeout: the maintain occupancy sensor holds a manually lit light",
        duration=5,
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", MAINTAIN_MANUAL_LIGHT)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=10
    )
    remove_entry_and_entity(client, manual_entry_id, MAINTAIN_MANUAL_LIGHT)

    trigger_entry_id = create_grace_occupancy(
        client, "E2E Grace Trigger", RAW_MOTION, "e2e_grace_trigger"
    )
    maintain_entry_id = create_grace_occupancy(
        client, "E2E Grace Maintain", RAW_REMOVAL_MOTION, "e2e_grace_maintain"
    )
    both_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Grace Both",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": GRACE_TRIGGER,
                "maintain_occupancy_sensor": GRACE_MAINTAIN,
            },
            "behavior": {"auto_on_brightness": 60, "false_detection_off_delay": 1},
            "advanced": {"entity_id": "e2e_grace_both"},
        },
        "Grace-both light",
    )
    for entry_id in (trigger_entry_id, maintain_entry_id, both_entry_id):
        assert_entry_loaded(client, entry_id)

    # Both clears false (blips shorter than timeout + grace): off delay.
    set_source(client, RAW_MOTION, GRACE_TRIGGER, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_source(client, RAW_REMOVAL_MOTION, GRACE_MAINTAIN, True)
    set_source(client, RAW_MOTION, GRACE_TRIGGER, False)
    client.wait_state(
        GRACE_TRIGGER,
        lambda state: state["attributes"].get("last_clear_false_detection") is True,
        "flagging the trigger blip as false",
    )
    assert_state_stays(
        client,
        GRACE_BOTH_LIGHT,
        lambda state: state["attributes"].get("molight_state") == "occupied",
        "occupied: the maintain occupancy sensor still holds after the trigger's "
        "false-detection clear",
    )
    set_source(client, RAW_REMOVAL_MOTION, GRACE_MAINTAIN, False)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off after the false-detection off delay: both sensors flagged their "
        "clears as false",
        timeout=4,
    )
    wait_machine_state(client, "idle", GRACE_BOTH_LIGHT)

    # A genuine detection on the maintain side earns the turn-off timer.
    set_source(client, RAW_MOTION, GRACE_TRIGGER, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_source(client, RAW_REMOVAL_MOTION, GRACE_MAINTAIN, True)
    set_source(client, RAW_MOTION, GRACE_TRIGGER, False)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on",
        duration=3.5,
    )
    set_source(client, RAW_REMOVAL_MOTION, GRACE_MAINTAIN, False)
    client.wait_state(
        GRACE_MAINTAIN,
        lambda state: state["attributes"].get("last_clear_false_detection") is False,
        "clearing a genuine maintain visit",
    )
    wait_machine_state(client, "countdown", GRACE_BOTH_LIGHT)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the false-detection off delay: one genuine clear earns the timer",
        duration=4,
    )
    client.call_service("light", "turn_off", {"entity_id": GRACE_BOTH_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    for entry_id, entity_id in (
        (both_entry_id, GRACE_BOTH_LIGHT),
        (trigger_entry_id, GRACE_TRIGGER),
        (maintain_entry_id, GRACE_MAINTAIN),
    ):
        remove_entry_and_entity(client, entry_id, entity_id)
    print(
        "PASS: maintain holds a manual light; only false-detection clears from both "
        "sensors get the false-detection off delay"
    )


def run_maintain_restart_prepare() -> None:
    """Leave a manually lit light held by its maintain occupancy sensor across a
    restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Maintain Boot",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 4,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"maintain_occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_maintain_boot"},
        },
        "Maintain-boot light",
    )
    wait_entry_loaded(client, entry_id)
    client.call_service("light", "turn_on", {"entity_id": MAINTAIN_BOOT_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, True)
    wait_machine_state(client, "occupied", MAINTAIN_BOOT_LIGHT)
    MAINTAIN_RESTART_SNAPSHOT.write_text(json.dumps({"entry_id": entry_id}))
    print("PASS: maintain-held light prepared for a container restart")


def run_maintain_restart_verify() -> None:
    """A light on with its maintain occupancy sensor on at startup is occupied, not
    timed."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(MAINTAIN_RESTART_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["entry_id"])
    client.wait_state(
        MAINTAIN_BOOT_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
        ),
        "restored occupied by the maintain occupancy sensor",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the timeout: maintain holds the restored light",
        duration=5,
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", MAINTAIN_BOOT_LIGHT)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=10
    )
    client.remove_entry(snapshot["entry_id"])
    wait_entity_absent(client, MAINTAIN_BOOT_LIGHT)
    wait_entry_removed(client, snapshot["entry_id"], "Temporary maintain-boot light")
    print("PASS: a maintain-held light restored occupied and released normally")


def create_door_gate_light(client: HomeAssistantClient, door_mode: str) -> str:
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Door Gate",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "door_sensor": RAW_DOOR,
                "door_mode": door_mode,
                "schedule_sensor": END_SCHEDULE,
                "schedule_mode": "gate_turn_off",
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_door_gate"},
        },
        f"Door-gate {door_mode} light",
    )


def run_door_gate_scenarios(client: HomeAssistantClient) -> None:
    """A standing-open door at the gate lift: ignored in open, adopted in open_close."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    assert_entry_loaded(client, schedule_entry_id)
    set_end_schedule(client, False)
    client.set_state(RAW_DOOR, "off")

    entry_id = create_door_gate_light(client, "open")
    assert_entry_loaded(client, entry_id)
    client.set_state(RAW_DOOR, "on")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: an opening outside the gate window does not light the room",
    )
    set_end_schedule(client, True)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: in On open mode a door already standing open does nothing "
        "at the gate lift",
        duration=2,
    )
    client.set_state(RAW_DOOR, "off")
    client.set_state(RAW_DOOR, "on")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "active", DOOR_GATE_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": DOOR_GATE_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    set_end_schedule(client, False)
    remove_entry_and_entity(client, entry_id, DOOR_GATE_LIGHT)

    entry_id = create_door_gate_light(client, "open_close")
    assert_entry_loaded(client, entry_id)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: the standing-open door is gated outside the window",
    )
    set_end_schedule(client, True)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: an Open & close door standing open is re-checked at the gate lift",
    )
    wait_machine_state(client, "occupied", DOOR_GATE_LIGHT)
    client.set_state(RAW_DOOR, "off")
    wait_machine_state(client, "countdown", DOOR_GATE_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": DOOR_GATE_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    set_end_schedule(client, False)
    remove_entry_and_entity(client, entry_id, DOOR_GATE_LIGHT)
    remove_entry_and_entity(client, schedule_entry_id, END_SCHEDULE)
    print(
        "PASS: standing-open door at gate lift: ignored in On open mode, "
        "adopted in Open & close mode"
    )


def state_triggers(entity_id: str, to: str, *, stored: bool = False) -> list[dict]:
    """A state trigger as the trigger editor submits it, or as it is stored."""
    return [
        {
            "platform" if stored else "trigger": "state",
            "entity_id": [entity_id],
            "to": to,
        }
    ]


def expect_trigger_events(
    client: HomeAssistantClient, light: str, source: str, description: str
) -> None:
    """A trigger entity going on lights the room; its going off is a manual off."""
    events = light.replace("light.", "event.") + "_events"
    client.set_state(source, "on")
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == pct(60)
        ),
        f"on at the auto-on brightness by the turn-on trigger {description}",
    )
    lit = wait_machine_state(client, "active", light)
    if lit["attributes"].get("last_on_turn_on_trigger") is None:
        raise AssertionError(f"The turn-on trigger was not recorded: {lit}")
    client.wait_state(
        events,
        lambda state: (
            state["attributes"].get("event_type") == "turned_on"
            and state["attributes"].get("reason") == "turn_on_trigger"
        ),
        "recording a turned_on event with reason turn_on_trigger",
    )
    client.set_state(source, "off")
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        f"off by the turn-off trigger {description}",
    )
    client.wait_state(
        light,
        lambda state: (
            state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("last_off_manual") is not None
        ),
        "idle after a manual off",
    )
    client.wait_state(
        events,
        lambda state: (
            state["attributes"].get("event_type") == "turned_off"
            and state["attributes"].get("reason") == "turn_off_trigger"
        ),
        "recording a turned_off event with reason turn_off_trigger",
    )


def run_trigger_scenarios(client: HomeAssistantClient) -> None:
    """Turn-on and turn-off triggers fire, and again after an options save."""
    client.set_state(RAW_DOOR, "off")
    sensors = {
        "turn_on_triggers": state_triggers(RAW_DOOR, "on"),
        "turn_off_triggers": state_triggers(RAW_DOOR, "off"),
    }
    settings = {
        "name": "E2E Triggers",
        "lights": [RAW_TIMER_LIGHT],
        # Long, so only the turn-off trigger can turn the light off.
        "turn_off_timeout": 600,
        **EMPTY_LIGHT_SECTIONS,
        "sensors": sensors,
        "behavior": {"auto_on_brightness": 60},
    }
    entry_id = create_entry(
        client,
        "light",
        {**settings, "advanced": {"entity_id": "e2e_triggers"}},
        "Triggers light",
    )
    assert_entry_loaded(client, entry_id)
    # Lit by the turn-on trigger and turned off manually: the turn-off trigger
    # then finds the light off.
    client.set_state(RAW_DOOR, "on")
    client.call_service("light", "turn_off", {"entity_id": TRIGGER_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    off_at = client.state(TRIGGER_LIGHT)["attributes"]["last_off_manual"]
    client.set_state(RAW_DOOR, "off")
    assert_state_stays(
        client,
        TRIGGER_LIGHT,
        lambda state: state["attributes"].get("last_off_manual") == off_at,
        "as it was: a turn-off trigger does nothing to a light that is off",
    )
    expect_trigger_events(client, TRIGGER_LIGHT, RAW_DOOR, "after creation")

    result = client.start_flow(options_entry_id=entry_id)
    expect_step(result, "light")
    stored = {
        "turn_on_triggers": state_triggers(RAW_DOOR, "on", stored=True),
        "turn_off_triggers": state_triggers(RAW_DOOR, "off", stored=True),
    }
    prefilled = {
        field["name"]: (field.get("description") or {}).get("suggested_value")
        for item in result["data_schema"]
        if item.get("name") == "sensors"
        for field in item["schema"]
        if field["name"] in stored
    }
    if prefilled != stored:
        raise AssertionError(f"Options form prefilled {prefilled}, expected {stored}")
    finish_options(
        client.continue_flow(result, {**settings, "sensors": stored}, options=True),
        "Triggers light",
    )
    wait_entry_loaded(client, entry_id)
    expect_trigger_events(client, TRIGGER_LIGHT, RAW_DOOR, "after an options save")

    remove_entry_and_entity(client, entry_id, TRIGGER_LIGHT)
    print("PASS: turn-on and turn-off triggers fire, and again after an options save")


def run_door_restart_prepare() -> None:
    """Leave an on light with its Open & close door standing open across a restart.

    Its triggers attach again once Home Assistant has started.
    """
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Door Boot",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 4,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "door_sensor": RAW_DOOR,
                "door_mode": "open_close",
                "turn_on_triggers": state_triggers(RAW_REMOVAL_MOTION, "on"),
                "turn_off_triggers": state_triggers(RAW_REMOVAL_MOTION, "off"),
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_door_boot"},
        },
        "Door-boot light",
    )
    wait_entry_loaded(client, entry_id)
    client.set_state(RAW_DOOR, "on")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", DOOR_BOOT_LIGHT)
    DOOR_RESTART_SNAPSHOT.write_text(json.dumps({"entry_id": entry_id}))
    print("PASS: door-held light prepared for a container restart")


def run_door_restart_verify() -> None:
    """An on light whose Open & close door is open at startup is adopted as occupied."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(DOOR_RESTART_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["entry_id"])
    client.wait_state(
        DOOR_BOOT_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
        ),
        "restored occupied by the standing-open door",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on past the timeout while the door stays open",
        duration=5,
    )
    client.set_state(RAW_DOOR, "off")
    wait_machine_state(client, "countdown", DOOR_BOOT_LIGHT)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=10
    )
    expect_trigger_events(
        client, DOOR_BOOT_LIGHT, RAW_REMOVAL_MOTION, "after a restart"
    )
    client.remove_entry(snapshot["entry_id"])
    wait_entity_absent(client, DOOR_BOOT_LIGHT)
    wait_entry_removed(client, snapshot["entry_id"], "Temporary door-boot light")
    print(
        "PASS: a door-held light restored occupied and released on close, and "
        "its triggers fired after the restart"
    )


def run_reference_cleanup_scenarios(client: HomeAssistantClient) -> None:
    """Deleting a referenced schedule or illuminance sensor removes its references."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E Ref Schedule", "e2e_ref_schedule", source=RAW_REMOVAL_MOTION
    )
    scheduled_entry_id = create_two_settings_set_light(
        client,
        "E2E Ref Scheduled",
        "e2e_ref_scheduled",
        RAW_TIMER_LIGHT,
        REF_SCHEDULE,
        "keep",
        {"turn_off_timeout": 30, "behavior": {"auto_on_brightness": 50}},
        {
            "turn_off_timeout": 30,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60},
        },
    )
    assert_entry_loaded(client, schedule_entry_id)
    assert_entry_loaded(client, scheduled_entry_id)
    client.set_state(RAW_REMOVAL_MOTION, "on")
    client.wait_state(REF_SCHEDULE, lambda state: state["state"] == "on", "on")
    wait_end_light(client, REF_SCHEDULED_LIGHT, ACTIVE_SETTINGS_INSIDE)

    # Deleting the schedule: the light falls back to its outside settings, drops
    # the stored reference, and stays manually usable.
    client.remove_entry(schedule_entry_id)
    wait_entity_absent(client, REF_SCHEDULE)
    wait_entry_loaded(client, scheduled_entry_id)
    wait_end_light(client, REF_SCHEDULED_LIGHT, ACTIVE_SETTINGS_OUTSIDE)
    wait_stored_entry(
        scheduled_entry_id,
        lambda cfg: not cfg.get("schedule_sensor"),
        "stored without the deleted schedule",
    )
    client.call_service("light", "turn_on", {"entity_id": REF_SCHEDULED_LIGHT})
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on after a virtual turn-on",
    )
    client.call_service("light", "turn_off", {"entity_id": REF_SCHEDULED_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    client.set_state(RAW_REMOVAL_MOTION, "off")
    remove_entry_and_entity(client, scheduled_entry_id, REF_SCHEDULED_LIGHT)

    # A regular Virtual Light referencing an illuminance sensor and a schedule.
    schedule_entry_id = create_virtual_schedule(
        client, "E2E Ref Schedule", "e2e_ref_schedule", source=RAW_REMOVAL_MOTION
    )
    illuminance_entry_id = create_entry(
        client,
        "illuminance",
        {
            "name": "E2E Ref Illuminance",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 0,
            "advanced": {"entity_id": "e2e_ref_illuminance"},
        },
        "Ref illuminance",
    )
    light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Ref Light",
            "lights": [RAW_MULTI_DIMMER],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "illuminance_sensor": REF_ILLUMINANCE,
                "illuminance_mode": "control",
                "schedule_sensor": REF_SCHEDULE,
                "schedule_mode": "gate_turn_off",
            },
            "advanced": {"entity_id": "e2e_ref_light"},
        },
        "Ref light",
    )
    for entry_id in (schedule_entry_id, illuminance_entry_id, light_entry_id):
        assert_entry_loaded(client, entry_id)
    # Virtual turn-ons are never gated, so show the sensor's effect with the
    # dark -> bright edge, which forces an on light off in control mode.
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(REF_ILLUMINANCE, lambda state: state["state"] == "off", "dark")
    client.call_service("light", "turn_on", {"entity_id": REF_LIGHT})
    client.wait_state(RAW_MULTI_DIMMER, lambda state: state["state"] == "on", "on")
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(REF_ILLUMINANCE, lambda state: state["state"] == "on", "bright")
    client.wait_state(
        RAW_MULTI_DIMMER,
        lambda state: state["state"] == "off",
        "forced off by going bright",
    )

    client.remove_entry(illuminance_entry_id)
    wait_entity_absent(client, REF_ILLUMINANCE)
    wait_entry_loaded(client, light_entry_id)
    wait_stored_entry(
        light_entry_id,
        lambda cfg: not cfg.get("illuminance_sensor"),
        "stored without the deleted illuminance sensor",
    )
    client.set_state(RAW_ILLUMINANCE, 5)
    client.call_service("light", "turn_on", {"entity_id": REF_LIGHT})
    client.wait_state(RAW_MULTI_DIMMER, lambda state: state["state"] == "on", "on")
    client.set_state(RAW_ILLUMINANCE, 50)
    assert_state_stays(
        client,
        RAW_MULTI_DIMMER,
        lambda state: state["state"] == "on",
        "on through going bright: the deleted illuminance sensor no longer forces off",
        duration=2,
    )
    client.set_state(RAW_ILLUMINANCE, 5)
    client.remove_entry(schedule_entry_id)
    wait_entity_absent(client, REF_SCHEDULE)
    wait_entry_loaded(client, light_entry_id)
    wait_stored_entry(
        light_entry_id,
        lambda cfg: not cfg.get("schedule_sensor"),
        "stored without the deleted schedule",
    )
    client.call_service("light", "turn_off", {"entity_id": REF_LIGHT})
    client.wait_state(RAW_MULTI_DIMMER, lambda state: state["state"] == "off", "off")
    remove_entry_and_entity(client, light_entry_id, REF_LIGHT)
    print(
        "PASS: deleting a referenced schedule or illuminance sensor removed its "
        "references"
    )


def run_manual_control_scenarios(client: HomeAssistantClient) -> None:
    """Manual control is never gated; adoption of occupancy follows the gates."""
    schedule_entry_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    illuminance_entry_id = create_entry(
        client,
        "illuminance",
        {
            "name": "E2E Manual Illuminance",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 10,
            "illuminance_hysteresis": 0,
            "advanced": {"entity_id": "e2e_manual_illuminance"},
        },
        "Manual illuminance",
    )
    light_entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Manual",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "illuminance_sensor": MANUAL_ILLUMINANCE,
                "illuminance_mode": "gate_only",
                "schedule_sensor": END_SCHEDULE,
                "schedule_mode": "gate_turn_off",
            },
            "behavior": {"auto_on_brightness": 60},
            "advanced": {"entity_id": "e2e_manual"},
        },
        "Manual light",
    )
    for entry_id in (schedule_entry_id, illuminance_entry_id, light_entry_id):
        assert_entry_loaded(client, entry_id)

    # Outside the window and bright: occupancy is gated, a virtual turn-on is not,
    # and the gated occupancy is not adopted either (active, not occupied).
    set_end_schedule(client, False)
    client.set_state(RAW_ILLUMINANCE, 50)
    client.wait_state(
        MANUAL_ILLUMINANCE, lambda state: state["state"] == "on", "bright"
    )
    set_timer_motion(client, True)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: occupancy is gated outside the window and while bright",
    )
    client.call_service("light", "turn_on", {"entity_id": MANUAL_LIGHT})
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on after a virtual turn-on",
    )
    assert_state_stays(
        client,
        MANUAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
        ),
        "active: a virtual turn-on is never gated, and gated occupancy is not adopted",
    )
    client.call_service("light", "turn_off", {"entity_id": MANUAL_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    set_timer_motion(client, False)

    # Inside the window and dark: a manual off wins over occupancy, and a virtual
    # turn-on while still occupied goes straight to occupied.
    set_end_schedule(client, True)
    client.set_state(RAW_ILLUMINANCE, 5)
    client.wait_state(MANUAL_ILLUMINANCE, lambda state: state["state"] == "off", "dark")
    set_timer_motion(client, True)
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    wait_machine_state(client, "occupied", MANUAL_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": MANUAL_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", MANUAL_LIGHT)
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: a manual off wins over an occupied sensor",
    )
    client.call_service("light", "turn_on", {"entity_id": MANUAL_LIGHT})
    client.wait_state(
        MANUAL_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "occupied"
        ),
        "occupied: a virtual turn-on while occupied is adopted",
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "countdown", MANUAL_LIGHT)
    client.call_service("light", "turn_off", {"entity_id": MANUAL_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    set_end_schedule(client, False)
    remove_entry_and_entity(client, light_entry_id, MANUAL_LIGHT)
    remove_entry_and_entity(client, illuminance_entry_id, MANUAL_ILLUMINANCE)
    remove_entry_and_entity(client, schedule_entry_id, END_SCHEDULE)
    print(
        "PASS: manual control is never gated; adoption of occupancy follows the gates"
    )


def finish_options(result: dict[str, Any], description: str) -> None:
    """Assert an options flow saved."""
    if result.get("type") != "create_entry":
        raise AssertionError(f"{description} options did not save: {result}")


def wait_renamed(
    client: HomeAssistantClient, entity_id: str, name: str
) -> dict[str, Any]:
    """Wait for an entity to carry its edited name under its original entity ID."""
    return client.wait_state(
        entity_id,
        lambda state: state["attributes"].get("friendly_name") == name,
        f"renamed to {name!r} without changing its entity ID",
    )


def run_sensor_options_scenarios(client: HomeAssistantClient) -> None:
    """Configure flows rename and edit every sensor type in place."""
    occupancy_id = create_virtual_occupancy(
        client, "E2E Opt Occupancy", RAW_REMOVAL_MOTION, "e2e_opt_occupancy"
    )
    combined_id = create_entry(
        client,
        "combined_occupancy",
        {
            "name": "E2E Opt Combined",
            "trigger_sensors": [OPT_OCCUPANCY],
            "advanced": {"entity_id": "e2e_opt_combined"},
        },
        "Opt combined occupancy",
    )
    illuminance_id = create_virtual_illuminance(
        client, "E2E Opt Illuminance", "e2e_opt_illuminance"
    )
    schedule_id = create_virtual_schedule(
        client, "E2E Opt Schedule", "e2e_opt_schedule", source=RAW_REMOVAL_MOTION
    )
    for entry_id in (occupancy_id, combined_id, illuminance_id, schedule_id):
        assert_entry_loaded(client, entry_id)

    result = client.start_flow(options_entry_id=occupancy_id)
    expect_step(result, "occupancy")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Opt Occupancy Edited",
            "occupancy_source": RAW_REMOVAL_MOTION,
            "occupancy_timeout": 3,
            "advanced": {
                "false_detection_grace": 0,
                "clear_after_unavailable_timeout": 1,
            },
        },
        options=True,
    )
    finish_options(result, "Occupancy")
    renamed = wait_renamed(client, OPT_OCCUPANCY, "E2E Opt Occupancy Edited")
    if renamed["attributes"].get("occupancy_timeout") != 3:
        raise AssertionError(f"Edited occupancy timeout not applied: {renamed}")

    result = client.start_flow(options_entry_id=combined_id)
    expect_step(result, "combined_occupancy")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Opt Combined Edited",
            "trigger_sensors": [OPT_OCCUPANCY],
            "maintain_sensors": [VIRTUAL_TIMER_OCCUPANCY],
        },
        options=True,
    )
    finish_options(result, "Combined occupancy")
    wait_renamed(client, OPT_COMBINED, "E2E Opt Combined Edited")
    wait_stored_entry(
        combined_id,
        lambda cfg: cfg.get("maintain_sensors") == [VIRTUAL_TIMER_OCCUPANCY],
        "storing the added maintain sensor",
    )

    result = client.start_flow(options_entry_id=illuminance_id)
    expect_step(result, "illuminance")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Opt Illuminance Edited",
            "illuminance_source": RAW_ILLUMINANCE,
            "illuminance_threshold": 20,
            "illuminance_hysteresis": 1,
        },
        options=True,
    )
    finish_options(result, "Illuminance")
    wait_renamed(client, OPT_ILLUMINANCE, "E2E Opt Illuminance Edited")
    wait_stored_entry(
        illuminance_id,
        lambda cfg: cfg.get("illuminance_threshold") == 20,
        "storing the edited threshold",
    )

    # Switch the schedule from mirroring a sensor to a fixed time window.
    result = client.start_flow(options_entry_id=schedule_id)
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"}, options=True)
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Opt Schedule Edited",
            "start": {"time": "00:00:00"},
            "end": {"time": "23:59:59"},
        },
        options=True,
    )
    finish_options(result, "Schedule")
    wait_renamed(client, OPT_SCHEDULE, "E2E Opt Schedule Edited")
    client.wait_state(
        OPT_SCHEDULE,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("next_change") is not None
            and not state["attributes"].get("source_entity")
        ),
        "on inside its new all-day window with no source entity",
    )
    for entry_id, entity_id in (
        (combined_id, OPT_COMBINED),
        (occupancy_id, OPT_OCCUPANCY),
        (illuminance_id, OPT_ILLUMINANCE),
        (schedule_id, OPT_SCHEDULE),
    ):
        remove_entry_and_entity(client, entry_id, entity_id)
    print("PASS: sensor options flows rename in place and edit their settings")


def run_faulty_member_scenarios(client: HomeAssistantClient) -> None:
    """Members that reject, never report, or reply late must not derail the light."""
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Faulty",
            "lights": [RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB],
            "turn_off_timeout": 8,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_faulty"},
        },
        "Faulty-member light",
    )
    assert_entry_loaded(client, entry_id)
    for raw in (RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB):
        client.wait_state(raw, lambda state: state["state"] == "off", "off")

    # One member rejects every command, one applies them silently. The light
    # stays on for the member that lit (a plain turn-on would leave the real light
    # at its stored brightness 0, which counts as off).
    client.set_behavior(RAW_MULTI_ON_OFF, reject=True)
    client.set_behavior(RAW_MULTI_DIMMER, silent=True)
    client.call_service(
        "light", "turn_on", {"entity_id": FAULTY_LIGHT, "brightness": 150}
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == 150
        ),
        "on at 150",
    )
    wait_machine_state(client, "active", FAULTY_LIGHT)
    assert_state_stays(
        client,
        RAW_MULTI_ON_OFF,
        lambda state: state["state"] == "off",
        "off: the rejecting member never turned on",
        duration=2,
    )
    client.wait_state(RAW_MULTI_DIMMER, lambda state: state["state"] == "off", "off")
    checkpoint(
        "a rejecting and a silent member left the other member and the light working"
    )
    # The timer still finishes and turns the working member off.
    client.wait_state(
        FAULTY_LIGHT,
        lambda state: state["state"] == "off",
        "off after its timeout despite the faulty members",
        timeout=20,
    )
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", FAULTY_LIGHT)

    # The silent member finally reports on, contradicting the off it was
    # last sent, which reads as a physical turn-on and is adopted.
    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 180})
    client.wait_state(
        FAULTY_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("last_on_physical") is not None
        ),
        "on and active: the late contradicting report was adopted as physical",
    )
    client.set_behavior(RAW_MULTI_ON_OFF, reject=False)
    client.set_behavior(RAW_MULTI_DIMMER, silent=False)
    client.call_service("light", "turn_off", {"entity_id": FAULTY_LIGHT})
    client.wait_state(RAW_MULTI_DIMMER, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", FAULTY_LIGHT)
    checkpoint("a silent member's late contradicting report was adopted")

    # A lit member that rejects the turn-off is still lit: the light reports
    # on again, not off over a lit room.
    client.call_service(
        "light", "turn_on", {"entity_id": FAULTY_LIGHT, "brightness": 150}
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == 150
        ),
        "on at 150",
    )
    wait_machine_state(client, "active", FAULTY_LIGHT)
    off_before = client.state(FAULTY_LIGHT)["attributes"].get("last_off_manual")
    client.set_behavior(RAW_MULTI_RGB, reject=True)
    client.call_service("light", "turn_off", {"entity_id": FAULTY_LIGHT})
    client.wait_state(RAW_MULTI_ON_OFF, lambda state: state["state"] == "off", "off")
    client.wait_state(
        FAULTY_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("last_off_manual") != off_before
        ),
        "on and active again: the rejecting member is still lit",
    )
    client.set_behavior(RAW_MULTI_RGB, reject=False)
    client.call_service("light", "turn_off", {"entity_id": FAULTY_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", FAULTY_LIGHT)
    checkpoint("a member rejecting the turn-off kept the light reporting on")

    # Every member rejects the turn-on: nothing is lit, so the light does not
    # stay on over a dark room.
    on_before = client.state(FAULTY_LIGHT)["attributes"].get("last_on_virtual")
    for raw in (RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB):
        client.set_behavior(raw, reject=True)
    client.call_service(
        "light", "turn_on", {"entity_id": FAULTY_LIGHT, "brightness": 150}
    )
    client.wait_state(
        FAULTY_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
            and state["attributes"].get("last_on_virtual") != on_before
        ),
        "off and idle after the turn-on: no member took it",
    )
    assert_state_stays(
        client,
        FAULTY_LIGHT,
        lambda state: state["state"] == "off",
        "off: nothing turns on a light that no member lit",
        duration=2,
    )
    for raw in (RAW_MULTI_ON_OFF, RAW_MULTI_DIMMER, RAW_MULTI_RGB):
        client.set_behavior(raw, reject=False)
    checkpoint("a turn-on that every member rejected left the light off")

    # A slow bulb whose full reply arrives after HA stops reusing our context
    # is still an echo: the timer is not restarted by it.
    client.set_behavior(RAW_MULTI_RGB, latency=5)
    physical_before = client.state(FAULTY_LIGHT)["attributes"].get("last_on_physical")
    started = time.monotonic()
    client.call_service(
        "light", "turn_on", {"entity_id": FAULTY_LIGHT, "brightness": 200}
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == 200
        ),
        "on at 200 (late)",
        timeout=10,
    )
    client.wait_state(
        FAULTY_LIGHT,
        lambda state: state["state"] == "off",
        "off on the original timeout",
        timeout=20,
    )
    elapsed = time.monotonic() - started
    checkpoint(f"the light went off {elapsed:.1f}s after the turn-on (timeout 8s)")
    if elapsed > 11:
        raise AssertionError(
            f"The late reply restarted the timer: off after {elapsed:.1f}s, not ~8s"
        )
    physical_after = client.state(FAULTY_LIGHT)["attributes"].get("last_on_physical")
    if physical_after != physical_before:
        raise AssertionError("A slow bulb's matching reply was read as a physical on")
    client.set_behavior(RAW_MULTI_RGB, latency=0)
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    remove_entry_and_entity(client, entry_id, FAULTY_LIGHT)
    print("PASS: rejecting, silent, and slow members handled; a late reply is an echo")


def run_combined_extras_scenarios(client: HomeAssistantClient) -> None:
    """Nested combined sensors, their form rejections, and a false-detection visit."""
    trigger_id = create_grace_occupancy(
        client, "E2E Grace Trigger", RAW_MOTION, "e2e_grace_trigger"
    )
    inner_id = create_entry(
        client,
        "combined_occupancy",
        {
            "name": "E2E Nest Inner",
            "trigger_sensors": [GRACE_TRIGGER],
            "advanced": {"entity_id": "e2e_nest_inner"},
        },
        "Nest inner",
    )
    outer_id = create_entry(
        client,
        "combined_occupancy",
        {
            "name": "E2E Nest Outer",
            "trigger_sensors": [NEST_INNER],
            "maintain_sensors": [VIRTUAL_TIMER_OCCUPANCY],
            "advanced": {"entity_id": "e2e_nest_outer"},
        },
        "Nest outer",
    )
    for entry_id in (trigger_id, inner_id, outer_id):
        assert_entry_loaded(client, entry_id)

    # Form rejections: no trigger, both roles, and a cycle through the nesting.
    for payload, code in (
        ({"trigger_sensors": []}, "trigger_sensors_required"),
        (
            {"trigger_sensors": [GRACE_TRIGGER], "maintain_sensors": [GRACE_TRIGGER]},
            "occupancy_sensor_role_overlap",
        ),
    ):
        result = submit_create(
            client,
            "combined_occupancy",
            {"name": "E2E Rejected Combined", **payload, "advanced": {}},
        )
        expect_rejection(client, result, code)
    # The cycle is rejected at the selector: the form's schema excludes the
    # sensor itself and its descendants, so HA rejects the value outright
    # (a flow-level combined_occupancy_cycle error is the other valid outcome).
    result = client.start_flow(options_entry_id=inner_id)
    expect_step(result, "combined_occupancy")
    try:
        result = client.continue_flow(
            result,
            {"name": "E2E Nest Inner", "trigger_sensors": [NEST_OUTER]},
            options=True,
        )
    except ApiError as err:
        if err.status != 400 or "trigger_sensors" not in str(err):
            raise
        client.abort_flow(result, options=True)
    else:
        expect_rejection(client, result, "combined_occupancy_cycle", options=True)

    # A genuine visit propagates through both levels; a false-detection visit is
    # flagged on the combined sensors just like on the Virtual Occupancy Sensor.
    set_source(client, RAW_MOTION, GRACE_TRIGGER, True)
    client.wait_state(NEST_INNER, lambda state: state["state"] == "on", "on")
    client.wait_state(NEST_OUTER, lambda state: state["state"] == "on", "on")
    assert_state_stays(
        client, NEST_OUTER, lambda state: state["state"] == "on", "on", duration=3.5
    )
    set_source(client, RAW_MOTION, GRACE_TRIGGER, False)
    client.wait_state(
        NEST_OUTER,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("last_clear_false_detection") is False
            and state["attributes"].get("latest_occupied_time") is not None
        ),
        "off after a genuine visit through the nesting",
    )
    set_source(client, RAW_MOTION, GRACE_TRIGGER, True)
    client.wait_state(NEST_OUTER, lambda state: state["state"] == "on", "on")
    set_source(client, RAW_MOTION, GRACE_TRIGGER, False)
    for entity_id in (NEST_INNER, NEST_OUTER):
        client.wait_state(
            entity_id,
            lambda state: (
                state["state"] == "off"
                and state["attributes"].get("last_clear_false_detection") is True
                and state["attributes"].get("false_detection_count") == 1
            ),
            "flagging the false-detection visit",
        )
    for entry_id, entity_id in (
        (outer_id, NEST_OUTER),
        (inner_id, NEST_INNER),
        (trigger_id, GRACE_TRIGGER),
    ):
        remove_entry_and_entity(client, entry_id, entity_id)
    print(
        "PASS: nested combined sensors, their rejections, and false-detection flagging"
    )


def run_combined_restart_prepare() -> None:
    """Leave a combined sensor on, held only by its maintain sensor, for a restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    trigger_id = create_virtual_occupancy(
        client,
        "E2E Combined Boot Trigger",
        RAW_REMOVAL_MOTION,
        "e2e_combined_boot_trigger",
    )
    combined_id = create_entry(
        client,
        "combined_occupancy",
        {
            "name": "E2E Combined Boot",
            "trigger_sensors": [COMBINED_BOOT_TRIGGER],
            "maintain_sensors": [VIRTUAL_TIMER_OCCUPANCY],
            "advanced": {"entity_id": "e2e_combined_boot"},
        },
        "Combined boot",
    )
    wait_entry_loaded(client, trigger_id)
    wait_entry_loaded(client, combined_id)
    set_source(client, RAW_REMOVAL_MOTION, COMBINED_BOOT_TRIGGER, True)
    client.wait_state(COMBINED_BOOT, lambda state: state["state"] == "on", "on")
    set_timer_motion(client, True)
    set_source(client, RAW_REMOVAL_MOTION, COMBINED_BOOT_TRIGGER, False)
    assert_state_stays(
        client, COMBINED_BOOT, lambda state: state["state"] == "on", "held by maintain"
    )
    # Force the load-order race every run: the maintain sensor's own source
    # arrives only after startup, so the maintain sensor seeds off while the
    # combined sensor restores, and its later "on" must carry the visit.
    client.set_startup_delay(RAW_TIMER_MOTION, 6)
    COMBINED_RESTART_SNAPSHOT.write_text(
        json.dumps({"trigger_id": trigger_id, "combined_id": combined_id})
    )
    print(
        "PASS: maintain-held combined sensor prepared; its maintain source loads late"
    )


def run_combined_restart_verify() -> None:
    """Restored on with a maintain sensor still reading occupied, the combined sensor
    seeds on."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(COMBINED_RESTART_SNAPSHOT.read_text())
    wait_entry_loaded(client, snapshot["trigger_id"])
    wait_entry_loaded(client, snapshot["combined_id"])
    client.wait_state(
        VIRTUAL_TIMER_OCCUPANCY,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("last_on_time") is None
        ),
        "on with an unwitnessed start: the maintain source arrived after startup",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        COMBINED_BOOT,
        lambda state: state["state"] == "on",
        "on after startup: restored on and the late maintain sensor reads occupied",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client, COMBINED_BOOT, lambda state: state["state"] == "on", "on", duration=2
    )
    set_timer_motion(client, False)
    client.wait_state(COMBINED_BOOT, lambda state: state["state"] == "off", "off")
    for entry_id, entity_id in (
        (snapshot["combined_id"], COMBINED_BOOT),
        (snapshot["trigger_id"], COMBINED_BOOT_TRIGGER),
    ):
        client.remove_entry(entry_id)
        wait_entity_absent(client, entity_id)
        wait_entry_removed(client, entry_id, f"Temporary {entity_id}")
    print("PASS: a maintain-held combined sensor carried its visit across the restart")


def create_time_schedule(
    client: HomeAssistantClient,
    name: str,
    entity_id: str,
    start: datetime,
    end: datetime,
) -> str:
    """Create a fixed time-window schedule through its API flow."""
    result = start_create(client, "schedule")
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"})
    expect_step(result, "schedule_time")
    result = client.continue_flow(
        result,
        {
            "name": name,
            "start": {"time": start.strftime("%H:%M:%S")},
            "end": {"time": end.strftime("%H:%M:%S")},
            "advanced": {"entity_id": entity_id},
        },
    )
    return finish_creation(result, name)


def create_combined_schedule(
    client: HomeAssistantClient,
    name: str,
    entity_id: str,
    inputs: list[str],
    *,
    operator: str = "any",
    invert: bool = False,
) -> str:
    """Create a Virtual Combined Schedule Sensor through its API flow."""
    return create_entry(
        client,
        "combined_schedule",
        {
            "name": name,
            "schedule_inputs": inputs,
            "schedule_operator": operator,
            "schedule_invert": invert,
            "advanced": {"entity_id": entity_id},
        },
        name,
    )


def wait_on_off(
    client: HomeAssistantClient, expected: dict[str, str], why: str
) -> None:
    """Wait for several entities to reach their expected states."""
    for entity_id, state in expected.items():
        client.wait_state(
            entity_id, lambda current, s=state: current["state"] == s, f"{state}: {why}"
        )


def run_combined_schedule_scenarios(client: HomeAssistantClient) -> None:
    """Combined schedules read any/all of their inputs, nest, and track edits."""
    client.set_state(RAW_SCHEDULE, "off")
    client.set_state(RAW_REMOVAL_MOTION, "off")
    # An earlier scenario may leave this real light on; the gate light below
    # would adopt it at creation instead of waiting for its window.
    client.set_state(RAW_MULTI_RGB, "off")
    a_id = create_virtual_schedule(
        client, "E2E Combo A", "e2e_combo_a", source=RAW_SCHEDULE
    )
    b_id = create_virtual_schedule(
        client, "E2E Combo B", "e2e_combo_b", source=RAW_REMOVAL_MOTION
    )
    expect_rejection(
        client,
        submit_create(
            client,
            "combined_schedule",
            {
                "name": "E2E Combo Empty",
                "schedule_inputs": [],
                "schedule_operator": "any",
                "schedule_invert": False,
                "advanced": {},
            },
        ),
        "schedule_inputs_required",
    )
    any_id = create_combined_schedule(
        client, "E2E Combo Any", "e2e_combo_any", [COMBO_A, COMBO_B]
    )
    all_id = create_combined_schedule(
        client, "E2E Combo All", "e2e_combo_all", [COMBO_A, COMBO_B], operator="all"
    )
    not_id = create_combined_schedule(
        client, "E2E Combo Not", "e2e_combo_not", [COMBO_ANY], invert=True
    )
    # (A any B) all B: on exactly when B is, through the nested Any.
    nested_id = create_combined_schedule(
        client,
        "E2E Combo Nested",
        "e2e_combo_nested",
        [COMBO_ANY, COMBO_B],
        operator="all",
    )
    gate_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Combo Gate",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "schedule_sensor": COMBO_ANY,
                "schedule_mode": "gate_turn_off",
            },
            "advanced": {"entity_id": "e2e_combo_gate"},
        },
        "Combo gate light",
    )
    for entry_id in (a_id, b_id, any_id, all_id, not_id, nested_id, gate_id):
        assert_entry_loaded(client, entry_id)
    wait_on_off(
        client,
        {COMBO_ANY: "off", COMBO_ALL: "off", COMBO_NOT: "on", COMBO_NESTED: "off"},
        "both off",
    )
    set_timer_motion(client, True)
    assert_state_stays(
        client,
        RAW_MULTI_RGB,
        lambda state: state["state"] == "off",
        "off: a combined schedule gates occupancy outside its window",
    )
    client.wait_state(
        COMBO_NOT,
        lambda state: (
            state["attributes"].get("resolved_schedules") == [COMBO_A, COMBO_B]
        ),
        "expanded through the nested Any to its two binary sensor schedules",
    )

    client.set_state(RAW_SCHEDULE, "on")
    wait_on_off(
        client,
        {COMBO_ANY: "on", COMBO_ALL: "off", COMBO_NOT: "off", COMBO_NESTED: "off"},
        "only A on",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: state["state"] == "on",
        "on: standing presence is adopted when the combined window starts",
    )
    wait_machine_state(client, "occupied", COMBO_GATE_LIGHT)
    set_timer_motion(client, False)
    client.call_service("light", "turn_off", {"entity_id": COMBO_GATE_LIGHT})
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", COMBO_GATE_LIGHT)
    remove_entry_and_entity(client, gate_id, COMBO_GATE_LIGHT)
    client.set_state(RAW_REMOVAL_MOTION, "on")
    wait_on_off(client, {COMBO_ALL: "on", COMBO_NESTED: "on"}, "both on")
    any_marker = client.state(COMBO_ANY)["attributes"]["current_window_start"]
    checkpoint("any/all/inverted/nested read their inputs and gate a light")

    # An unavailable input only matters when it could change the result, and
    # an outage is not a new window.
    client.set_available(RAW_SCHEDULE, False)
    wait_on_off(
        client,
        {
            COMBO_A: "unavailable",
            COMBO_ANY: "on",
            COMBO_ALL: "unavailable",
            COMBO_NESTED: "on",
        },
        "A unavailable while B is on",
    )
    client.set_state(RAW_REMOVAL_MOTION, "off")
    wait_on_off(
        client,
        {
            COMBO_ANY: "unavailable",
            COMBO_ALL: "off",
            COMBO_NOT: "unavailable",
            COMBO_NESTED: "off",
        },
        "A unavailable while B is off",
    )
    client.set_available(RAW_SCHEDULE, True)
    client.wait_state(
        COMBO_ANY,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("current_window_start") == any_marker
        ),
        "on again with its window marker unchanged by the outage",
    )
    checkpoint("unavailable inputs only decide the result when they could")

    # Time-window inputs are read from entry settings, so editing one rebuilds
    # the entries that reference it.
    now = datetime.now(UTC).replace(microsecond=0)
    window_id = create_time_schedule(
        client,
        "E2E Combo Window",
        "e2e_combo_window",
        now + timedelta(hours=2),
        now + timedelta(hours=3),
    )
    window_any_id = create_combined_schedule(
        client, "E2E Combo Window Any", "e2e_combo_window_any", [COMBO_WINDOW]
    )
    client.wait_state(
        COMBO_WINDOW_ANY,
        lambda state: (
            state["state"] == "off"
            and near(state["attributes"].get("next_change"), now + timedelta(hours=2))
        ),
        "off, pointing at its input's window start",
    )
    result = client.start_flow(options_entry_id=window_id)
    expect_step(result, "schedule")
    result = client.continue_flow(result, {"schedule_definition": "time"}, options=True)
    expect_step(result, "schedule_time")
    start_at = now - timedelta(minutes=1)
    result = client.continue_flow(
        result,
        {
            "name": "E2E Combo Window",
            "start": {"time": start_at.strftime("%H:%M:%S")},
            "end": {"time": (now + timedelta(minutes=10)).strftime("%H:%M:%S")},
        },
        options=True,
    )
    finish_options(result, "Combo window")
    client.wait_state(
        COMBO_WINDOW_ANY,
        lambda state: (
            state["state"] == "on"
            and near(state["attributes"].get("current_window_start"), start_at)
        ),
        "on in the edited window: the input edit rebuilt it",
    )
    checkpoint("editing a time-window input rebuilds the combination")

    # Deleting an input removes it from the combinations that referenced it.
    client.set_state(RAW_REMOVAL_MOTION, "on")
    remove_entry_and_entity(client, b_id, COMBO_B)
    wait_stored_entry(
        all_id,
        lambda cfg: cfg.get("schedule_inputs") == [COMBO_A],
        "stored without the deleted input",
    )
    client.wait_state(
        COMBO_ALL,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("resolved_schedules") == [COMBO_A]
        ),
        "rebuilt on A alone",
    )
    for entry_id, entity_id in (
        (nested_id, COMBO_NESTED),
        (not_id, COMBO_NOT),
        (any_id, COMBO_ANY),
        (all_id, COMBO_ALL),
        (window_any_id, COMBO_WINDOW_ANY),
        (window_id, COMBO_WINDOW),
        (a_id, COMBO_A),
    ):
        remove_entry_and_entity(client, entry_id, entity_id)
    client.set_state(RAW_SCHEDULE, "off")
    client.set_state(RAW_REMOVAL_MOTION, "off")
    print(
        "PASS: combined schedules read any/all/inverted/nested inputs, gated "
        "a light, and tracked outages, an input edit, and an input deletion"
    )


def run_combined_schedule_restart_prepare() -> None:
    """Leave a follow light manually off inside a combined window for a restart."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    expect_fixtures_loaded(client)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    now = datetime.now(UTC).replace(microsecond=0)
    source_id = create_virtual_schedule(
        client,
        "E2E Combo Boot Source",
        "e2e_combo_boot_source",
        source=RAW_REMOVAL_MOTION,
    )
    window_id = create_time_schedule(
        client,
        "E2E Combo Boot Window",
        "e2e_combo_boot_window",
        now - timedelta(minutes=1),
        now + timedelta(minutes=15),
    )
    combined_id = create_combined_schedule(
        client,
        "E2E Combo Boot",
        "e2e_combo_boot",
        [COMBO_BOOT_WINDOW, COMBO_BOOT_SOURCE],
        operator="all",
    )
    light_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Combo Boot Light",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"schedule_sensor": COMBO_BOOT, "schedule_mode": "follow"},
            "advanced": {"entity_id": "e2e_combo_boot_light"},
        },
        "Combo boot light",
    )
    for entry_id in (source_id, window_id, combined_id, light_id):
        wait_entry_loaded(client, entry_id)
    client.wait_state(COMBO_BOOT, lambda state: state["state"] == "off", "off")

    client.set_state(RAW_REMOVAL_MOTION, "on")
    combined = client.wait_state(
        COMBO_BOOT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("current_window_start") is not None
        ),
        "on once both inputs are on",
    )
    marker = combined["attributes"]["current_window_start"]
    client.wait_state(
        COMBO_BOOT_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "scheduled"
            and state["attributes"].get("schedule_window_start") == marker
        ),
        "scheduled in the combined window",
    )
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    client.call_service("light", "turn_off", {"entity_id": COMBO_BOOT_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    wait_machine_state(client, "idle", COMBO_BOOT_LIGHT)
    # The mirrored source arrives only after startup, so the combination depends
    # on an input that hasn't reported while it restores. The member light
    # arrives later still, once the window is back on: its first state must
    # read as startup adoption, not as a member back from unavailable to match.
    client.set_startup_delay(RAW_REMOVAL_MOTION, 6)
    client.set_startup_delay(RAW_TIMER_LIGHT, 8)
    COMBINED_SCHEDULE_RESTART_SNAPSHOT.write_text(
        json.dumps(
            {
                "source_id": source_id,
                "window_id": window_id,
                "combined_id": combined_id,
                "light_id": light_id,
                "marker": marker,
            }
        )
    )
    print("PASS: combined-schedule follow light prepared, manually off mid-window")


def run_combined_schedule_restart_verify() -> None:
    """The window marker survives a restart with a late input; a new window lights."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    snapshot: dict[str, str] = json.loads(
        COMBINED_SCHEDULE_RESTART_SNAPSHOT.read_text()
    )
    for key in ("source_id", "window_id", "combined_id", "light_id"):
        wait_entry_loaded(client, snapshot[key])
    client.wait_state(
        COMBO_BOOT_SOURCE,
        lambda state: state["state"] == "on",
        "on once its late source reports",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        COMBO_BOOT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("current_window_start") == snapshot["marker"]
        ),
        "on with the same window marker as before the restart",
        timeout=WAIT_TIMEOUT,
    )
    client.wait_state(
        COMBO_BOOT_LIGHT, lambda _state: True, "present", timeout=WAIT_TIMEOUT
    )
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off once the late member reports",
        timeout=WAIT_TIMEOUT,
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: the manual off mid-window is respected across the restart",
        duration=4,
    )
    wait_machine_state(client, "idle", COMBO_BOOT_LIGHT)

    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.wait_state(COMBO_BOOT, lambda state: state["state"] == "off", "off")
    client.set_state(RAW_REMOVAL_MOTION, "on")
    combined = client.wait_state(
        COMBO_BOOT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("current_window_start")
            not in (None, snapshot["marker"])
        ),
        "on in a new window",
    )
    client.wait_state(
        COMBO_BOOT_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "scheduled"
            and state["attributes"].get("schedule_window_start")
            == combined["attributes"]["current_window_start"]
        ),
        "scheduled in the new window",
    )
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    client.call_service("light", "turn_off", {"entity_id": COMBO_BOOT_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    for key, entity_id in (
        ("light_id", COMBO_BOOT_LIGHT),
        ("combined_id", COMBO_BOOT),
        ("window_id", COMBO_BOOT_WINDOW),
        ("source_id", COMBO_BOOT_SOURCE),
    ):
        remove_entry_and_entity(client, snapshot[key], entity_id)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    print(
        "PASS: a combined schedule kept its window across a restart with a late "
        "input and an unreadable member, and a new window lit its follow light"
    )


def run_color_temp_scenarios(client: HomeAssistantClient) -> None:
    """Color temperature: auto-on, mirrored physical changes, presets, mixed routing."""
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Color Temperature Virtual",
            "lights": [RAW_COLOR_TEMP],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {"auto_on_brightness": 60, "auto_on_color_temp": 3000},
            "advanced": {"entity_id": "e2e_color_temp_virtual"},
        },
        "Color temperature light",
    )
    assert_entry_loaded(client, entry_id)
    set_timer_motion(client, True)
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(60)
            and state["attributes"].get("color_temp_kelvin") == 3000
            and command_data(state).get("color_temp_kelvin") == 3000
        ),
        "on at the auto-on brightness and color temperature",
    )
    client.wait_state(
        COLOR_TEMP_LIGHT,
        lambda state: (
            state["attributes"].get("color_mode") == "color_temp"
            and state["attributes"].get("color_temp_kelvin") == 3000
        ),
        "reporting the commanded color temperature",
    )
    set_timer_motion(client, False)
    client.call_service("light", "turn_off", {"entity_id": COLOR_TEMP_LIGHT})
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off")
    # A physical turn-on at another color temperature is mirrored; a virtual turn-on
    # applies no auto-on color temperature.
    client.set_state(
        RAW_COLOR_TEMP, "on", {"brightness": 100, "color_temp_kelvin": 5000}
    )
    client.wait_state(
        COLOR_TEMP_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("color_temp_kelvin") == 5000
            and state["attributes"].get("brightness") == 100
        ),
        "mirroring the physically set color temperature and brightness",
    )
    client.call_service("light", "turn_off", {"entity_id": COLOR_TEMP_LIGHT})
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off")
    client.call_service("light", "turn_on", {"entity_id": COLOR_TEMP_LIGHT})
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            state["state"] == "on"
            and "color_temp_kelvin" not in command_data(state)
            and state["attributes"].get("color_temp_kelvin") == 5000
        ),
        "on after a virtual turn-on with no auto-on color temperature applied",
    )
    client.call_service("light", "turn_off", {"entity_id": COLOR_TEMP_LIGHT})
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off")

    # A remote preset delivers its color temperature natively.
    remote_id = create_entry(
        client,
        "remote",
        {
            "name": "E2E Color Temperature Remote",
            "target_lights": [COLOR_TEMP_LIGHT],
            "brightness_step": 20,
            **EMPTY_REMOTE_SECTIONS,
            "preset_1": {
                "preset_1_buttons_single": [EVENT_BUTTON],
                "preset_1_brightness": 50,
                "preset_1_color_temp": 4000,
            },
        },
        "Color temperature remote",
    )
    assert_entry_loaded(client, remote_id)
    client.fire_event(EVENT_BUTTON, "short_release")
    wait_remote_action(
        client, "preset_1", "single", "short_release", COLOR_TEMP_REMOTE_LAST_ACTION
    )
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == pct(50)
            and command_data(state).get("color_temp_kelvin") == 4000
        ),
        "on at the preset brightness with the preset color temperature",
    )
    client.call_service("light", "turn_off", {"entity_id": COLOR_TEMP_LIGHT})
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off")
    client.remove_entry(remote_id)
    wait_entity_absent(client, COLOR_TEMP_REMOTE_LAST_ACTION)
    wait_entry_removed(client, remote_id, "Temporary color temperature remote")
    remove_entry_and_entity(client, entry_id, COLOR_TEMP_LIGHT)

    # Mixed members: kelvin goes natively to the color temperature member and
    # converted to the RGB one; a color goes natively to the RGB member and converted
    # to the color temperature one.
    mix_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Color Temperature Mix",
            "lights": [RAW_COLOR_TEMP, RAW_MULTI_RGB],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_color_temp_mix"},
        },
        "Color temperature mix light",
    )
    assert_entry_loaded(client, mix_id)
    client.wait_state(
        COLOR_TEMP_MIX_LIGHT,
        lambda state: (
            {"color_temp", "hs"}
            <= set(state["attributes"].get("supported_color_modes", []))
        ),
        "offering both color temperature and color",
    )
    client.call_service(
        "light",
        "turn_on",
        {
            "entity_id": COLOR_TEMP_MIX_LIGHT,
            "brightness": 128,
            "color_temp_kelvin": 3500,
        },
    )
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: command_data(state).get("color_temp_kelvin") == 3500,
        "receiving the color temperature natively",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            state["state"] == "on"
            and has_color_command(command_data(state))
            and "color_temp_kelvin" not in command_data(state)
        ),
        "receiving the color temperature converted to a color",
    )
    client.call_service(
        "light", "turn_on", {"entity_id": COLOR_TEMP_MIX_LIGHT, "hs_color": [120, 50]}
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: (
            list(command_data(state).get("rgb_color") or []) == [128, 255, 128]
        ),
        "receiving the color natively",
    )
    client.wait_state(
        RAW_COLOR_TEMP,
        lambda state: (
            "color_temp_kelvin" in command_data(state)
            and not has_color_command(
                {
                    k: v
                    for k, v in command_data(state).items()
                    if k != "color_temp_kelvin"
                }
            )
        ),
        "receiving the color converted to a color temperature",
    )
    client.call_service("light", "turn_off", {"entity_id": COLOR_TEMP_MIX_LIGHT})
    client.wait_state(RAW_COLOR_TEMP, lambda state: state["state"] == "off", "off")
    client.wait_state(RAW_MULTI_RGB, lambda state: state["state"] == "off", "off")
    remove_entry_and_entity(client, mix_id, COLOR_TEMP_MIX_LIGHT)
    print("PASS: color temperature auto-on, mirror, preset, and mixed routing")


def wait_event_types_action(
    client: HomeAssistantClient, action: str, click: str, button: str, event_type: str
) -> None:
    client.wait_state(
        EVENT_TYPES_REMOTE_LAST_ACTION,
        lambda state: (
            state["state"] == action
            and state["attributes"].get("button") == button
            and state["attributes"].get("click") == click
            and state["attributes"].get("event_type") == event_type
        ),
        f"recording {action} from a {click} click of {button} ({event_type})",
    )


def run_remote_event_types_scenarios(client: HomeAssistantClient) -> None:
    """Click resolution per integration, multi-button bindings, no replay on
    recovery."""
    light_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Event Types",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "advanced": {"entity_id": "e2e_event_types"},
        },
        "Event types light",
    )
    assert_entry_loaded(client, light_id)
    # A button that has no double click cannot be bound to one.
    result = submit_create(
        client,
        "remote",
        {
            "name": "E2E Rejected Remote",
            "target_lights": [EVENT_TYPES_LIGHT],
            "brightness_step": 20,
            **EMPTY_REMOTE_SECTIONS,
            "turn_off": {"off_buttons_double": [EVENT_HUE]},
        },
    )
    expect_rejection(client, result, "double_click_unsupported")

    remote_id = create_entry(
        client,
        "remote",
        {
            "name": "E2E Event Types Remote",
            "target_lights": [EVENT_TYPES_LIGHT],
            "brightness_step": 20,
            **EMPTY_REMOTE_SECTIONS,
            "turn_on": {
                "on_buttons_single": [
                    EVENT_MATTER,
                    EVENT_Z2M,
                    EVENT_CASETA,
                    EVENT_HUE,
                    EVENT_STANDARD,
                ]
            },
            "turn_off": {
                "off_buttons_double": [
                    EVENT_MATTER,
                    EVENT_Z2M,
                    EVENT_CASETA,
                    EVENT_STANDARD,
                ]
            },
        },
        "Event types remote",
    )
    assert_entry_loaded(client, remote_id)

    # Matter: the parts of a click never fire a binding; only the
    # multi-press verdict does.
    client.fire_event(EVENT_MATTER, "initial_press")
    client.fire_event(EVENT_MATTER, "short_release")
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "off",
        "off: Matter initial_press/short_release are not clicks on a multi-press key",
    )
    for button, single, double in (
        (EVENT_MATTER, "multi_press_1", "multi_press_2"),
        (EVENT_Z2M, "single", "double"),
        (EVENT_CASETA, "press", "multi_tap"),
    ):
        client.fire_event(button, single)
        wait_event_types_action(client, "turn_on", "single", button, single)
        client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
        client.fire_event(button, double)
        wait_event_types_action(client, "turn_off", "double", button, double)
        client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    # Standard button events: multi_press is a double click only at a count of 2.
    client.fire_event(EVENT_STANDARD, "single_press")
    wait_event_types_action(client, "turn_on", "single", EVENT_STANDARD, "single_press")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")
    client.fire_event(EVENT_STANDARD, "multi_press", {"press_count": 3})
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: a triple press is not a double click",
    )
    client.fire_event(EVENT_STANDARD, "multi_press", {"press_count": 2})
    wait_event_types_action(client, "turn_off", "double", EVENT_STANDARD, "multi_press")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    # Hue-style: initial_press is the single-click fallback.
    client.fire_event(EVENT_HUE, "initial_press")
    wait_event_types_action(client, "turn_on", "single", EVENT_HUE, "initial_press")
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "on", "on")

    # A button back from unavailable carries its last event, which must
    # not replay: the Caseta button last fired turn_off, the light stays on.
    client.set_available(EVENT_CASETA, False)
    client.wait_state(
        EVENT_CASETA, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.set_available(EVENT_CASETA, True)
    client.wait_state(
        EVENT_CASETA, lambda state: state["state"] != "unavailable", "back"
    )
    assert_state_stays(
        client,
        RAW_TIMER_LIGHT,
        lambda state: state["state"] == "on",
        "on: a stale event is not replayed when its button recovers",
    )
    client.call_service("light", "turn_off", {"entity_id": EVENT_TYPES_LIGHT})
    client.wait_state(RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off")
    client.remove_entry(remote_id)
    wait_entity_absent(client, EVENT_TYPES_REMOTE_LAST_ACTION)
    wait_entry_removed(client, remote_id, "Temporary event types remote")
    remove_entry_and_entity(client, light_id, EVENT_TYPES_LIGHT)
    print(
        "PASS: event types resolved per button; no parts of a click or replayed clicks"
    )


def run_timer_scenarios(client: HomeAssistantClient) -> None:
    """The timer and off warning sequence on an instant and a slow power-first bulb."""
    timer_entry_id = create_timeout_light(client)
    assert_entry_loaded(client, timer_entry_id)
    run_timeout_warning_scenario(client, timer_entry_id)
    client.set_behavior(RAW_TIMER_LIGHT, latency=0.8, report_steps=True)
    # Stages must outlast the bulb's 1.1 s reporting delay to be observable.
    timer_entry_id = create_timeout_light(client, turn_off_timeout=10, stage=3)
    assert_entry_loaded(client, timer_entry_id)
    run_timeout_warning_scenario(
        client, timer_entry_id, "slow power-first bulb", turn_off_timeout=10
    )
    client.set_behavior(RAW_TIMER_LIGHT, latency=0, report_steps=False)


def create_own_system_light(client: HomeAssistantClient) -> str:
    """Create a light that its own system turns on for occupancy, then MoLight."""
    return create_entry(
        client,
        "light",
        {
            "name": "E2E Own System",
            "lights": [RAW_TIMER_LIGHT],
            "turn_off_timeout": 4,
            "sensors": {
                "occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY,
                "occupancy_turn_on": "own_system_then_molight",
            },
            "behavior": {"auto_on_brightness": 60},
            "warning": {"effect_duration": 0, "warn_duration": 0},
            "advanced": {"entity_id": "e2e_own_system"},
        },
        "Own-system light",
    )


def run_own_system_turn_on_scenarios(client: HomeAssistantClient) -> None:
    """A light that turns itself on from its sensor, and one that does not."""
    entry_id = create_own_system_light(client)
    assert_entry_loaded(client, entry_id)
    client.wait_state(OWN_SYSTEM_LIGHT, lambda state: state["state"] == "off", "off")

    client.set_behavior(RAW_TIMER_LIGHT, turns_on_from=RAW_TIMER_MOTION)
    commands = client.state(RAW_TIMER_LIGHT)["attributes"]["testbed_commands"]
    set_timer_motion(client, True)
    lit = wait_machine_state(client, "occupied", OWN_SYSTEM_LIGHT)
    if (
        lit["attributes"].get("last_on_occupancy") is None
        or lit["attributes"].get("last_on_physical") is not None
    ):
        raise AssertionError(f"Its own system's turn-on was not occupancy: {lit}")
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["attributes"].get("brightness") == pct(60)
            and state["attributes"]["testbed_commands"] == commands + 1
        ),
        "on: raised to the auto-on brightness by one MoLight command",
    )
    assert_state_stays(
        client,
        OWN_SYSTEM_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "occupied"
            and state["attributes"].get("last_brightness_change_physical") is None
        ),
        "occupied: the raise read as MoLight's own echo",
        duration=2,
    )
    set_timer_motion(client, False)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=15
    )
    wait_machine_state(client, "idle", OWN_SYSTEM_LIGHT)

    # Its own system leaves the light off: MoLight turns it on after the wait.
    client.set_behavior(RAW_TIMER_LIGHT, turns_on_from="")
    before = client.state(OWN_SYSTEM_LIGHT)["attributes"]["last_on_occupancy"]
    set_timer_motion(client, True)
    client.wait_state(
        RAW_TIMER_LIGHT,
        lambda state: (
            state["state"] == "on" and command_data(state).get("brightness") == pct(60)
        ),
        "on: turned on by MoLight at the end of the wait",
    )
    client.wait_state(
        OWN_SYSTEM_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "occupied"
            and state["attributes"].get("last_on_occupancy") not in (None, before)
        ),
        "occupied: MoLight's own turn-on",
    )
    set_timer_motion(client, False)
    client.wait_state(
        RAW_TIMER_LIGHT, lambda state: state["state"] == "off", "off", timeout=15
    )
    client.remove_entry(entry_id)
    wait_entry_removed(client, entry_id, "Temporary own-system light")
    print("PASS: a light's own occupancy turn-on, and MoLight's when it has none")


# Longer than the 5 s that Home Assistant keeps a command's context on a light.
LONG_FADE = 7
# What a physical change leaves on a virtual light.
PHYSICAL_TIMESTAMPS = (
    "last_on_physical",
    "last_brightness_change_physical",
    "last_color_change_physical",
    "last_off_manual",
)


def physical_timestamps(state: dict[str, Any]) -> dict[str, Any]:
    """Return a virtual light's records of physical changes."""
    return {name: state["attributes"].get(name) for name in PHYSICAL_TIMESTAMPS}


def watch_long_fade(
    client: HomeAssistantClient,
    light: str,
    timestamps: dict[str, Any],
    machine_state: str,
    brightness: int | None,
    rgb: list[int] | None = None,
) -> dict[str, Any]:
    """Watch a long fade to its end on the RGB member, reported in steps.

    The virtual light keeps its state and records no physical change, and
    the member ends at the brightness and color asked for, or off for None.
    Returns the virtual light's records for the next fade.
    """
    seen = set()
    deadline = time.monotonic() + LONG_FADE + 0.6
    while time.monotonic() < deadline:
        state = client.state(light)
        if (
            state["attributes"].get("molight_state") != machine_state
            or physical_timestamps(state) != timestamps
        ):
            raise AssertionError(
                f"Expected {light} to stay {machine_state} with {timestamps} "
                f"through its own fade; observed {state}"
            )
        member = client.state(RAW_MULTI_RGB)
        seen.add((member["state"], member["attributes"].get("brightness")))
        time.sleep(0.2)
    if len(seen) < 4:
        raise AssertionError(f"The fade was not reported in steps: {sorted(seen)}")
    member = wait_member(client, RAW_MULTI_RGB, brightness)
    if rgb is not None and list(member["attributes"].get("rgb_color") or []) != rgb:
        raise AssertionError(f"The fade ended at another color than {rgb}: {member}")
    return physical_timestamps(wait_machine_state(client, machine_state, light))


def run_long_fade_scenarios(client: HomeAssistantClient) -> None:
    """Fades that outlast Home Assistant's command context, reported in steps."""
    blue, green, magenta = [0, 0, 255], [0, 255, 0], [255, 0, 255]
    client.set_behavior(RAW_MULTI_RGB, transition_steps=3)
    entry_id = create_entry(
        client,
        "light",
        {
            "name": "E2E Fade",
            "lights": [RAW_MULTI_RGB],
            "turn_off_timeout": 10,
            **EMPTY_LIGHT_SECTIONS,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {
                "auto_on_brightness": 80,
                "auto_on_rgb_color": blue,
                "auto_on_transition": LONG_FADE,
                "auto_off_transition": LONG_FADE,
            },
            "warning": {
                "effect_duration": 9,
                "effect_brightness": 40,
                "effect_rgb_color": green,
                "effect_transition": LONG_FADE,
                "warn_duration": 11,
                "warn_brightness": 20,
                "warn_rgb_color": magenta,
                "warn_transition": LONG_FADE,
            },
            "advanced": {"entity_id": "e2e_fade"},
        },
        "Fade light",
    )
    assert_entry_loaded(client, entry_id)
    timestamps = physical_timestamps(client.state(FADE_LIGHT))

    set_timer_motion(client, True)
    wait_machine_state(client, "occupied", FADE_LIGHT)
    timestamps = watch_long_fade(
        client, FADE_LIGHT, timestamps, "occupied", pct(80), blue
    )
    checkpoint("a 7 s automatic fade in, reported in steps, stayed the sensor's")

    # Complementary stage colors fade through gray; neither is a recolor.
    set_timer_motion(client, False)
    wait_machine_state(client, "effect", FADE_LIGHT)
    timestamps = watch_long_fade(
        client, FADE_LIGHT, timestamps, "effect", pct(40), green
    )
    wait_machine_state(client, "warn", FADE_LIGHT)
    timestamps = watch_long_fade(
        client, FADE_LIGHT, timestamps, "warn", pct(20), magenta
    )
    checkpoint("7 s effect and warn fades kept the warning running")

    # A turn-on restores the pre-warning look over the caller's own transition.
    client.call_service(
        "light", "turn_on", {"entity_id": FADE_LIGHT, "transition": LONG_FADE}
    )
    wait_machine_state(client, "active", FADE_LIGHT)
    timestamps = watch_long_fade(
        client, FADE_LIGHT, timestamps, "active", pct(80), blue
    )
    checkpoint("a 7 s fade back to the pre-warning look was not a physical change")

    # Late in the next stage's fade, physically brighter is still a person.
    wait_machine_state(client, "effect", FADE_LIGHT)
    time.sleep(5.6)
    shown = client.state(RAW_MULTI_RGB)["attributes"]["rgb_color"]
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": 250, "rgb_color": list(shown)})
    client.wait_state(
        FADE_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("brightness") == 250
            and state["attributes"].get("last_brightness_change_physical")
            != timestamps["last_brightness_change_physical"]
        ),
        "active at the physically set 250, the warning cancelled",
    )
    client.wait_state(
        RAW_MULTI_RGB,
        lambda state: list(state["attributes"].get("rgb_color") or []) == blue,
        "back at the pre-warning blue",
    )
    timestamps = physical_timestamps(client.state(FADE_LIGHT))
    checkpoint("physically brighter 5.6 s into a stage's fade cancelled the warning")

    # The whole sequence again, to the fade to off: dimmer steps, then off.
    wait_machine_state(client, "effect", FADE_LIGHT)
    wait_machine_state(client, "warn", FADE_LIGHT)
    client.wait_state(FADE_LIGHT, lambda state: state["state"] == "off", "off")
    watch_long_fade(client, FADE_LIGHT, timestamps, "idle", None)
    assert_state_stays(
        client,
        FADE_LIGHT,
        lambda state: (
            state["state"] == "off" and physical_timestamps(state) == timestamps
        ),
        "off, with no physical off recorded for its own fade",
        duration=1,
    )
    remove_entry_and_entity(client, entry_id, FADE_LIGHT)
    checkpoint(
        "a 7 s automatic fade to off neither turned the light on again nor was manual"
    )

    # Standby: on at it from off, raised by presence, and dropped back to it.
    schedule_entry_id = create_virtual_schedule(
        client, "E2E Fade Schedule", "e2e_fade_schedule", source=RAW_REMOVAL_MOTION
    )
    assert_entry_loaded(client, schedule_entry_id)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.wait_state(FADE_SCHEDULE, lambda state: state["state"] == "off", "off")
    scheduled_entry_id = create_two_settings_set_light(
        client,
        "E2E Fade Scheduled",
        "e2e_fade_scheduled",
        RAW_MULTI_RGB,
        FADE_SCHEDULE,
        "turn_off",
        {"turn_off_timeout": 30},
        {
            "turn_off_timeout": 4,
            "sensors": {"occupancy_sensor": VIRTUAL_TIMER_OCCUPANCY},
            "behavior": {
                "auto_on_brightness": 80,
                "auto_on_transition": LONG_FADE,
                "auto_off_transition": LONG_FADE,
            },
            "standby": {"standby_brightness": 10},
        },
    )
    assert_entry_loaded(client, scheduled_entry_id)
    timestamps = physical_timestamps(client.state(FADE_SCHEDULED_LIGHT))
    client.set_state(RAW_REMOVAL_MOTION, "on")
    wait_machine_state(client, "standby", FADE_SCHEDULED_LIGHT)
    timestamps = watch_long_fade(
        client, FADE_SCHEDULED_LIGHT, timestamps, "standby", pct(10)
    )
    set_timer_motion(client, True)
    wait_machine_state(client, "occupied", FADE_SCHEDULED_LIGHT)
    timestamps = watch_long_fade(
        client, FADE_SCHEDULED_LIGHT, timestamps, "occupied", pct(80)
    )
    set_timer_motion(client, False)
    wait_machine_state(client, "standby", FADE_SCHEDULED_LIGHT)
    watch_long_fade(client, FADE_SCHEDULED_LIGHT, timestamps, "standby", pct(10))
    client.set_state(RAW_REMOVAL_MOTION, "off")
    wait_member(client, RAW_MULTI_RGB, None)
    remove_entry_and_entity(client, scheduled_entry_id, FADE_SCHEDULED_LIGHT)
    remove_entry_and_entity(client, schedule_entry_id, FADE_SCHEDULE)
    client.set_behavior(RAW_MULTI_RGB, transition_steps=0)
    print("PASS: fades longer than Home Assistant's command context, in steps")


def wait_parked_calls(client: HomeAssistantClient, calls: int) -> None:
    """Wait until the parked select entity holds this many select calls."""
    client.wait_state(
        TURN_ON_SELECT,
        lambda state: state["attributes"].get("testbed_parked_calls") == calls,
        f"holding {calls} select call(s)",
    )


def release_select(client: HomeAssistantClient, *finish: Callable[[], None]) -> None:
    """Let the held select calls finish, and the service calls behind them."""
    client.park_select(TURN_ON_SELECT, False)
    wait_parked_calls(client, 0)
    for wait_for_answer in finish:
        wait_for_answer()


def member_commands(client: HomeAssistantClient, *members: str) -> list[int]:
    """Return how many light commands each simulated light has received."""
    return [client.state(m)["attributes"]["testbed_commands"] for m in members]


def wait_member(
    client: HomeAssistantClient, member: str, brightness: int | None
) -> dict[str, Any]:
    """Wait for a simulated light to be on at a brightness, or off for None."""
    if brightness is None:
        return client.wait_state(member, lambda state: state["state"] == "off", "off")
    return client.wait_state(
        member,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("brightness") == brightness
        ),
        f"on at brightness {brightness}",
    )


def create_park_light(client: HomeAssistantClient) -> str:
    """Create a two-member light with a turn-on selection and a warn stage."""
    result = start_create(client, "light")
    expect_step(result, "light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Park",
            "lights": [RAW_MULTI_DIMMER, RAW_MULTI_RGB],
            "turn_off_timeout": 12,
            **EMPTY_LIGHT_SECTIONS,
            "behavior": {"turn_on_selection_entities": [TURN_ON_SELECT]},
            "warning": {"warn_duration": 20, "warn_brightness": 20},
            "advanced": {"entity_id": "e2e_park"},
        },
    )
    expect_step(result, "light_selection")
    result = client.continue_flow(result, {"turn_on_selection_option": "Night"})
    return finish_creation(result, "Park light")


def create_park_scheduled_light(client: HomeAssistantClient) -> str:
    """Create a Virtual Scheduled Light that selects a preset only outside its
    schedule."""
    result = start_create(client, "scheduled_light")
    expect_step(result, "scheduled_light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Park Scheduled",
            "lights": [RAW_MULTI_DIMMER],
            "schedule_sensor": PARK_SCHEDULE,
            "schedule_end_action": "keep",
            "advanced": {"entity_id": "e2e_park_scheduled"},
        },
    )
    expect_step(result, "scheduled_light_outside")
    result = client.continue_flow(
        result,
        {
            **EMPTY_LIGHT_SECTIONS,
            "turn_off_timeout": 30,
            "behavior": {"turn_on_selection_entities": [TURN_ON_SELECT]},
        },
    )
    expect_step(result, "scheduled_light_selection")
    result = client.continue_flow(result, {"turn_on_selection_option": "Night"})
    expect_step(result, "scheduled_light_inside")
    result = client.continue_flow(
        result, {**EMPTY_INSIDE_LIGHT_SECTIONS, "turn_off_timeout": 30}
    )
    return finish_creation(result, "Park Virtual Scheduled Light")


def park_light_off(client: HomeAssistantClient, light: str, *members: str) -> None:
    """Turn a parked-select light off again between scenarios."""
    client.call_service("light", "turn_off", {"entity_id": light})
    for member in members:
        wait_member(client, member, None)
    wait_machine_state(client, "idle", light)


def run_select_in_flight_scenarios(client: HomeAssistantClient) -> None:
    """What happens around a turn-on while its select call is still running."""
    members = (RAW_MULTI_DIMMER, RAW_MULTI_RGB)
    option_before = client.state(TURN_ON_SELECT)["state"]
    entry_id = create_park_light(client)
    assert_entry_loaded(client, entry_id)
    for member in members:
        wait_member(client, member, None)

    # An off during the call: the waiting turn-on never lights the room.
    client.park_select(TURN_ON_SELECT, True)
    turn_on = client.call_service_in_background(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 100}
    )
    wait_parked_calls(client, 1)
    client.wait_state(
        PARK_LIGHT,
        lambda state: (
            state["state"] == "on" and state["attributes"].get("brightness") == 100
        ),
        "reporting on at 100 while its select call runs",
    )
    for member in members:
        wait_member(client, member, None)
    commands = [count + 1 for count in member_commands(client, *members)]
    client.call_service("light", "turn_off", {"entity_id": PARK_LIGHT})
    client.wait_state(PARK_LIGHT, lambda state: state["state"] == "off", "off")
    for member, count in zip(members, commands, strict=True):
        client.wait_state(
            member,
            lambda state, count=count: state["attributes"]["testbed_commands"] == count,
            "sent the off",
        )
    release_select(client, turn_on)
    client.wait_state(TURN_ON_SELECT, lambda state: state["state"] == "Night", "Night")
    assert_state_stays(
        client,
        PARK_LIGHT,
        lambda state: (
            state["state"] == "off"
            and state["attributes"].get("molight_state") == "idle"
        ),
        "off and idle after the select call finished",
        duration=2,
    )
    if member_commands(client, *members) != commands:
        raise AssertionError("A turn-on cancelled by an off was sent after its select")
    checkpoint("an off during the select call kept the waiting turn-on from the lights")

    # A newer virtual turn-on during the call: only that one is sent.
    client.park_select(TURN_ON_SELECT, True)
    first = client.call_service_in_background(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 100}
    )
    wait_parked_calls(client, 1)
    second = client.call_service_in_background(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 200}
    )
    wait_parked_calls(client, 2)
    commands = member_commands(client, *members)
    release_select(client, first, second)
    for member in members:
        state = wait_member(client, member, 200)
        command = state["attributes"]["testbed_last_command"]
        if command["data"].get("brightness") != 200:
            raise AssertionError(f"{member} was last sent {command}, not 200")
    wait_machine_state(client, "active", PARK_LIGHT)
    if member_commands(client, *members) != [count + 1 for count in commands]:
        raise AssertionError(
            "The overtaken turn-on was sent as well: "
            f"{commands} -> {member_commands(client, *members)}"
        )
    park_light_off(client, PARK_LIGHT, *members)
    checkpoint("a newer virtual turn-on during the select call was the only one sent")

    # The select and one real light share a device, like a WLED strip and its
    # presets. The preset that lights that light is no physical change; the
    # other real light physically turned on still is, and wins.
    client.set_device([TURN_ON_SELECT, RAW_MULTI_DIMMER], "E2E Preset Strip")
    physical_before = client.state(PARK_LIGHT)["attributes"].get("last_on_physical")
    client.park_select(TURN_ON_SELECT, True)
    turn_on = client.call_service_in_background(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 200}
    )
    wait_parked_calls(client, 1)
    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 90})
    assert_state_stays(
        client,
        PARK_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("last_on_physical") == physical_before
        ),
        "on with no physical turn-on recorded for the preset's own light",
        duration=1,
    )
    client.set_state(RAW_MULTI_RGB, "on", {"brightness": 150})
    client.wait_state(
        PARK_LIGHT,
        lambda state: (
            state["attributes"].get("last_on_physical") not in (None, physical_before)
            and state["attributes"].get("brightness") == 150
        ),
        "at the physically set 150 with the physical turn-on recorded",
    )
    commands = member_commands(client, *members)
    release_select(client, turn_on)
    assert_state_stays(
        client,
        RAW_MULTI_DIMMER,
        lambda state: state["attributes"].get("brightness") == 90,
        "at the preset's 90: the waiting turn-on was dropped",
        duration=2,
    )
    if member_commands(client, *members) != commands:
        raise AssertionError(
            "A turn-on that a physical change overtook was sent after its select"
        )
    wait_member(client, RAW_MULTI_RGB, 150)
    park_light_off(client, PARK_LIGHT, *members)
    checkpoint(
        "the preset's own light was no physical change; another device's light was, "
        "and won"
    )

    # A real light goes unavailable and comes back off shortly before the warning.
    # Its re-send waits for the select call while the warn stage begins: the
    # stage is what all real lights show afterwards, not the 200 from before.
    client.call_service(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 200}
    )
    started = time.monotonic()
    for member in members:
        wait_member(client, member, 200)
    lit = wait_machine_state(client, "active", PARK_LIGHT)["attributes"]
    time.sleep(max(0.0, started + 7 - time.monotonic()))
    client.park_select(TURN_ON_SELECT, True)
    client.set_available(RAW_MULTI_DIMMER, False)
    client.wait_state(
        RAW_MULTI_DIMMER, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.set_state(RAW_MULTI_DIMMER, "off")
    client.set_available(RAW_MULTI_DIMMER, True)
    wait_parked_calls(client, 1)
    wait_machine_state(client, "warn", PARK_LIGHT)
    wait_member(client, RAW_MULTI_RGB, pct(20))
    release_select(client)
    for member in members:
        wait_member(client, member, pct(20))
    for entity_id in (*members, PARK_LIGHT):
        assert_state_stays(
            client,
            entity_id,
            lambda state: (
                state["state"] == "on"
                and state["attributes"].get("brightness") == pct(20)
            ),
            "on at the warn brightness after the re-send's select call finished",
            duration=1,
        )
    warned = client.state(PARK_LIGHT)["attributes"]
    if (
        warned.get("molight_state") != "warn"
        or warned.get("pre_warn_brightness") != 200
        or warned.get("last_off_manual") != lit.get("last_off_manual")
    ):
        raise AssertionError(f"The re-send disturbed the warning: {warned}")
    park_light_off(client, PARK_LIGHT, *members)
    checkpoint("a warning that began during a recovery re-send stayed on the lights")

    # The strip goes unavailable and comes back off; its re-send waits for the select
    # call when a new brightness through the light replaces it. The preset then
    # sets the strip's own brightness, on top: the new brightness is sent again.
    client.call_service(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 200}
    )
    for member in members:
        wait_member(client, member, 200)
    wait_machine_state(client, "active", PARK_LIGHT)
    client.park_select(TURN_ON_SELECT, True)
    client.set_available(RAW_MULTI_DIMMER, False)
    client.wait_state(
        RAW_MULTI_DIMMER, lambda state: state["state"] == "unavailable", "unavailable"
    )
    client.set_state(RAW_MULTI_DIMMER, "off")
    client.set_available(RAW_MULTI_DIMMER, True)
    wait_parked_calls(client, 1)
    timestamps = physical_timestamps(client.state(PARK_LIGHT))
    client.call_service(
        "light", "turn_on", {"entity_id": PARK_LIGHT, "brightness": 100}
    )
    for member in members:
        wait_member(client, member, 100)
    (commands,) = member_commands(client, RAW_MULTI_DIMMER)
    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 90})
    wait_member(client, RAW_MULTI_DIMMER, 90)

    def at_the_new_brightness(state: dict[str, Any]) -> bool:
        return (
            state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("brightness") == 100
            and physical_timestamps(state) == timestamps
        )

    assert_state_stays(
        client,
        PARK_LIGHT,
        at_the_new_brightness,
        "active at 100: the preset's brightness is no physical dim",
        duration=1,
    )
    release_select(client)
    state = wait_member(client, RAW_MULTI_DIMMER, 100)
    if state["attributes"]["testbed_commands"] != commands + 1:
        raise AssertionError(f"The new brightness was not sent again once: {state}")
    assert_state_stays(
        client,
        PARK_LIGHT,
        at_the_new_brightness,
        "active at 100 after the select call finished",
        duration=1,
    )
    park_light_off(client, PARK_LIGHT, *members)
    remove_entry_and_entity(client, entry_id, PARK_LIGHT)
    checkpoint(
        "a brightness sent during a replaced re-send's select call outlasted its preset"
    )

    # A Virtual Scheduled Light switches settings while the preset of the settings it
    # left is still being applied: that select call keeps speaking for its
    # device, so the preset that lights the light is still no physical change.
    schedule_entry_id = create_virtual_schedule(
        client, "E2E Park Schedule", "e2e_park_schedule", source=RAW_REMOVAL_MOTION
    )
    assert_entry_loaded(client, schedule_entry_id)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    client.wait_state(PARK_SCHEDULE, lambda state: state["state"] == "off", "off")
    scheduled_entry_id = create_park_scheduled_light(client)
    assert_entry_loaded(client, scheduled_entry_id)
    wait_end_light(client, PARK_SCHEDULED_LIGHT, ACTIVE_SETTINGS_OUTSIDE)
    client.park_select(TURN_ON_SELECT, True)
    turn_on = client.call_service_in_background(
        "light", "turn_on", {"entity_id": PARK_SCHEDULED_LIGHT, "brightness": 200}
    )
    wait_parked_calls(client, 1)
    client.set_state(RAW_REMOVAL_MOTION, "on")
    wait_end_light(client, PARK_SCHEDULED_LIGHT, ACTIVE_SETTINGS_INSIDE)
    client.set_state(RAW_MULTI_DIMMER, "on", {"brightness": 100})
    wait_member(client, RAW_MULTI_DIMMER, 100)
    assert_state_stays(
        client,
        PARK_SCHEDULED_LIGHT,
        lambda state: (
            state["state"] == "on"
            and state["attributes"].get("last_on_physical") is None
        ),
        "on with no physical turn-on recorded after the settings switch",
        duration=1,
    )
    release_select(client, turn_on)
    state = wait_member(client, RAW_MULTI_DIMMER, 200)
    if state["attributes"]["testbed_last_command"]["data"].get("brightness") != 200:
        raise AssertionError(f"The waiting turn-on was not sent: {state}")
    client.wait_state(
        PARK_SCHEDULED_LIGHT,
        lambda state: (
            state["attributes"].get("molight_state") == "active"
            and state["attributes"].get("brightness") == 200
            and state["attributes"].get("last_on_physical") is None
            and state["attributes"].get("active_settings") == ACTIVE_SETTINGS_INSIDE
        ),
        "active at 200 under the inside settings, lit by the person's turn-on",
    )
    park_light_off(client, PARK_SCHEDULED_LIGHT, RAW_MULTI_DIMMER)
    client.set_state(RAW_REMOVAL_MOTION, "off")
    remove_entry_and_entity(client, scheduled_entry_id, PARK_SCHEDULED_LIGHT)
    remove_entry_and_entity(client, schedule_entry_id, PARK_SCHEDULE)
    client.set_device([TURN_ON_SELECT, RAW_MULTI_DIMMER], None)
    client.call_service(
        "select",
        "select_option",
        {"entity_id": TURN_ON_SELECT, "option": option_before},
    )
    print(
        "PASS: offs, newer turn-ons, physical changes, a warning, a new brightness and "
        "a settings switch during a select call"
    )


def run_listed_selects_scenario(client: HomeAssistantClient) -> None:
    """A light listing two select entities sends the option to the one offering it."""
    option_before = client.state(TURN_ON_SELECT)["state"]
    result = start_create(client, "light")
    expect_step(result, "light")
    result = client.continue_flow(
        result,
        {
            "name": "E2E Listed",
            "lights": [RAW_MULTI_DIMMER],
            "turn_off_timeout": 30,
            **EMPTY_LIGHT_SECTIONS,
            "behavior": {
                "turn_on_selection_entities": [TURN_ON_SELECT, PLAYLIST_SELECT]
            },
            "advanced": {"entity_id": "e2e_listed"},
        },
    )
    expect_step(result, "light_selection")
    # Offered by the second listed entity only.
    result = client.continue_flow(result, {"turn_on_selection_option": "Party"})
    entry_id = finish_creation(result, "Listed-selects light")
    assert_entry_loaded(client, entry_id)
    wait_member(client, RAW_MULTI_DIMMER, None)

    client.call_service(
        "light", "turn_on", {"entity_id": LISTED_LIGHT, "brightness": 100}
    )
    wait_member(client, RAW_MULTI_DIMMER, 100)
    client.wait_state(PLAYLIST_SELECT, lambda state: state["state"] == "Party", "Party")
    client.wait_state(
        LISTED_LIGHT,
        lambda state: (
            state["attributes"].get("last_turn_on_selection_option") == "Party"
        ),
        "reporting the 'Party' selection",
    )
    if client.state(TURN_ON_SELECT)["state"] != option_before:
        raise AssertionError("The first listed select entity got an option it lacks")

    park_light_off(client, LISTED_LIGHT, RAW_MULTI_DIMMER)
    remove_entry_and_entity(client, entry_id, LISTED_LIGHT)
    client.call_service(
        "select", "select_option", {"entity_id": PLAYLIST_SELECT, "option": "Sunrise"}
    )
    print("PASS: an option goes to the listed select entity that offers it")


def create_light_preset(
    client: HomeAssistantClient, name: str, settings: dict[str, Any]
) -> str:
    """Create a Virtual Light Preset that holds a regular Virtual Light's settings."""
    result = start_create(client, "light_preset")
    expect_step(result, "light_preset")
    result = client.continue_flow(result, {"preset_type": "light"})
    # Only asked when there is a light to start from.
    if result.get("step_id") == "preset_start":
        result = client.continue_flow(result, {})
    expect_step(result, "preset_light")
    result = client.continue_flow(
        result, {"name": name, **EMPTY_LIGHT_SECTIONS, **settings}
    )
    return finish_creation(result, f"Virtual Light Preset {name}")


def pick_settings(client: HomeAssistantClient, option: str) -> None:
    """Pick an option of the light's Settings Preset select entity."""
    client.call_service(
        "select",
        "select_option",
        {"entity_id": SETTINGS_PRESET_SELECT, "option": option},
    )


def expect_preset_light(
    client: HomeAssistantClient,
    option: str,
    stage: str,
    timeout: int | None,
    **attributes: Any,
) -> None:
    """Wait for the light to be on with this option picked and this timer, or none."""

    def matches(state: dict[str, Any]) -> bool:
        shown = state["attributes"]
        finishes_at = parse_ts(shown.get("finishes_at"))
        if timeout is None or finishes_at is None:
            timer = timeout is None and finishes_at is None
        else:
            # Far less than the timeouts of the settings differ by.
            left = (finishes_at - datetime.now(UTC)).total_seconds()
            timer = timeout - 30 < left <= timeout + 1
        return (
            state["state"] == "on"
            and shown.get("molight_state") == stage
            and timer
            and all(shown.get(key) == value for key, value in attributes.items())
        )

    client.wait_state(
        PRESET_LIGHT, matches, f"{stage} with a timer of {timeout} s and {attributes}"
    )
    client.wait_state(RAW_MULTI_DIMMER, lambda state: state["state"] == "on", "on")
    client.wait_state(
        SETTINGS_PRESET_SELECT, lambda state: state["state"] == option, option
    )


def run_settings_preset_scenarios(client: HomeAssistantClient) -> None:
    """A light switches to a settings preset and back, with the forms as made."""
    schedule_id = create_virtual_schedule(
        client, "E2E End Schedule", "e2e_end_schedule", source=RAW_REMOVAL_MOTION
    )
    set_end_schedule(client, False)
    settings: dict[str, Any] = {
        "name": "E2E Preset User",
        "lights": [RAW_MULTI_DIMMER],
        "turn_off_timeout": 60,
        **EMPTY_LIGHT_SECTIONS,
    }
    light_id = create_entry(
        client,
        "light",
        {**settings, "advanced": {"entity_id": "e2e_preset_user"}},
        "Light that uses presets",
    )
    timer_id = create_light_preset(client, "E2E Long Timer", {"turn_off_timeout": 600})
    follow_id = create_light_preset(
        client,
        "E2E Decorative",
        {
            "turn_off_timeout": 300,
            "sensors": {"schedule_sensor": END_SCHEDULE, "schedule_mode": "follow"},
        },
    )
    for entry_id in (schedule_id, light_id, timer_id, follow_id):
        assert_entry_loaded(client, entry_id)
    # A light that offers no preset has no picker.
    wait_entity_absent(client, SETTINGS_PRESET_SELECT)

    result = client.start_flow(options_entry_id=light_id)
    expect_step(result, "light")
    result = client.continue_flow(
        result, {**settings, "settings_presets": [timer_id, follow_id]}, options=True
    )
    finish_options(result, "Offering presets")
    client.wait_state(
        SETTINGS_PRESET_SELECT,
        lambda state: (
            state["state"] == "own_settings"
            and state["attributes"].get("options")
            == ["own_settings", "E2E Long Timer", "E2E Decorative"]
        ),
        "offering both presets, on the light's own settings",
    )
    light_device, picker_device = client.device_ids(
        PRESET_LIGHT, SETTINGS_PRESET_SELECT
    )
    if light_device is None or picker_device != light_device:
        raise AssertionError("The picker is not on its light's device")
    checkpoint("offering presets gives the light a picker on its device")

    client.call_service("light", "turn_on", {"entity_id": PRESET_LIGHT})
    expect_preset_light(client, "own_settings", "active", 60)
    pick_settings(client, "E2E Long Timer")
    expect_preset_light(client, "E2E Long Timer", "active", 600)
    pick_settings(client, "own_settings")
    expect_preset_light(client, "own_settings", "active", 60)
    checkpoint("a light that is on gets the timer of the settings it switches to")

    park_light_off(client, PRESET_LIGHT, RAW_MULTI_DIMMER)
    set_end_schedule(client, True)
    # Its own settings have no schedule, so only the switch can turn it on.
    assert_state_stays(
        client, RAW_MULTI_DIMMER, lambda state: state["state"] == "off", "off"
    )
    pick_settings(client, "E2E Decorative")
    expect_preset_light(
        client,
        "E2E Decorative",
        "scheduled",
        None,
        turned_on_by="schedule_start",
        schedule_state="on",
    )
    pick_settings(client, "own_settings")
    expect_preset_light(client, "own_settings", "active", 60, schedule_state=None)
    park_light_off(client, PRESET_LIGHT, RAW_MULTI_DIMMER)
    checkpoint("a switch to a Follow schedule whose window is open turns it on")

    # The picker answers once the light has reloaded, so the next action finds
    # it on its new settings; a light that loads at once would hide a missing wait.
    client.slow_virtual_lights(3)
    try:
        pick_settings(client, "E2E Long Timer")
        client.call_service("light", "turn_on", {"entity_id": PRESET_LIGHT})
        expect_preset_light(
            client, "E2E Long Timer", "active", 600, turned_on_by="virtual"
        )
    finally:
        client.slow_virtual_lights(0)
    checkpoint("a turn-on right after a switch finds the light on the preset")

    park_light_off(client, PRESET_LIGHT, RAW_MULTI_DIMMER)
    set_end_schedule(client, False)
    remove_entry_and_entity(client, light_id, PRESET_LIGHT)
    wait_entity_absent(client, SETTINGS_PRESET_SELECT)
    for entry_id in (timer_id, follow_id):
        client.remove_entry(entry_id)
        wait_entry_removed(client, entry_id, "Temporary preset")
    remove_entry_and_entity(client, schedule_id, END_SCHEDULE)
    print(
        "PASS: a light switched to settings presets and back, and a turn-on right "
        "after a switch used the preset"
    )


# Self-contained behavior scenarios, grouped into shards of similar duration
# that each run on their own fresh Home Assistant.
SCENARIO_SHARDS: dict[str, list[Callable[[HomeAssistantClient], None]]] = {
    "a": [
        run_cold_illuminance_scenario,
        run_timer_scenarios,
        run_long_fade_scenarios,
        run_physical_change_scenarios,
        run_fast_physical_scenarios,
        run_effect_color_scenarios,
        run_auto_on_color_scenario,
        run_physical_brightness_scenarios,
        run_reference_cleanup_scenarios,
        run_manual_control_scenarios,
        run_color_temp_scenarios,
        run_own_system_turn_on_scenarios,
    ],
    "b": [
        run_faulty_member_scenarios,
        run_schedule_end_action_scenarios,
        run_schedule_mode_scenarios,
        run_combined_and_maintain_scenarios,
        run_keep_on_entity_scenarios,
        run_maintain_scenarios,
        run_combined_extras_scenarios,
        run_combined_schedule_scenarios,
        run_select_in_flight_scenarios,
        run_listed_selects_scenario,
        run_settings_preset_scenarios,
    ],
    "c": [
        # First, while nothing else wraps the lux sensor.
        run_illuminance_discovery_scenario,
        run_entity_id_taken_scenario,
        run_entity_id_change_scenarios,
        run_illuminance_source_scenario,
        run_dark_arrival_scenarios,
        run_scheduled_light_depth_scenarios,
        run_time_window_scenario,
        run_sun_window_scenario,
        run_hold_release_scenarios,
        run_door_gate_scenarios,
        run_trigger_scenarios,
        run_sensor_options_scenarios,
        run_remote_event_types_scenarios,
    ],
}


def run_scenarios(shard: str) -> None:
    """Run one shard of behavior scenarios on a fresh Home Assistant."""
    client = HomeAssistantClient()
    client.wait_ready()
    client.authenticate()
    client.wait_state(RAW_LIGHT, lambda state: state["state"] == "off", "available")
    timer_occupancy_id = create_virtual_occupancy(
        client, "E2E Timer Occupancy", RAW_TIMER_MOTION, "e2e_timer_occupancy"
    )
    assert_entry_loaded(client, timer_occupancy_id)
    for scenario in SCENARIO_SHARDS[shard]:
        scenario(client)
    print(f"PASS: behavior scenario shard {shard} completed on a fresh Home Assistant")


# The lane scripts save the container's output here before the logs phase. It
# keeps every start's output, while home-assistant.log rolls at each start and
# keeps one.
CONTAINER_LOG = Path("/ha-config/e2e-container.log")
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# Logged by every start, so it counts the starts the check covered.
START_LINE = "We found a custom integration molight which"
# Some releases (2026.1) log it twice within milliseconds; a restart takes seconds.
START_LINE_REPEAT = timedelta(seconds=1)


def log_starts(content: str) -> int:
    """Count the starts whose records the parser could read."""
    starts = 0
    last: datetime | None = None
    for level, first, _ in log_records(content):
        if level != "WARNING" or START_LINE not in first:
            continue
        at = datetime.fromisoformat(LOG_RECORD.match(first)["at"])
        if last is None or at - last > START_LINE_REPEAT:
            starts += 1
        last = at
    return starts


def check_logs(expected_starts: int) -> None:
    """Fail for MoLight errors, warnings, or tracebacks from any HA start."""
    if not CONTAINER_LOG.exists():
        raise AssertionError(f"{CONTAINER_LOG} is missing; the lane script saves it")
    content = ANSI_ESCAPE.sub("", CONTAINER_LOG.read_text(errors="replace"))
    bad_lines = log_failures(content)
    if bad_lines:
        raise AssertionError(
            "Unexpected MoLight log failures:\n" + "\n".join(bad_lines)
        )
    # A log the parser cannot read finds no failures, so it must not pass.
    starts = log_starts(content)
    if starts != expected_starts:
        raise AssertionError(
            f"Parsed {starts} Home Assistant start(s) in the logs, expected "
            f"{expected_starts}; check the log format and the lane's restarts"
        )
    print(f"PASS: no MoLight errors or warnings in the logs of {starts} start(s)")


def main() -> None:
    """Dispatch the phase selected by the host orchestrator."""
    commands = {
        "primary": run_primary,
        "bootstrap": run_bootstrap,
        "browser-prepare": run_browser_prepare,
        **{
            f"scenarios-{shard}": partial(run_scenarios, shard)
            for shard in SCENARIO_SHARDS
        },
        "false-detection-prepare": run_false_detection_prepare,
        "false-detection-verify": run_false_detection_verify,
        "late-source-prepare": run_late_source_prepare,
        "late-source-verify": run_late_source_verify,
        "downtime": run_downtime,
        "follow-restart-prepare": run_follow_restart_prepare,
        "follow-restart-verify": run_follow_restart_verify,
        "follow-restart-verify-off": run_follow_restart_verify_off,
        "end-restart-prepare": run_end_restart_prepare,
        "end-restart-verify": run_end_restart_verify,
        "restart-effect-prepare": run_restart_effect_prepare,
        "restart-effect-verify": run_restart_effect_verify,
        "hold-restart-prepare": run_hold_restart_prepare,
        "hold-restart-verify": run_hold_restart_verify,
        "maintain-restart-prepare": run_maintain_restart_prepare,
        "maintain-restart-verify": run_maintain_restart_verify,
        "door-restart-prepare": run_door_restart_prepare,
        "door-restart-verify": run_door_restart_verify,
        "combined-restart-prepare": run_combined_restart_prepare,
        "combined-restart-verify": run_combined_restart_verify,
        "combined-schedule-restart-prepare": run_combined_schedule_restart_prepare,
        "combined-schedule-restart-verify": run_combined_schedule_restart_verify,
        "restart": run_container_restart_verification,
        "unavailable-light-prepare": run_unavailable_light_prepare,
        "unavailable-light-recover": run_unavailable_light_recovery,
        "unavailable-sensors-motion-first": run_unavailable_sensors_motion_first,
        "unavailable-sensors-schedule-first": (run_unavailable_sensors_schedule_first),
        "auto-off-prepare": run_auto_off_prepare,
        "auto-off-restart": run_auto_off_restart,
        "restart-warning-prepare": run_restart_warning_prepare,
        "restart-warning-verify": run_restart_warning_verify,
    }
    names = sys.argv[1:]
    if names[:1] == ["logs"]:
        if len(names) != 2 or not names[1].isdigit():
            raise SystemExit("usage: runner.py logs <expected starts>")
        check_logs(int(names[1]))
        return
    if not names or any(name not in commands for name in names):
        choices = ", ".join(commands)
        raise SystemExit(
            f"usage: runner.py <command>... where each is one of {choices}"
        )
    for (
        name
    ) in names:  # several phases may share one container when no restart separates them
        commands[name]()


if __name__ == "__main__":
    main()
