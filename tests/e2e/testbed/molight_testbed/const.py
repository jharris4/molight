"""Constants for the MoLight end-to-end testbed."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "molight_testbed"
PLATFORMS: Final = ["binary_sensor", "event", "light", "select", "sensor"]

SERVICE_SET_STATE: Final = "set_state"
SERVICE_SET_AVAILABLE: Final = "set_available"
SERVICE_FIRE_EVENT: Final = "fire_event"
SERVICE_SET_BEHAVIOR: Final = "set_behavior"
SERVICE_SET_STARTUP_DELAY: Final = "set_startup_delay"
SERVICE_CHANGE_ENTITY_ID: Final = "change_entity_id"
SERVICE_DISABLE_ENTITY: Final = "disable_entity"
SERVICE_PARK_SELECT: Final = "park_select"
SERVICE_SET_DEVICE: Final = "set_device"
SERVICE_SLOW_VIRTUAL_LIGHTS: Final = "slow_virtual_lights"
ATTR_NEW_ENTITY_ID: Final = "new_entity_id"
ATTR_PARKED: Final = "parked"
ATTR_DEVICE: Final = "device"
ATTR_SECONDS: Final = "seconds"
ATTR_BEHAVIOR: Final = "behavior"
ATTR_AVAILABLE: Final = "available"
ATTR_EVENT_TYPE: Final = "event_type"

DATA_CONTROLLER: Final = "controller"
STORAGE_KEY: Final = f"{DOMAIN}.states"
STORAGE_VERSION: Final = 1

# How a simulated light reports back after a command; defaults are instant and
# exact, the knobs emulate slow, piecewise, stepwise, or fuzzy real bulbs.
DEFAULT_BEHAVIOR: Final = {
    "latency": 0.0,  # seconds before the first report after a command
    "report_steps": False,  # report power first, attributes 0.3 s later
    "transition_steps": 0,  # reports on the way across a fade, to off too
    "brightness_levels": 0,  # quantize reported brightness to N device levels
    "xy_color": False,  # offer and report XY instead of RGB
    "reject": False,  # raise on every command (an unreachable bulb)
    "silent": False,  # apply commands but never report them back
    "turns_on_from": "",  # a sensor whose on turns the light on by itself
}

LIGHT_MAIN: Final = "light_main"
LIGHT_TIMER: Final = "light_timer"
LIGHT_COLOR_TEMP: Final = "light_color_temp"
LIGHT_MULTI_ON_OFF: Final = "light_multi_on_off"
LIGHT_MULTI_DIMMER: Final = "light_multi_dimmer"
LIGHT_MULTI_RGB: Final = "light_multi_rgb"
MOTION: Final = "motion"
MOTION_DISABLED: Final = "motion_disabled"
MOTION_REMOVAL: Final = "motion_removal"
OCCUPANCY: Final = "occupancy"
DOOR: Final = "door"
SCHEDULE: Final = "schedule"
ILLUMINANCE: Final = "illuminance"
TURN_ON_SELECT: Final = "turn_on_select"
PLAYLIST_SELECT: Final = "playlist_select"
SOURCE_SELECT: Final = "source_select"
EVENT_BUTTON: Final = "event_button"
EVENT_MATTER: Final = "event_matter"
EVENT_Z2M: Final = "event_z2m"
EVENT_CASETA: Final = "event_caseta"
EVENT_HUE: Final = "event_hue"
EVENT_STANDARD: Final = "event_standard"

DEFAULT_STATES: Final = {
    LIGHT_MAIN: {
        "state": "off",
        "available": True,
        "attributes": {"brightness": 0, "rgb_color": [255, 255, 255]},
    },
    LIGHT_TIMER: {
        "state": "off",
        "available": True,
        "attributes": {"brightness": 0},
    },
    LIGHT_COLOR_TEMP: {
        "state": "off",
        "available": True,
        "attributes": {"brightness": 0, "color_temp_kelvin": 3000},
    },
    LIGHT_MULTI_ON_OFF: {"state": "off", "available": True, "attributes": {}},
    LIGHT_MULTI_DIMMER: {
        "state": "off",
        "available": True,
        "attributes": {"brightness": 0},
    },
    LIGHT_MULTI_RGB: {
        "state": "off",
        "available": True,
        "attributes": {"brightness": 0, "rgb_color": [255, 255, 255]},
    },
    MOTION: {"state": "off", "available": True, "attributes": {}},
    MOTION_REMOVAL: {"state": "off", "available": True, "attributes": {}},
    MOTION_DISABLED: {"state": "off", "available": True, "attributes": {}},
    OCCUPANCY: {"state": "off", "available": True, "attributes": {}},
    DOOR: {"state": "off", "available": True, "attributes": {}},
    SCHEDULE: {"state": "off", "available": True, "attributes": {}},
    ILLUMINANCE: {"state": 5.0, "available": True, "attributes": {}},
    TURN_ON_SELECT: {"state": "Cozy", "available": True, "attributes": {}},
    PLAYLIST_SELECT: {"state": "Sunrise", "available": True, "attributes": {}},
    SOURCE_SELECT: {"state": "Focus", "available": True, "attributes": {}},
    EVENT_BUTTON: {"state": None, "available": True, "attributes": {}},
    EVENT_MATTER: {"state": None, "available": True, "attributes": {}},
    EVENT_Z2M: {"state": None, "available": True, "attributes": {}},
    EVENT_CASETA: {"state": None, "available": True, "attributes": {}},
    EVENT_HUE: {"state": None, "available": True, "attributes": {}},
    EVENT_STANDARD: {"state": None, "available": True, "attributes": {}},
}
