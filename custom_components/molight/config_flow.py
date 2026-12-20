"""Config flow for MoLight."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.binary_sensor import (
    ENTITY_ID_FORMAT as BINARY_SENSOR_ENTITY_ID_FORMAT,
)
from homeassistant.components.light import (
    ENTITY_ID_FORMAT as LIGHT_ENTITY_ID_FORMAT,
)
from homeassistant.components.select import ATTR_OPTIONS
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import split_entity_id
from homeassistant.data_entry_flow import section
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, selector
from homeassistant.helpers.trigger import async_validate_trigger_config
from homeassistant.util import slugify

from . import current_references
from .binary_sensor import window_ever_opens
from .const import (
    AFFIX_TARGET_ENTITY_ID,
    AFFIX_TARGET_NAME,
    AFFIX_TARGETS,
    ASSIGN_ROLE_MAINTAIN,
    ASSIGN_ROLE_OCCUPANCY,
    ASSIGN_ROLES,
    COMBINE_EARLIEST,
    COMBINE_LATEST,
    CONF_AFFIX_PREFIX,
    CONF_AFFIX_SUFFIX,
    CONF_AFFIX_TARGET,
    CONF_ASSIGN_LIGHTS,
    CONF_ASSIGN_ROLE,
    CONF_ASSIGN_SENSOR,
    CONF_AUTO_OFF_TRANSITION,
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_AUTO_ON_COLOR_TEMP,
    CONF_AUTO_ON_RGB_COLOR,
    CONF_AUTO_ON_TRANSITION,
    CONF_BRIGHTNESS_STEP,
    CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    CONF_CONFIRM_CONVERSION,
    CONF_CONVERT_LIGHTS,
    CONF_DOOR_MODE,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_BRIGHTNESS,
    CONF_EFFECT_COLOR_TEMP,
    CONF_EFFECT_DURATION,
    CONF_EFFECT_RGB_COLOR,
    CONF_EFFECT_TRANSITION,
    CONF_ENTITY_ID,
    CONF_ENTITY_TYPE,
    CONF_FALSE_DETECTION_GRACE,
    CONF_FALSE_OFF_DELAY,
    CONF_FILTER_AREAS,
    CONF_FILTER_LABELS,
    CONF_ILLUMINANCE_HYSTERESIS,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_MAINTAIN_SENSORS,
    CONF_MATCH_SCHEDULE_AFTER_RESTART,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OCCUPANCY_TURN_ON,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_PRESELECT_ALL,
    CONF_PRESET_TYPE,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_END_ACTION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_INVERT,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_OPERATOR,
    CONF_SCHEDULE_SENSOR,
    CONF_SCHEDULE_SOURCE,
    CONF_SELECTED_ENTITIES,
    CONF_SETTINGS_PRESET,
    CONF_SETTINGS_PRESETS,
    CONF_STANDBY_BRIGHTNESS,
    CONF_STANDBY_COLOR_TEMP,
    CONF_STANDBY_RGB_COLOR,
    CONF_START_FROM_LIGHT,
    CONF_TARGET_LIGHTS,
    CONF_TIME_WINDOWS,
    CONF_TRIGGER_SENSORS,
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
    CONFIG_ENTRY_MINOR_VERSION,
    CONFIG_ENTRY_VERSION,
    DATA_DISCOVERY_RESERVED,
    DEFAULT_BRIGHTNESS_STEP,
    DEFAULT_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    DEFAULT_DOOR_MODE,
    DEFAULT_EFFECT_BRIGHTNESS,
    DEFAULT_EFFECT_DURATION,
    DEFAULT_FALSE_DETECTION_GRACE,
    DEFAULT_FALSE_OFF_DELAY,
    DEFAULT_ILLUMINANCE_HYSTERESIS,
    DEFAULT_ILLUMINANCE_MODE,
    DEFAULT_ILLUMINANCE_THRESHOLD,
    DEFAULT_MATCH_SCHEDULE_AFTER_RESTART,
    DEFAULT_OCCUPANCY_TIMEOUT,
    DEFAULT_OCCUPANCY_TURN_ON,
    DEFAULT_SCHEDULE_END_ACTION,
    DEFAULT_SCHEDULE_MODE,
    DEFAULT_SCHEDULE_OPERATOR,
    DEFAULT_TURN_OFF_TIMEOUT,
    DEFAULT_WARN_DURATION,
    DOMAIN,
    DOOR_MODES,
    EDGE_COMBINE,
    EDGE_OFFSET,
    EDGE_SUN,
    EDGE_TIME,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_LIGHT_PRESET,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_REMOTE,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    ILLUMINANCE_MODES,
    MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    MATCH_SCHEDULE_AFTER_RESTART_CHOICES,
    OCCUPANCY_TURN_ON_CHOICES,
    PRESET_TYPES,
    REMOTE_ACTION_FIELDS,
    REMOTE_ACTION_OFF,
    REMOTE_ACTION_ON,
    REMOTE_ACTION_PRESET_1,
    REMOTE_ACTION_PRESET_2,
    REMOTE_ACTION_VALUE_KEYS,
    RESERVED_PRESET_NAMES,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_DEFINITION_TIME,
    SCHEDULE_DEFINITIONS,
    SCHEDULE_END_ACTION_KEEP,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_END_ACTIONS,
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_KEEP,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_TURN_OFF,
    SCHEDULE_MODES,
    SCHEDULE_OPERATORS,
    SETTINGS_PRESET_KEYS,
    STANDBY_KEYS,
    SUN_EVENTS,
)
from .helpers import (
    KEEP_ON_ENTITY_DOMAINS as _KEEP_ON_ENTITY_DOMAINS,
    LOOK_KEYS,
    VIRTUAL_LIGHT_TYPES as _VIRTUAL_LIGHT_TYPES,
    chosen_preset,
    entity_id_changed_to,
    entry_settings as _entry_settings,
    existing_presets,
    light_descendants as _light_descendants,
    light_member_ids as _light_member_ids,
    light_owners as _light_owners,
    lights_controlled as _lights_controlled,
    lights_lit_with as _lights_lit_with,
    lights_offering,
    lights_support_brightness,
    lights_support_color,
    lights_support_color_temp,
    lights_support_transition,
    match_option,
    sensors_depend_on as _sensors_depend_on,
    shared_lights as _shared_lights,
    turn_off_timeout as _turn_off_timeout,
    virtual_light_entries as _virtual_light_entries,
)
from .remote import (
    CLICK_DOUBLE,
    CLICK_SINGLE,
    entity_double_click_supported,
    entity_single_click_supported,
    is_isy_button,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Sequence

    from homeassistant.core import HomeAssistant

    # A config-flow step handler; invoked with no arguments to (re-)show its
    # form, since every step defaults user_input to None.
    _StepHandler = Callable[..., Awaitable[config_entries.FlowResult]]

_LOGGER = logging.getLogger(__name__)

# "none" lets a previously chosen sun event be cleared in the options flow:
# a bare SelectSelector can't be cleared once it has a value.
_SUN_OPTIONS = ["none", *SUN_EVENTS]
_COMBINE_OPTIONS = [COMBINE_LATEST, COMBINE_EARLIEST]

# Optional brightness (percent) for automatic turn-ons of a virtual light.
_AUTO_ON_BRIGHTNESS_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=1, max=100, step=1, unit_of_measurement="%", mode="box"
    )
)

# Off warning sequence stage durations (0 disables a stage).
_STAGE_DURATION_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=0, max=3600, step=1, unit_of_measurement="s", mode="box"
    )
)
# Effect-stage brightness allows 0 (blink fully off), unlike auto-on/warn.
_EFFECT_BRIGHTNESS_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=0, max=100, step=1, unit_of_measurement="%", mode="box"
    )
)
# Optional transitions for the light's own service calls (blank/0 = none).
_TRANSITION_SELECTOR = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=0, max=300, step=0.1, unit_of_measurement="s", mode="box"
    )
)
# Optional colors for automatic turn-ons and the effect and warn stages. A
# color is forwarded to every member light in one call; HA filters/converts
# it per real light, so brightness-only members simply ignore it.
_COLOR_TEMP_SELECTOR = selector.ColorTempSelector(
    selector.ColorTempSelectorConfig(
        unit=selector.ColorTempSelectorUnit.KELVIN, min=2000, max=6500
    )
)
_RGB_COLOR_SELECTOR = selector.ColorRGBSelector()

# Every optional color is stored as one of two mutually exclusive keys (a
# color temperature or an [r, g, b]), set through a pair of swatch selectors.
# The frontend offers no way to clear a bare color selector once it has a
# value, so each pair gets a "Color mode" field: it is form-only (never
# stored), prefilled from whichever key is set, and on submit keeps only the
# key it selects; "none" keeps neither, which is the only way to clear a
# color. Left blank (new forms, programmatic submissions) it keeps the color
# fields exactly as submitted.
COLOR_MODE_NONE = "none"
COLOR_MODE_TEMP = "color_temp"
COLOR_MODE_RGB = "rgb_color"
_COLOR_MODE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[COLOR_MODE_NONE, COLOR_MODE_TEMP, COLOR_MODE_RGB],
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key="color_mode",
    )
)

CONF_AUTO_ON_COLOR_MODE = "auto_on_color_mode"
CONF_EFFECT_COLOR_MODE = "effect_color_mode"
CONF_WARN_COLOR_MODE = "warn_color_mode"
CONF_STANDBY_COLOR_MODE = "standby_color_mode"
CONF_ON_COLOR_MODE = "on_color_mode"
CONF_PRESET_1_COLOR_MODE = "preset_1_color_mode"
CONF_PRESET_2_COLOR_MODE = "preset_2_color_mode"

# The (mode, color temperature, rgb) key triplets of each form's color pairs.
_LIGHT_COLOR_GROUPS: tuple[tuple[str, str, str], ...] = (
    (CONF_AUTO_ON_COLOR_MODE, CONF_AUTO_ON_COLOR_TEMP, CONF_AUTO_ON_RGB_COLOR),
    (CONF_EFFECT_COLOR_MODE, CONF_EFFECT_COLOR_TEMP, CONF_EFFECT_RGB_COLOR),
    (CONF_WARN_COLOR_MODE, CONF_WARN_COLOR_TEMP, CONF_WARN_RGB_COLOR),
    (CONF_STANDBY_COLOR_MODE, CONF_STANDBY_COLOR_TEMP, CONF_STANDBY_RGB_COLOR),
)
_ACTION_COLOR_MODE_KEYS: dict[str, tuple[str, ...]] = {
    REMOTE_ACTION_ON: (CONF_ON_COLOR_MODE,),
    REMOTE_ACTION_PRESET_1: (CONF_PRESET_1_COLOR_MODE,),
    REMOTE_ACTION_PRESET_2: (CONF_PRESET_2_COLOR_MODE,),
}
_REMOTE_COLOR_GROUPS: tuple[tuple[str, str, str], ...] = tuple(
    (_ACTION_COLOR_MODE_KEYS[action][0], color_temp_key, rgb_key)
    for action, (_, color_temp_key, rgb_key) in REMOTE_ACTION_VALUE_KEYS.items()
)

# ---------------------------------------------------------------------------
# Collapsible form sections
#
# The forms group their fields into collapsible sections, but that grouping is
# presentation only: entries keep storing one flat mapping. Submitted section
# sub-dicts are flattened straight back by _flatten_sections, and entry settings
# are re-nested by _nest_sections so add_suggested_values_to_schema (which
# recurses into sections) can prefill the forms. Section keys must therefore
# never collide with a CONF_* key.
#
# Every section is vol.Required with NO marker default. A marker default gets
# serialized onto the expandable field itself, and the frontend's initial-data
# pass prefers a field default over recursing into a section, so a section
# default (even an empty dict) hides every per-field default and suggested
# value inside it. Submissions must therefore include each section key: the
# frontend always submits sections (collapsed or not), and programmatic
# submissions pass an empty dict, which voluptuous validates against the
# section schema, filling in the per-field defaults.
# ---------------------------------------------------------------------------

SECTION_BEHAVIOR = "behavior"
SECTION_WARNING = "warning"
SECTION_STANDBY = "standby"
SECTION_SENSORS = "sensors"
SECTION_ADVANCED = "advanced"
SECTION_ON_VALUES = "turn_on_values"
# No fields: its text says which settings preset a light uses, and nothing else on
# the light's form can show a text only sometimes.
SECTION_PRESET_IN_USE = "preset_in_use"

# Which settings live in which section of the virtual-light form.
_LIGHT_SECTIONS: dict[str, tuple[str, ...]] = {
    SECTION_BEHAVIOR: (
        CONF_FALSE_OFF_DELAY,
        CONF_AUTO_ON_BRIGHTNESS,
        CONF_AUTO_ON_COLOR_MODE,
        CONF_AUTO_ON_COLOR_TEMP,
        CONF_AUTO_ON_RGB_COLOR,
        CONF_TURN_ON_SELECTION_ENTITIES,
        CONF_TURN_ON_SELECTION_OPTION,
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
        CONF_AUTO_ON_TRANSITION,
        CONF_AUTO_OFF_TRANSITION,
    ),
    SECTION_WARNING: (
        CONF_EFFECT_DURATION,
        CONF_EFFECT_BRIGHTNESS,
        CONF_EFFECT_COLOR_MODE,
        CONF_EFFECT_COLOR_TEMP,
        CONF_EFFECT_RGB_COLOR,
        CONF_EFFECT_TRANSITION,
        CONF_WARN_DURATION,
        CONF_WARN_BRIGHTNESS,
        CONF_WARN_COLOR_MODE,
        CONF_WARN_COLOR_TEMP,
        CONF_WARN_RGB_COLOR,
        CONF_WARN_TRANSITION,
    ),
    # Only a Virtual Scheduled Light's inside-schedule form shows this section.
    SECTION_STANDBY: (
        CONF_STANDBY_BRIGHTNESS,
        CONF_STANDBY_COLOR_MODE,
        CONF_STANDBY_COLOR_TEMP,
        CONF_STANDBY_RGB_COLOR,
    ),
    SECTION_SENSORS: (
        CONF_OCCUPANCY_SENSOR,
        CONF_OCCUPANCY_TURN_ON,
        CONF_MAINTAIN_OCCUPANCY_SENSOR,
        CONF_ILLUMINANCE_SENSOR,
        CONF_ILLUMINANCE_MODE,
        CONF_SCHEDULE_SENSOR,
        CONF_SCHEDULE_MODE,
        CONF_MATCH_SCHEDULE_AFTER_RESTART,
        CONF_DOOR_SENSOR,
        CONF_DOOR_MODE,
        CONF_KEEP_ON_ENTITIES,
        CONF_TURN_ON_TRIGGERS,
        CONF_TURN_OFF_TRIGGERS,
    ),
    SECTION_ADVANCED: (CONF_ENTITY_ID,),
    SECTION_PRESET_IN_USE: (),
}

_OCCUPANCY_SECTIONS: dict[str, tuple[str, ...]] = {
    SECTION_ADVANCED: (
        CONF_FALSE_DETECTION_GRACE,
        CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
        CONF_ENTITY_ID,
    ),
}

# Combined occupancy, illuminance and schedule only tuck the optional
# entity_id away; their remaining fields stay top-level.
_ENTITY_ID_SECTIONS: dict[str, tuple[str, ...]] = {
    SECTION_ADVANCED: (CONF_ENTITY_ID,),
}

# One section per bindable remote action (the action name is the section key),
# each holding its single-/double-click button pickers; presets add their
# brightness/color value fields. Turn on's values get a section of their own,
# so the everyday form stays short.
_REMOTE_VALUE_KEYS: dict[str, tuple[str, ...]] = {
    action: (*keys, *_ACTION_COLOR_MODE_KEYS[action])
    for action, keys in REMOTE_ACTION_VALUE_KEYS.items()
}
_REMOTE_SECTIONS: dict[str, tuple[str, ...]] = {
    action: (
        single_key,
        double_key,
        *(_REMOTE_VALUE_KEYS.get(action, ()) if action != REMOTE_ACTION_ON else ()),
    )
    for single_key, double_key, action in REMOTE_ACTION_FIELDS
}
_REMOTE_SECTIONS[SECTION_ON_VALUES] = _REMOTE_VALUE_KEYS[REMOTE_ACTION_ON]


def _flatten_sections(
    user_input: dict[str, Any], layout: dict[str, tuple[str, ...]]
) -> dict[str, Any]:
    """Collapse a form's section sub-dicts back into a flat mapping."""
    flat = dict(user_input)
    for key in layout:
        flat.update(flat.pop(key, None) or {})
    return flat


def _nest_sections(
    values: dict[str, Any], layout: dict[str, tuple[str, ...]]
) -> dict[str, Any]:
    """Group flat entry settings into section sub-dicts for form prefills."""
    nested = dict(values)
    for section_key, fields in layout.items():
        inner = {f: nested.pop(f) for f in fields if f in nested}
        if inner:
            nested[section_key] = inner
    return nested


def _apply_color_modes(
    flat: dict[str, Any], groups: tuple[tuple[str, str, str], ...]
) -> dict[str, Any]:
    """Resolve each submitted Color mode field against its color pair.

    A submitted mode keeps only the color key it names ("none" keeps
    neither, clearing a previously stored color) and is dropped itself, so
    only the color keys are ever stored. An absent mode (a new form's blank
    field, or a programmatic submission) leaves the pair as submitted;
    the conflict validations then catch a double submission.
    """
    for mode_key, color_temp_key, rgb_key in groups:
        mode = flat.pop(mode_key, None)
        if mode is None:
            continue
        if mode != COLOR_MODE_TEMP:
            flat.pop(color_temp_key, None)
        if mode != COLOR_MODE_RGB:
            flat.pop(rgb_key, None)
    return flat


def _derive_color_modes(
    values: dict[str, Any], groups: tuple[tuple[str, str, str], ...]
) -> dict[str, Any]:
    """Prefill each Color mode field from whichever of its pair is stored.

    A group with no stored color gets no mode: prefilling "none" would make
    the untouched field authoritative and silently discard a color set
    beside it, so the field starts blank until a color exists.
    """
    derived = dict(values)
    for mode_key, color_temp_key, rgb_key in groups:
        if values.get(color_temp_key):
            derived[mode_key] = COLOR_MODE_TEMP
        elif values.get(rgb_key):
            derived[mode_key] = COLOR_MODE_RGB
    return derived


def _flatten_light(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten a Virtual Light submission into the stored flat shape.

    A cleared turn-off timeout is absent from the submission; it is stored
    as None, since a missing key reads as the 300 s default.
    """
    flat = _flatten_sections(user_input, _LIGHT_SECTIONS)
    flat.setdefault(CONF_TURN_OFF_TIMEOUT, None)
    return _apply_color_modes(flat, _LIGHT_COLOR_GROUPS)


def _nest_light(values: dict[str, Any]) -> dict[str, Any]:
    """Nest a stored settings mapping into the form shape for a prefill."""
    return _nest_sections(
        _derive_color_modes(values, _LIGHT_COLOR_GROUPS), _LIGHT_SECTIONS
    )


def _flatten_remote(user_input: dict[str, Any]) -> dict[str, Any]:
    """Flatten a Virtual Remote submission into the stored flat shape."""
    flat = _flatten_sections(user_input, _REMOTE_SECTIONS)
    return _apply_color_modes(flat, _REMOTE_COLOR_GROUPS)


def _nest_remote(values: dict[str, Any]) -> dict[str, Any]:
    """Nest a Virtual Remote's entry settings into the form shape for a prefill."""
    return _nest_sections(
        _derive_color_modes(values, _REMOTE_COLOR_GROUPS), _REMOTE_SECTIONS
    )


def _entity_id_section() -> dict:
    """Collapsed Advanced section holding only the optional entity_id."""
    return {
        vol.Required(SECTION_ADVANCED): section(
            vol.Schema({vol.Optional(CONF_ENTITY_ID): selector.TextSelector()}),
            {"collapsed": True},
        )
    }


def _window_from_input(user_input: dict[str, Any]) -> dict | None:
    """Build a schedule window dict from the start/end sections, or None.

    The section keys match the stored window shape, so a submitted edge dict
    maps straight onto a window edge (minus the "none" sun placeholder and
    zero offset).
    """

    def _edge(data: dict[str, Any]) -> dict | None:
        edge: dict = {}
        if data.get(EDGE_TIME):
            edge[EDGE_TIME] = data[EDGE_TIME]
        sun = data.get(EDGE_SUN)
        if sun and sun != "none":
            edge[EDGE_SUN] = sun
            offset = int(data.get(EDGE_OFFSET) or 0)
            if offset:
                edge[EDGE_OFFSET] = offset
            edge[EDGE_COMBINE] = data.get(EDGE_COMBINE, COMBINE_LATEST)
        return edge or None

    start = _edge(user_input.get("start") or {})
    end = _edge(user_input.get("end") or {})
    if start and end:
        return {"start": start, "end": end}
    return None


def _offset_without_sun(user_input: dict[str, Any]) -> bool:
    """Return True when an edge has a sun offset but no sun event to shift."""
    return any(
        int((user_input.get(key) or {}).get(EDGE_OFFSET) or 0)
        and (user_input.get(key) or {}).get(EDGE_SUN) in (None, "none")
        for key in ("start", "end")
    )


def _window_input_provided(user_input: dict[str, Any]) -> bool:
    """Return True when the user filled in any window edge field at all."""
    return any(
        (user_input.get(key) or {}).get(EDGE_TIME)
        or (user_input.get(key) or {}).get(EDGE_SUN) not in (None, "none")
        for key in ("start", "end")
    )


def _window_suggested(window: dict | None) -> dict:
    """Suggested start/end section values from a stored window."""

    def _edge(edge: dict | None) -> dict:
        return edge if isinstance(edge, dict) else {}

    window = window or {}
    return {"start": _edge(window.get("start")), "end": _edge(window.get("end"))}


def _schedule_edge_fields() -> dict:
    """Start/end sections for the schedule window (expanded, both required)."""

    def _edge_section() -> section:
        return section(
            vol.Schema(
                {
                    vol.Optional(EDGE_TIME): selector.TimeSelector(),
                    vol.Optional(EDGE_SUN, default="none"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=_SUN_OPTIONS, translation_key="sun_event"
                        )
                    ),
                    vol.Optional(EDGE_OFFSET, default=0): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=-720,
                            max=720,
                            step=1,
                            unit_of_measurement="min",
                            mode="box",
                        )
                    ),
                    vol.Optional(
                        EDGE_COMBINE, default=COMBINE_LATEST
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=_COMBINE_OPTIONS, translation_key="combine_mode"
                        )
                    ),
                }
            ),
            {"collapsed": False},
        )

    return {
        vol.Required("start"): _edge_section(),
        vol.Required("end"): _edge_section(),
    }


# Pickers for a virtual light's optional sensor references and keep-on entities.
# The occupancy, maintain occupancy, illuminance and schedule sensors are
# MoLight virtual sensors (integration=DOMAIN). Schedule sensors have no suitable
# device_class, so their picker is built dynamically below from MoLight schedule
# config entries.
# The door sensor is a plain real contact sensor or cover, so its picker is
# not restricted to MoLight, only to door-ish device classes.
# Keep-on entities can be anything with an on/off state, so that picker is
# narrowed only to the domains in KEEP_ON_ENTITY_DOMAINS.
_LIGHT_REF_SELECTORS = {
    CONF_OCCUPANCY_SENSOR: selector.EntitySelectorConfig(
        integration=DOMAIN,
        domain="binary_sensor",
        device_class="occupancy",
        multiple=False,
    ),
    CONF_MAINTAIN_OCCUPANCY_SENSOR: selector.EntitySelectorConfig(
        integration=DOMAIN,
        domain="binary_sensor",
        device_class="occupancy",
        multiple=False,
    ),
    CONF_ILLUMINANCE_SENSOR: selector.EntitySelectorConfig(
        integration=DOMAIN,
        domain="binary_sensor",
        device_class="light",
        multiple=False,
    ),
    CONF_DOOR_SENSOR: selector.EntitySelectorConfig(
        filter=[
            {
                "domain": "binary_sensor",
                "device_class": ["door", "garage_door", "opening", "window"],
            },
            {"domain": "cover", "device_class": ["door", "garage", "gate"]},
        ],
        multiple=False,
    ),
    CONF_KEEP_ON_ENTITIES: selector.EntitySelectorConfig(
        filter={"domain": _KEEP_ON_ENTITY_DOMAINS}, multiple=True
    ),
}


def _registry_entry(hass: HomeAssistant, entity_id: str) -> er.RegistryEntry | None:
    """Look an entity up by its entity ID, or by the one it has since changed to."""
    registry = er.async_get(hass)
    if (reg_entry := registry.async_get(entity_id)) is not None:
        return reg_entry
    new_entity_id = entity_id_changed_to(hass, entity_id)
    return registry.async_get(new_entity_id) if new_entity_id else None


def _effective_occupancy_timeout(
    hass: HomeAssistant, entity_id: str, _seen: set[str] | None = None
) -> int | None:
    """Resolve the occupancy timeout (seconds) behind a MoLight occupancy sensor.

    For a Virtual Occupancy Sensor this is its configured timeout; for a
    combined sensor it is the max across all constituent sensors (the
    timer anchor is the constituent that clears last). Combined
    sensors can reference each other, and while the flows reject cycles a
    hand-edited entry settings could still hold one, so entities already being
    resolved are skipped.
    """
    if _seen is None:
        _seen = set()
    if entity_id in _seen:
        return None
    _seen.add(entity_id)
    reg_entry = _registry_entry(hass, entity_id)
    if reg_entry is None or reg_entry.config_entry_id is None:
        return None
    entry = hass.config_entries.async_get_entry(reg_entry.config_entry_id)
    if entry is None or entry.domain != DOMAIN:
        return None

    cfg = _entry_settings(entry)
    entity_type = cfg.get(CONF_ENTITY_TYPE)
    if entity_type == ENTITY_TYPE_OCCUPANCY:
        return int(cfg.get(CONF_OCCUPANCY_TIMEOUT, DEFAULT_OCCUPANCY_TIMEOUT))
    if entity_type == ENTITY_TYPE_COMBINED_OCCUPANCY:
        constituents = cfg.get(CONF_TRIGGER_SENSORS, []) + cfg.get(
            CONF_MAINTAIN_SENSORS, []
        )
        timeouts = [
            t
            for e in constituents
            if (t := _effective_occupancy_timeout(hass, e, _seen)) is not None
        ]
        return max(timeouts, default=None)
    return None


def _molight_occupancy_sensor_ids(hass: HomeAssistant) -> list[str]:
    """Entity IDs created by MoLight occupancy and combined-occupancy entries."""
    registry = er.async_get(hass)
    entity_ids: list[str] = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if _entry_settings(entry).get(CONF_ENTITY_TYPE) not in (
            ENTITY_TYPE_OCCUPANCY,
            ENTITY_TYPE_COMBINED_OCCUPANCY,
        ):
            continue
        entity_ids.extend(
            entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
            if entity.domain == "binary_sensor"
        )
    return sorted(entity_ids)


_SCHEDULE_SOURCE_DOMAINS = ["binary_sensor", "schedule"]

# Both are schedules to everything that references one.
_SCHEDULE_SENSOR_TYPES = (ENTITY_TYPE_SCHEDULE, ENTITY_TYPE_COMBINED_SCHEDULE)


def _molight_schedule_sensor_ids(hass: HomeAssistant) -> list[str]:
    """Entity IDs created by MoLight schedule and combined-schedule entries."""
    registry = er.async_get(hass)
    return sorted(
        entity.entity_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if _entry_settings(entry).get(CONF_ENTITY_TYPE) in _SCHEDULE_SENSOR_TYPES
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.domain == "binary_sensor"
    )


def _settings_preset_picker_ids(hass: HomeAssistant) -> list[str]:
    """Entity IDs of the Settings Preset pickers, MoLight's only select entities."""
    return sorted(
        entity.entity_id
        for entity in er.async_get(hass).entities.values()
        if entity.domain == "select" and entity.platform == DOMAIN
    )


def _virtual_entity_type(hass: HomeAssistant, entity_id: str | None) -> str | None:
    """Return the virtual entity type backing an entity, if any."""
    if not entity_id:
        return None
    reg_entry = _registry_entry(hass, entity_id)
    if (
        reg_entry is None
        or reg_entry.domain != "binary_sensor"
        or reg_entry.config_entry_id is None
    ):
        return None
    entry = hass.config_entries.async_get_entry(reg_entry.config_entry_id)
    if entry is None or entry.domain != DOMAIN:
        return None
    return _entry_settings(entry).get(CONF_ENTITY_TYPE)


def _schedule_sensor_selector(
    hass: HomeAssistant,
    *,
    legacy_entity: str | None = None,
    multiple: bool = False,
    exclude: list[str] | None = None,
) -> selector.EntitySelector:
    """Build a picker containing schedules plus one configured legacy sensor."""
    registry = er.async_get(hass)
    schedule_ids = set(_molight_schedule_sensor_ids(hass))
    excluded_ids = sorted(
        {
            entity.entity_id
            for entity in registry.entities.values()
            if entity.domain == "binary_sensor"
            and entity.platform == DOMAIN
            and entity.entity_id not in schedule_ids
        }.union(exclude or [])
    )
    if legacy_entity in excluded_ids:
        # Before schedule pickers were type-filtered they offered every MoLight
        # binary sensor. Keep such a selection visible while it remains stored,
        # but do not offer it for a new configuration.
        excluded_ids.remove(legacy_entity)
    return selector.EntitySelector(
        selector.EntitySelectorConfig(
            integration=DOMAIN,
            domain="binary_sensor",
            exclude_entities=excluded_ids,
            multiple=multiple,
        )
    )


def _schedule_sensor_is_allowed(
    hass: HomeAssistant,
    entity_id: str | None,
    *,
    legacy_entity: str | None = None,
) -> bool:
    """Return whether a schedule sensor is valid or legacy."""
    if not entity_id:
        return True
    entity_type = _virtual_entity_type(hass, entity_id)
    return entity_type in _SCHEDULE_SENSOR_TYPES or (
        entity_id == legacy_entity and entity_type is not None
    )


def _schedule_source_is_molight_schedule(
    hass: HomeAssistant, entity_id: str | None
) -> bool:
    """Return whether an entity is backed by a MoLight schedule entry."""
    return _virtual_entity_type(hass, entity_id) in _SCHEDULE_SENSOR_TYPES


def _entry_entity_ids(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> list[str]:
    """Return the entity IDs a config entry has registered."""
    return [
        entity.entity_id
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
    ]


def _combined_schedule_fields(hass: HomeAssistant, exclude: list[str]) -> dict:
    """Return the inputs, operator and invert fields of a combined schedule form."""
    return {
        vol.Required(CONF_SCHEDULE_INPUTS): _schedule_sensor_selector(
            hass, multiple=True, exclude=exclude
        ),
        vol.Required(
            CONF_SCHEDULE_OPERATOR, default=DEFAULT_SCHEDULE_OPERATOR
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=SCHEDULE_OPERATORS, translation_key=CONF_SCHEDULE_OPERATOR
            )
        ),
        vol.Optional(CONF_SCHEDULE_INVERT, default=False): selector.BooleanSelector(),
    }


def _validate_combined_schedule_inputs(
    hass: HomeAssistant, inputs: list[str]
) -> dict[str, str]:
    """Require at least one input, each a MoLight schedule."""
    if not inputs:
        return {CONF_SCHEDULE_INPUTS: "schedule_inputs_required"}
    if not all(_schedule_sensor_is_allowed(hass, e) for e in inputs):
        return {CONF_SCHEDULE_INPUTS: "schedule_sensor_not_schedule"}
    return {}


_COMBINED_INPUTS: dict[str, Callable[[dict[str, Any]], list[str]]] = {
    ENTITY_TYPE_COMBINED_OCCUPANCY: lambda cfg: (
        cfg.get(CONF_TRIGGER_SENSORS, []) + cfg.get(CONF_MAINTAIN_SENSORS, [])
    ),
    ENTITY_TYPE_COMBINED_SCHEDULE: lambda cfg: cfg.get(CONF_SCHEDULE_INPUTS, []),
}


def _combined_creates_cycle(
    hass: HomeAssistant,
    edited_entry: config_entries.ConfigEntry,
    proposed_constituents: list[str],
) -> bool:
    """Return True when the proposed combined-sensor references form a cycle.

    Resolve entity IDs through the registry so the graph is keyed by stable config
    entry ids. Starting from the edited entry's proposed outgoing edges, a path
    back to that entry is either a direct self-reference or an indirect cycle.
    Only entries of the edited entry's own combined type are followed.
    """
    target_entry_id = edited_entry.entry_id
    entity_type = _entry_settings(edited_entry)[CONF_ENTITY_TYPE]
    inputs = _COMBINED_INPUTS[entity_type]
    # A schedule's or an occupancy sensor's source can lead back here
    # through a group.
    if _sensors_depend_on(
        hass, proposed_constituents, _entry_entity_ids(hass, edited_entry)
    ):
        return True

    def _referenced_entries(entity_ids: list[str]) -> list[config_entries.ConfigEntry]:
        entries = []
        for entity_id in entity_ids:
            reg_entry = _registry_entry(hass, entity_id)
            if reg_entry is None or reg_entry.config_entry_id is None:
                continue
            entry = hass.config_entries.async_get_entry(reg_entry.config_entry_id)
            if entry is not None and entry.domain == DOMAIN:
                entries.append(entry)
        return entries

    pending = _referenced_entries(proposed_constituents)
    visited: set[str] = set()
    while pending:
        entry = pending.pop()
        if entry.entry_id == target_entry_id:
            return True
        if entry.entry_id in visited:
            continue
        visited.add(entry.entry_id)

        cfg = _entry_settings(entry)
        if cfg.get(CONF_ENTITY_TYPE) != entity_type:
            continue
        pending.extend(_referenced_entries(inputs(cfg)))

    return False


def _combined_cycle_candidates(
    hass: HomeAssistant, edited_entry: config_entries.ConfigEntry
) -> list[str]:
    """Entity IDs that would create a cycle if selected by the edited entry."""
    registry = er.async_get(hass)
    entity_type = _entry_settings(edited_entry)[CONF_ENTITY_TYPE]
    # A Virtual Schedule Sensor or Virtual Occupancy Sensor can lead back too, through
    # its source.
    entity_types = (
        _SCHEDULE_SENSOR_TYPES
        if entity_type == ENTITY_TYPE_COMBINED_SCHEDULE
        else (ENTITY_TYPE_OCCUPANCY, ENTITY_TYPE_COMBINED_OCCUPANCY)
    )
    excluded: list[str] = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if _entry_settings(entry).get(CONF_ENTITY_TYPE) not in entity_types:
            continue
        excluded.extend(
            entity.entity_id
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
            if entity.domain == "binary_sensor"
            and _combined_creates_cycle(hass, edited_entry, [entity.entity_id])
        )
    return sorted(excluded)


def _min_referencing_turn_off_timeout(
    hass: HomeAssistant, occupancy_entry_id: str
) -> int | None:
    """Smallest turn-off timeout among the settings that reference an occupancy entry.

    Those of a virtual light or a preset, offered or not, which reference the
    entry's entity directly, or a combined sensor that includes it.
    """
    registry = er.async_get(hass)
    sensor_ids = {
        e.entity_id
        for e in er.async_entries_for_config_entry(registry, occupancy_entry_id)
    }
    if not sensor_ids:
        return None

    # Combined sensors may nest other combined sensors, so expand to a
    # fixpoint rather than in a single pass.
    changed = True
    while changed:
        changed = False
        for entry in hass.config_entries.async_entries(DOMAIN):
            cfg = _entry_settings(entry)
            if cfg.get(CONF_ENTITY_TYPE) != ENTITY_TYPE_COMBINED_OCCUPANCY:
                continue
            constituents = cfg.get(CONF_TRIGGER_SENSORS, []) + cfg.get(
                CONF_MAINTAIN_SENSORS, []
            )
            if sensor_ids.intersection(constituents):
                entry_ids = {
                    e.entity_id
                    for e in er.async_entries_for_config_entry(registry, entry.entry_id)
                }
                if not entry_ids <= sensor_ids:
                    sensor_ids.update(entry_ids)
                    changed = True

    timeouts = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        cfg = _entry_settings(entry)
        light_type = cfg.get(CONF_ENTITY_TYPE)
        if light_type == ENTITY_TYPE_LIGHT_PRESET:
            light_type = entry.data[CONF_PRESET_TYPE]
        settings_sets = []
        if light_type == ENTITY_TYPE_LIGHT:
            settings_sets.append(cfg)
        elif light_type == ENTITY_TYPE_SCHEDULED_LIGHT:
            settings_sets.extend(
                (
                    cfg.get(CONF_OUTSIDE_SCHEDULE_SETTINGS, {}),
                    cfg.get(CONF_INSIDE_SCHEDULE_SETTINGS, {}),
                )
            )
        timeouts.extend(
            timeout
            for settings in settings_sets
            if (
                settings.get(CONF_OCCUPANCY_SENSOR) in sensor_ids
                or settings.get(CONF_MAINTAIN_OCCUPANCY_SENSOR) in sensor_ids
            )
            and (timeout := _turn_off_timeout(settings)) is not None
        )
    return min(timeouts, default=None)


def _validate_turn_off_timeout(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> dict[str, str]:
    """Check the turn-off timeout covers every occupancy sensor's occupancy timeout.

    The maintain occupancy sensor's latest_occupied_time feeds the turn-off timer the
    same way the occupancy sensor's does, so both are checked. A blank
    timeout runs no timer, so it passes that check but allows no effect or
    warn stage: they only ever warn of a timer off.
    """
    timeout = _turn_off_timeout(user_input)
    if timeout is None:
        if int(user_input.get(CONF_EFFECT_DURATION) or 0) or int(
            user_input.get(CONF_WARN_DURATION) or 0
        ):
            return {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_blank_warning"}
        return {}
    for key in (CONF_OCCUPANCY_SENSOR, CONF_MAINTAIN_OCCUPANCY_SENSOR):
        entity_id = user_input.get(key)
        if not entity_id:
            continue
        occ_timeout = _effective_occupancy_timeout(hass, entity_id)
        if occ_timeout is not None and timeout < occ_timeout:
            return {CONF_TURN_OFF_TIMEOUT: "turn_off_timeout_too_short"}
    return {}


def _validate_match_schedule_after_restart(
    user_input: dict[str, Any],
) -> dict[str, str]:
    """Only a Follow light can match its schedule after a restart."""
    choice = user_input.get(CONF_MATCH_SCHEDULE_AFTER_RESTART)
    mode = user_input.get(CONF_SCHEDULE_MODE, DEFAULT_SCHEDULE_MODE)
    follow = user_input.get(CONF_SCHEDULE_SENSOR) and mode == SCHEDULE_MODE_FOLLOW
    if choice not in (None, MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND) and not follow:
        return {"base": "match_schedule_after_restart_needs_follow"}
    return {}


def _stale_light_settings(
    hass: HomeAssistant,
    data: dict[str, Any],
    placeholders: dict[str, str],
    own_entities: Sequence[str] = (),
    members: Sequence[str] | None = None,
) -> tuple[str | None, dict[str, str]]:
    """Re-check a light's entry settings (timeouts, keep-on entities) as things are now.

    An occupancy timeout can be raised, or a keep-on group or a preset edited,
    while a later step of the light's form is open, since the unsaved light does
    not reference it yet. Returns the failing settings set (None for the light's
    first form) and the errors, whose names go into placeholders.
    """
    if members is None:
        members = data.get(CONF_LIGHTS, [])

    def _errors(settings: dict[str, Any]) -> dict[str, str]:
        return _validate_turn_off_timeout(hass, settings) or _validate_keep_on_entities(
            hass, settings, own_entities, members
        )

    entity_type = data.get(CONF_ENTITY_TYPE)
    if entity_type == ENTITY_TYPE_SCHEDULED_LIGHT:
        for settings_set in _SCHEDULED_LIGHT_SETTINGS_SETS:
            if errors := _errors(data.get(settings_set) or {}):
                return settings_set, errors
    elif entity_type != ENTITY_TYPE_LIGHT:
        return None, {}
    elif errors := _errors(data):
        return None, errors
    return None, _validate_offered_presets(
        hass, data, own_entities, members, placeholders
    )


def _validate_turn_on_selection(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate and normalize a virtual light's optional turn-on selection."""
    select_entities = list(user_input.get(CONF_TURN_ON_SELECTION_ENTITIES) or ())
    option = str(user_input.get(CONF_TURN_ON_SELECTION_OPTION) or "")
    source_entity = user_input.get(CONF_TURN_ON_SELECTION_SOURCE_ENTITY)

    if not option.strip():
        option = ""
    if not select_entities and not option and not source_entity:
        user_input.pop(CONF_TURN_ON_SELECTION_ENTITIES, None)
        user_input.pop(CONF_TURN_ON_SELECTION_OPTION, None)
        user_input.pop(CONF_TURN_ON_SELECTION_SOURCE_ENTITY, None)
        return {}
    if not select_entities or not option:
        return {"base": "turn_on_selection_incomplete"}
    if source_entity in select_entities:
        return {
            CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
                "turn_on_selection_source_same_as_entity"
            )
        }

    offered, all_read = _turn_on_selection_options(hass, select_entities)
    matched = _match_listed_option(option, offered)
    if matched is None and all_read:
        return {"base": "turn_on_selection_invalid_option"}
    # Unverifiable options are stored as typed; each turn-on matches them.
    user_input[CONF_TURN_ON_SELECTION_OPTION] = option if matched is None else matched

    if source_entity:
        source_state = hass.states.get(source_entity)
        source_options = (
            source_state.attributes.get(ATTR_OPTIONS)
            if source_state is not None
            else None
        )
        if (
            all_read
            and isinstance(source_options, (list, tuple))
            and not any(
                _match_listed_option(str(value), offered) is not None
                for value in source_options
            )
        ):
            return {
                CONF_TURN_ON_SELECTION_SOURCE_ENTITY: (
                    "turn_on_selection_source_no_matching_options"
                )
            }
    return {}


def _turn_on_selection_options(
    hass: HomeAssistant, select_entities: Sequence[str]
) -> tuple[list[Sequence[Any]], bool]:
    """Return each select entity's readable options, and whether all were read."""
    offered = [
        options
        for entity_id in select_entities
        if (state := hass.states.get(entity_id)) is not None
        and isinstance(options := state.attributes.get(ATTR_OPTIONS), (list, tuple))
    ]
    return offered, len(offered) == len(select_entities)


def _match_listed_option(value: str, offered: Sequence[Sequence[Any]]) -> str | None:
    """Return the option as the first select entity that offers it has it, or None."""
    return next(
        (
            matched
            for options in offered
            if (matched := match_option(value, options)) is not None
        ),
        None,
    )


def _current_entity_ids(
    hass: HomeAssistant, submitted: dict[str, Any]
) -> dict[str, Any]:
    """Replace, in a submission, every entity ID that changed since the form opened.

    Checks that compare entities, or read them, must see them as they are now.
    """
    return current_references(hass, submitted)[0]


def _validate_name(data: dict[str, Any]) -> dict[str, str]:
    """Strip the Name in place, rejecting one that is blank."""
    data[CONF_NAME] = str(data.get(CONF_NAME) or "").strip()
    return {} if data[CONF_NAME] else {CONF_NAME: "name_required"}


def _validate_preset_name(
    hass: HomeAssistant,
    data: dict[str, Any],
    own_entry: config_entries.ConfigEntry | None,
) -> dict[str, str]:
    """Strip a preset's Name in place, and check that every picker can tell it apart."""
    if errors := _validate_name(data):
        return errors
    name = data[CONF_NAME].casefold()
    if name in RESERVED_PRESET_NAMES:
        return {CONF_NAME: "preset_name_reserved"}
    if any(
        _entry_settings(entry)[CONF_NAME].casefold() == name
        for entry in _preset_entries(hass)
        if entry is not own_entry
    ):
        return {CONF_NAME: "preset_name_taken"}
    return {}


def _preset_entries(hass: HomeAssistant) -> list[config_entries.ConfigEntry]:
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET
    ]


def _validate_combined_occupancy_roles(user_input: dict[str, Any]) -> dict[str, str]:
    """Reject constituents assigned to both trigger and maintain roles."""
    triggers = set(user_input.get(CONF_TRIGGER_SENSORS, []))
    maintains = set(user_input.get(CONF_MAINTAIN_SENSORS, []))
    if triggers & maintains:
        return {"base": "occupancy_sensor_role_overlap"}
    return {}


def _validate_occupancy_source(
    hass: HomeAssistant, user_input: dict[str, Any], own: Sequence[str] = ()
) -> dict[str, str]:
    """Reject a MoLight occupancy sensor, or a source computed from the edited sensor.

    own names the edited sensor's entities, which a group in the source can
    contain.
    """
    source = user_input.get(CONF_OCCUPANCY_SOURCE)
    if source in _molight_occupancy_sensor_ids(hass):
        return {CONF_OCCUPANCY_SOURCE: "occupancy_source_molight"}
    if source and own and _sensors_depend_on(hass, [source], own):
        return {CONF_OCCUPANCY_SOURCE: "occupancy_source_cycle"}
    return {}


def _validate_stage_transitions(user_input: dict[str, Any]) -> dict[str, str]:
    """Check each stage transition fits inside its stage: transition <= duration.

    A disabled stage has duration 0, so setting a transition for it fails the same
    rule rather than being silently ignored. Durations are whole seconds, as
    the light runs them. The offending fields live inside a collapsed
    section, where the frontend can't anchor a field error, so the first
    violation is reported as a base error.
    """
    for transition_key, duration_key, error in (
        (CONF_EFFECT_TRANSITION, CONF_EFFECT_DURATION, "effect_transition_too_long"),
        (CONF_WARN_TRANSITION, CONF_WARN_DURATION, "warn_transition_too_long"),
    ):
        transition = user_input.get(transition_key)
        if transition is not None and float(transition) > int(
            user_input.get(duration_key) or 0
        ):
            return {"base": error}
    return {}


def _validate_remote(hass: HomeAssistant, cfg: dict[str, Any]) -> dict[str, str]:
    """Check a Virtual Remote form: targets, binding conflicts, presets.

    The button pickers live inside sections, where the frontend can't anchor
    a field error, so most violations are reported as base errors.
    """
    if not cfg.get(CONF_TARGET_LIGHTS):
        return {CONF_TARGET_LIGHTS: "target_lights_required"}
    seen: set[tuple[str, str]] = set()
    bound = False
    for single_key, double_key, _action in REMOTE_ACTION_FIELDS:
        for key, click in ((single_key, CLICK_SINGLE), (double_key, CLICK_DOUBLE)):
            for entity_id in cfg.get(key) or []:
                bound = True
                if (entity_id, click) in seen:
                    return {"base": "button_click_conflict"}
                seen.add((entity_id, click))
                if is_isy_button(hass, entity_id):
                    return {"base": "isy_button_unsupported"}
                if (
                    click == CLICK_SINGLE
                    and entity_single_click_supported(hass, entity_id) is False
                ):
                    return {"base": "single_click_unsupported"}
                if (
                    click == CLICK_DOUBLE
                    and entity_double_click_supported(hass, entity_id) is False
                ):
                    return {"base": "double_click_unsupported"}
    if not bound:
        return {"base": "buttons_required"}
    for single_key, double_key, action in REMOTE_ACTION_FIELDS:
        value_keys = REMOTE_ACTION_VALUE_KEYS.get(action)
        if value_keys is None:
            continue
        brightness_key, color_temp_key, rgb_key = value_keys
        if cfg.get(color_temp_key) and cfg.get(rgb_key):
            return {"base": "preset_color_conflict"}
        if action == REMOTE_ACTION_ON:
            continue
        has_buttons = cfg.get(single_key) or cfg.get(double_key)
        has_values = int(cfg.get(brightness_key) or 0) or any(
            cfg.get(k) not in (None, []) for k in (color_temp_key, rgb_key)
        )
        if has_buttons and not has_values:
            return {"base": "preset_values_required"}
    return {}


def _validate_colors(user_input: dict[str, Any]) -> dict[str, str]:
    """Check the optional color/brightness stage fields are coherent.

    Each color pair is mutually exclusive (a turn-on can only carry one
    color). A submitted Color mode field enforces that by construction, so
    the conflict errors only fire when the field was left blank. An effect
    color needs a visible effect stage (effect_brightness > 0; a blink fully
    off has no color to show), and a stage brightness/color on a disabled
    stage (duration 0) is rejected rather than silently ignored, mirroring the
    stage-transition rule. Reported as base errors: the fields live inside
    collapsed sections, where the frontend can't anchor a field error.
    """
    for color_temp_key, rgb_key, error in (
        (CONF_AUTO_ON_COLOR_TEMP, CONF_AUTO_ON_RGB_COLOR, "auto_on_color_conflict"),
        (CONF_EFFECT_COLOR_TEMP, CONF_EFFECT_RGB_COLOR, "effect_color_conflict"),
        (CONF_WARN_COLOR_TEMP, CONF_WARN_RGB_COLOR, "warn_color_conflict"),
        (CONF_STANDBY_COLOR_TEMP, CONF_STANDBY_RGB_COLOR, "standby_color_conflict"),
    ):
        if user_input.get(color_temp_key) and user_input.get(rgb_key):
            return {"base": error}
    if (
        user_input.get(CONF_STANDBY_COLOR_TEMP)
        or user_input.get(CONF_STANDBY_RGB_COLOR)
    ) and not int(user_input.get(CONF_STANDBY_BRIGHTNESS) or 0):
        # The brightness is what turns standby on.
        return {"base": "standby_color_requires_brightness"}
    effect_color = user_input.get(CONF_EFFECT_COLOR_TEMP) or user_input.get(
        CONF_EFFECT_RGB_COLOR
    )
    if effect_color and not int(user_input.get(CONF_EFFECT_BRIGHTNESS) or 0):
        return {"base": "effect_color_requires_brightness"}
    # Stage durations are whole seconds, as the light runs them.
    if effect_color and not int(user_input.get(CONF_EFFECT_DURATION) or 0):
        return {"base": "effect_color_requires_duration"}
    # 0 is the default and blinks the lights fully off, so only a positive value
    # on a disabled stage is a mistake.
    if int(user_input.get(CONF_EFFECT_BRIGHTNESS) or 0) and not int(
        user_input.get(CONF_EFFECT_DURATION) or 0
    ):
        return {"base": "effect_brightness_requires_duration"}
    if (
        int(user_input.get(CONF_WARN_BRIGHTNESS) or 0)
        or user_input.get(CONF_WARN_COLOR_TEMP)
        or user_input.get(CONF_WARN_RGB_COLOR)
    ) and not int(user_input.get(CONF_WARN_DURATION) or 0):
        return {"base": "warn_values_require_duration"}
    return {}


def _validate_transition_support(
    hass: HomeAssistant, user_input: dict[str, Any], lights: Sequence[str]
) -> dict[str, str]:
    """Reject a configured transition that none of the chosen lights could apply.

    Like the double-click check in _validate_remote, only a positive "none of
    them can" rejects; an unjudgeable light is allowed through. Base error: the
    transition fields sit inside collapsed sections.
    """
    transitions = (
        CONF_AUTO_ON_TRANSITION,
        CONF_AUTO_OFF_TRANSITION,
        CONF_EFFECT_TRANSITION,
        CONF_WARN_TRANSITION,
    )
    if not any(user_input.get(key) for key in transitions):
        return {}
    if lights_support_transition(hass, lights) is False:
        return {"base": "transition_unsupported"}
    return {}


def _validate_brightness_support(
    hass: HomeAssistant, user_input: dict[str, Any], lights: Sequence[str]
) -> dict[str, str]:
    """Reject a configured brightness that none of the chosen lights could apply.

    An effect brightness of 0 is exempt: a blink fully off is sent as turn_off,
    which every light can do; it is the one visible warning that
    still works without dimming.
    """
    keys = (
        CONF_AUTO_ON_BRIGHTNESS,
        CONF_EFFECT_BRIGHTNESS,
        CONF_WARN_BRIGHTNESS,
        CONF_STANDBY_BRIGHTNESS,
    )
    # Whole percent, as the light runs them: below 1 counts as blank.
    if not any(int(user_input.get(key) or 0) for key in keys):
        return {}
    if lights_support_brightness(hass, lights) is False:
        return {"base": "brightness_unsupported"}
    return {}


def _validate_color_support(
    hass: HomeAssistant, user_input: dict[str, Any], lights: Sequence[str]
) -> dict[str, str]:
    """Reject a configured color that none of the chosen lights could show.

    Color temperature and RGB are separate capabilities (a tunable-white bulb
    has one and not the other), so they are judged separately. Same rule as the
    transition check: only a positive "none of them can" rejects, and a mixed group
    passes on the strength of one capable member, which is the documented case.
    """
    color_temp_keys = (
        CONF_AUTO_ON_COLOR_TEMP,
        CONF_EFFECT_COLOR_TEMP,
        CONF_WARN_COLOR_TEMP,
        CONF_STANDBY_COLOR_TEMP,
    )
    if (
        any(user_input.get(key) for key in color_temp_keys)
        and lights_support_color_temp(hass, lights) is False
    ):
        return {"base": "color_temp_unsupported"}
    rgb_keys = (
        CONF_AUTO_ON_RGB_COLOR,
        CONF_EFFECT_RGB_COLOR,
        CONF_WARN_RGB_COLOR,
        CONF_STANDBY_RGB_COLOR,
    )
    if (
        any(user_input.get(key) for key in rgb_keys)
        and lights_support_color(hass, lights) is False
    ):
        return {"base": "color_unsupported"}
    return {}


def _validate_light_settings(
    hass: HomeAssistant, settings: dict[str, Any], lights: Sequence[str] | None
) -> dict[str, str]:
    """Validate one flat Virtual Light settings mapping.

    A preset has no lights (None), so what they support is not an error there.
    """
    errors = _validate_turn_off_timeout(hass, settings)
    errors.update(_validate_stage_transitions(settings))
    errors.update(_validate_colors(settings))
    if lights is None:
        return errors
    errors.update(_validate_transition_support(hass, settings, lights))
    errors.update(_validate_color_support(hass, settings, lights))
    errors.update(_validate_brightness_support(hass, settings, lights))
    return errors


async def _validate_triggers(
    hass: HomeAssistant, settings: dict[str, Any], placeholders: dict[str, str]
) -> dict[str, str]:
    """Reject the first trigger that Home Assistant would not attach.

    Its position in the field and Home Assistant's reason go into placeholders.
    """
    for key, error in (
        (CONF_TURN_ON_TRIGGERS, "turn_on_trigger_invalid"),
        (CONF_TURN_OFF_TRIGGERS, "turn_off_trigger_invalid"),
    ):
        for position, trigger in enumerate(settings.get(key) or [], start=1):
            try:
                await async_validate_trigger_config(hass, [trigger])
            except (vol.Invalid, HomeAssistantError) as err:
                placeholders["position"] = str(position)
                placeholders["reason"] = str(err)
                return {"base": error}
    return {}


def _clean_optional_values(values: dict[str, Any]) -> dict[str, Any]:
    """Drop cleared optional form values before storing a settings mapping.

    A blank turn-off timeout stays, as None: a missing key reads as 300 s.
    """
    return {
        key: value
        for key, value in values.items()
        if value is not None or key == CONF_TURN_OFF_TIMEOUT
    }


def _carry_turn_on_selection(
    values: dict[str, Any], previous: dict[str, Any] | None
) -> None:
    """Keep hidden selection-step values while its select entities all stay listed."""
    kept = (previous or {}).get(CONF_TURN_ON_SELECTION_ENTITIES)
    if not kept or not set(kept) <= set(
        values.get(CONF_TURN_ON_SELECTION_ENTITIES) or ()
    ):
        return
    for key in (CONF_TURN_ON_SELECTION_OPTION, CONF_TURN_ON_SELECTION_SOURCE_ENTITY):
        if key in previous:
            values[key] = previous[key]


# ---------------------------------------------------------------------------
# Shared setting-field schemas
#
# The editable settings of each entity type, with their creation-time defaults
# (optional fields blank). Used both by the create steps and by the
# discovery "adjust defaults" steps, so the two stay in sync. Name, entity_id
# and the wrapped source entity are added by each caller, not here.
# ---------------------------------------------------------------------------


def _occupancy_setting_fields(*, with_entity_id: bool = False) -> dict:
    """Occupancy settings: the timeout up front, expert knobs under Advanced."""
    advanced: dict = {
        vol.Required(
            CONF_FALSE_DETECTION_GRACE, default=DEFAULT_FALSE_DETECTION_GRACE
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=60, unit_of_measurement="s", mode="box"
            )
        ),
        vol.Required(
            CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
            default=DEFAULT_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=3600, unit_of_measurement="s", mode="box"
            )
        ),
    }
    if with_entity_id:
        advanced[vol.Optional(CONF_ENTITY_ID)] = selector.TextSelector()
    return {
        vol.Required(
            CONF_OCCUPANCY_TIMEOUT, default=DEFAULT_OCCUPANCY_TIMEOUT
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=3600, unit_of_measurement="s", mode="box"
            )
        ),
        vol.Required(SECTION_ADVANCED): section(
            vol.Schema(advanced), {"collapsed": True}
        ),
    }


def _validate_illuminance_band(user_input: dict[str, Any]) -> dict[str, str]:
    """Reject a threshold or hysteresis that makes the dark state unreachable.

    Becoming dark requires a reading below threshold - hysteresis; no lux
    sensor reports below 0, so hysteresis >= threshold latches bright forever.
    """
    threshold = float(
        user_input.get(CONF_ILLUMINANCE_THRESHOLD, DEFAULT_ILLUMINANCE_THRESHOLD)
    )
    hysteresis = float(
        user_input.get(CONF_ILLUMINANCE_HYSTERESIS, DEFAULT_ILLUMINANCE_HYSTERESIS)
    )
    if threshold <= 0:
        return {CONF_ILLUMINANCE_THRESHOLD: "threshold_too_low"}
    if hysteresis >= threshold:
        return {CONF_ILLUMINANCE_HYSTERESIS: "hysteresis_too_large"}
    return {}


def _illuminance_setting_fields() -> dict:
    return {
        vol.Required(
            CONF_ILLUMINANCE_THRESHOLD, default=DEFAULT_ILLUMINANCE_THRESHOLD
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100000, step=0.1, unit_of_measurement="lx", mode="box"
            )
        ),
        vol.Required(
            CONF_ILLUMINANCE_HYSTERESIS, default=DEFAULT_ILLUMINANCE_HYSTERESIS
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=10000, step=0.1, unit_of_measurement="lx", mode="box"
            )
        ),
    }


def _light_setting_fields(
    hass: HomeAssistant,
    *,
    with_entity_id: bool = False,
    with_presets: bool = False,
    with_schedule: bool = True,
    with_standby: bool = False,
    legacy_schedule: str | None = None,
    keep_on_exclusions: Sequence[str] = (),
) -> dict:
    """Sectioned settings of a virtual light.

    Only the turn-off timeout stays top-level; everything else is grouped:
    Turn-on & turn-off behavior and the off warning sequence collapsed (defaults are
    fine to start with), the sensor references expanded since they are the point of
    a virtual light. Each mode field sits next to its entity picker. The
    standby section is for a Virtual Scheduled Light's inside-schedule settings.
    """
    sensor_fields: dict = {
        vol.Optional(CONF_OCCUPANCY_SENSOR): selector.EntitySelector(
            _LIGHT_REF_SELECTORS[CONF_OCCUPANCY_SENSOR]
        ),
        vol.Required(
            CONF_OCCUPANCY_TURN_ON, default=DEFAULT_OCCUPANCY_TURN_ON
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=OCCUPANCY_TURN_ON_CHOICES,
                translation_key=CONF_OCCUPANCY_TURN_ON,
            )
        ),
        vol.Optional(CONF_MAINTAIN_OCCUPANCY_SENSOR): selector.EntitySelector(
            _LIGHT_REF_SELECTORS[CONF_MAINTAIN_OCCUPANCY_SENSOR]
        ),
        vol.Optional(CONF_ILLUMINANCE_SENSOR): selector.EntitySelector(
            _LIGHT_REF_SELECTORS[CONF_ILLUMINANCE_SENSOR]
        ),
        vol.Required(
            CONF_ILLUMINANCE_MODE, default=DEFAULT_ILLUMINANCE_MODE
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=ILLUMINANCE_MODES,
                translation_key=CONF_ILLUMINANCE_MODE,
            )
        ),
    }
    if with_schedule:
        sensor_fields.update(
            {
                vol.Optional(CONF_SCHEDULE_SENSOR): _schedule_sensor_selector(
                    hass, legacy_entity=legacy_schedule
                ),
                vol.Required(
                    CONF_SCHEDULE_MODE, default=DEFAULT_SCHEDULE_MODE
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=SCHEDULE_MODES,
                        translation_key=CONF_SCHEDULE_MODE,
                    )
                ),
                vol.Required(
                    CONF_MATCH_SCHEDULE_AFTER_RESTART,
                    default=DEFAULT_MATCH_SCHEDULE_AFTER_RESTART,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=MATCH_SCHEDULE_AFTER_RESTART_CHOICES,
                        translation_key=CONF_MATCH_SCHEDULE_AFTER_RESTART,
                    )
                ),
            }
        )
    sensor_fields.update(
        {
            vol.Optional(CONF_DOOR_SENSOR): selector.EntitySelector(
                _LIGHT_REF_SELECTORS[CONF_DOOR_SENSOR]
            ),
            vol.Required(CONF_DOOR_MODE, default=DEFAULT_DOOR_MODE): (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=DOOR_MODES, translation_key=CONF_DOOR_MODE
                    )
                )
            ),
            vol.Optional(CONF_KEEP_ON_ENTITIES): selector.EntitySelector(
                {
                    **_LIGHT_REF_SELECTORS[CONF_KEEP_ON_ENTITIES],
                    "exclude_entities": list(keep_on_exclusions),
                }
            ),
            vol.Optional(CONF_TURN_ON_TRIGGERS): selector.TriggerSelector(),
            vol.Optional(CONF_TURN_OFF_TRIGGERS): selector.TriggerSelector(),
        }
    )

    fields: dict = {
        # No default: a new form suggests 300, and a cleared field is a blank
        # timeout, which runs no timer.
        vol.Optional(CONF_TURN_OFF_TIMEOUT): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=14400, unit_of_measurement="s", mode="box"
            )
        ),
        vol.Required(SECTION_SENSORS): section(
            vol.Schema(sensor_fields),
            {"collapsed": False},
        ),
        vol.Required(SECTION_BEHAVIOR): section(
            vol.Schema(
                {
                    vol.Required(
                        CONF_FALSE_OFF_DELAY, default=DEFAULT_FALSE_OFF_DELAY
                    ): (
                        selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=0, max=300, unit_of_measurement="s", mode="box"
                            )
                        )
                    ),
                    vol.Optional(CONF_AUTO_ON_BRIGHTNESS): _AUTO_ON_BRIGHTNESS_SELECTOR,
                    vol.Optional(CONF_AUTO_ON_COLOR_MODE): _COLOR_MODE_SELECTOR,
                    vol.Optional(CONF_AUTO_ON_COLOR_TEMP): _COLOR_TEMP_SELECTOR,
                    vol.Optional(CONF_AUTO_ON_RGB_COLOR): _RGB_COLOR_SELECTOR,
                    vol.Optional(
                        CONF_TURN_ON_SELECTION_ENTITIES
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="select",
                            # Picking a preset during the turn-on reloads the light.
                            exclude_entities=_settings_preset_picker_ids(hass),
                            multiple=True,
                        )
                    ),
                    vol.Optional(CONF_AUTO_ON_TRANSITION): _TRANSITION_SELECTOR,
                    vol.Optional(CONF_AUTO_OFF_TRANSITION): _TRANSITION_SELECTOR,
                }
            ),
            {"collapsed": True},
        ),
        vol.Required(SECTION_WARNING): section(
            vol.Schema(
                {
                    vol.Required(
                        CONF_EFFECT_DURATION, default=DEFAULT_EFFECT_DURATION
                    ): _STAGE_DURATION_SELECTOR,
                    vol.Required(
                        CONF_EFFECT_BRIGHTNESS, default=DEFAULT_EFFECT_BRIGHTNESS
                    ): _EFFECT_BRIGHTNESS_SELECTOR,
                    vol.Optional(CONF_EFFECT_COLOR_MODE): _COLOR_MODE_SELECTOR,
                    vol.Optional(CONF_EFFECT_COLOR_TEMP): _COLOR_TEMP_SELECTOR,
                    vol.Optional(CONF_EFFECT_RGB_COLOR): _RGB_COLOR_SELECTOR,
                    vol.Optional(CONF_EFFECT_TRANSITION): _TRANSITION_SELECTOR,
                    vol.Required(
                        CONF_WARN_DURATION, default=DEFAULT_WARN_DURATION
                    ): _STAGE_DURATION_SELECTOR,
                    vol.Optional(CONF_WARN_BRIGHTNESS): _AUTO_ON_BRIGHTNESS_SELECTOR,
                    vol.Optional(CONF_WARN_COLOR_MODE): _COLOR_MODE_SELECTOR,
                    vol.Optional(CONF_WARN_COLOR_TEMP): _COLOR_TEMP_SELECTOR,
                    vol.Optional(CONF_WARN_RGB_COLOR): _RGB_COLOR_SELECTOR,
                    vol.Optional(CONF_WARN_TRANSITION): _TRANSITION_SELECTOR,
                }
            ),
            {"collapsed": True},
        ),
    }
    if with_standby:
        fields[vol.Required(SECTION_STANDBY)] = section(
            vol.Schema(
                {
                    vol.Optional(CONF_STANDBY_BRIGHTNESS): _AUTO_ON_BRIGHTNESS_SELECTOR,
                    vol.Optional(CONF_STANDBY_COLOR_MODE): _COLOR_MODE_SELECTOR,
                    vol.Optional(CONF_STANDBY_COLOR_TEMP): _COLOR_TEMP_SELECTOR,
                    vol.Optional(CONF_STANDBY_RGB_COLOR): _RGB_COLOR_SELECTOR,
                }
            ),
            {"collapsed": True},
        )
    if with_presets:
        fields.update(_settings_presets_field(hass))
    if with_entity_id:
        fields.update(_entity_id_section())
    return fields


def _settings_presets_field(hass: HomeAssistant) -> dict:
    """Return a light's Settings presets field, which lists every preset by name."""
    options = [
        selector.SelectOptionDict(
            value=preset.entry_id, label=_entry_settings(preset)[CONF_NAME]
        )
        for preset in _preset_entries(hass)
    ]
    return {
        vol.Optional(CONF_SETTINGS_PRESETS): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=sorted(options, key=lambda option: option["label"].casefold()),
                multiple=True,
            )
        )
    }


def _with_existing_presets(
    hass: HomeAssistant, data: dict[str, Any], stored: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Return a light's settings as they can be stored or shown.

    The list is data's, without a preset deleted while the form was open. The
    chosen preset is the stored one, as long as the list has it. A light that
    offers none has neither key.
    """
    result = {k: v for k, v in data.items() if k not in SETTINGS_PRESET_KEYS}
    offered = [preset.entry_id for preset in existing_presets(hass, data)]
    if offered:
        result[CONF_SETTINGS_PRESETS] = offered
    if (chosen := (stored or {}).get(CONF_SETTINGS_PRESET)) in offered:
        result[CONF_SETTINGS_PRESET] = chosen
    return result


def _schedule_end_action_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=SCHEDULE_END_ACTIONS, translation_key=CONF_SCHEDULE_END_ACTION
        )
    )


def _turn_on_selection_fields(hass: HomeAssistant, select_entities: list[str]) -> dict:
    """Fields shown after a virtual light's turn-on selection entities are known."""
    if len(select_entities) == 1:
        option_selector: selector.Selector = selector.StateSelector(
            selector.StateSelectorConfig(
                entity_id=select_entities[0],
                hide_states=[STATE_UNAVAILABLE, STATE_UNKNOWN],
                multiple=False,
            )
        )
    else:
        # A state selector takes one entity: list every entity's options, once each.
        offered, all_read = _turn_on_selection_options(hass, select_entities)
        option_selector = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(
                    dict.fromkeys(str(o) for options in offered for o in options)
                ),
                custom_value=not all_read,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    return {
        vol.Optional(CONF_TURN_ON_SELECTION_SOURCE_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=["input_select", "select"],
                exclude_entities=select_entities,
                multiple=False,
            )
        ),
        vol.Required(CONF_TURN_ON_SELECTION_OPTION): option_selector,
    }


def _remote_top_fields() -> dict:
    """Top-level Virtual Remote fields: the target lights and the brightness step."""
    return {
        vol.Required(CONF_TARGET_LIGHTS): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="light", multiple=True)
        ),
        vol.Required(CONF_BRIGHTNESS_STEP, default=DEFAULT_BRIGHTNESS_STEP): (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=50, step=1, unit_of_measurement="%", mode="box"
                )
            )
        ),
    }


def _remote_setting_fields() -> dict:
    """Sectioned button bindings of a Virtual Remote entry.

    One collapsible section per bindable action, each holding a single- and a
    double-click button multi-picker (multiple remotes can drive one room);
    the presets add their brightness/color values, and Turn on's optional
    values follow it in a section of their own. Turn on and turn off start
    expanded as the common case, everything else collapsed.
    """

    def _event_buttons_selector() -> selector.EntitySelector:
        return selector.EntitySelector(
            selector.EntitySelectorConfig(domain="event", multiple=True)
        )

    def _value_fields(action: str) -> dict:
        brightness_key, color_temp_key, rgb_key = REMOTE_ACTION_VALUE_KEYS[action]
        (mode_key,) = _ACTION_COLOR_MODE_KEYS[action]
        return {
            vol.Optional(brightness_key): _AUTO_ON_BRIGHTNESS_SELECTOR,
            vol.Optional(mode_key): _COLOR_MODE_SELECTOR,
            vol.Optional(color_temp_key): _COLOR_TEMP_SELECTOR,
            vol.Optional(rgb_key): _RGB_COLOR_SELECTOR,
        }

    expanded = {REMOTE_ACTION_ON, REMOTE_ACTION_OFF}
    fields: dict = {}
    for single_key, double_key, action in REMOTE_ACTION_FIELDS:
        inner: dict = {
            vol.Optional(single_key): _event_buttons_selector(),
            vol.Optional(double_key): _event_buttons_selector(),
        }
        if action in REMOTE_ACTION_VALUE_KEYS and action != REMOTE_ACTION_ON:
            inner.update(_value_fields(action))
        fields[vol.Required(action)] = section(
            vol.Schema(inner), {"collapsed": action not in expanded}
        )
        if action == REMOTE_ACTION_ON:
            fields[vol.Required(SECTION_ON_VALUES)] = section(
                vol.Schema(_value_fields(action)), {"collapsed": True}
            )
    return fields


# ---------------------------------------------------------------------------
# Discovery: scan real entities and bulk-create virtual entities for them
# ---------------------------------------------------------------------------


def _molight_used_entities(hass: HomeAssistant, key: str) -> set[str]:
    """Real entity_ids already wrapped by existing MoLight entries under `key`."""
    used: set[str] = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        val = _entry_settings(entry).get(key)
        if isinstance(val, list):
            used.update(val)
        elif val:
            used.add(val)
    return used


def _discovery_candidates(
    hass: HomeAssistant,
    domain: str,
    device_classes: set[str] | None,
    used_key: str,
) -> dict[str, str]:
    """Candidate real entities to wrap, mapped entity_id -> friendly name.

    Includes entities of the given domain whose (registry-overridden) device
    class is in `device_classes` (None matches any), excluding: MoLight's own
    virtual entities, disabled ones, and any already wrapped by an existing
    MoLight entry under `used_key`. Registry entries are the source of truth
    for device_class; entities that only exist as a state (never registered)
    are matched on their attribute.
    """
    registry = er.async_get(hass)
    used = _molight_used_entities(hass, used_key)
    candidates: dict[str, str] = {}
    # Track every registered entity of this domain up front (including
    # MoLight's own virtual entities and disabled ones), so the state-based
    # fallback below can't re-offer something the registry already excludes.
    seen: set[str] = set()
    for ent in registry.entities.values():
        if ent.domain != domain:
            continue
        seen.add(ent.entity_id)
        if ent.platform == DOMAIN or ent.disabled:
            continue
        dc = ent.device_class or ent.original_device_class
        if (
            device_classes is None or dc in device_classes
        ) and ent.entity_id not in used:
            state = hass.states.get(ent.entity_id)
            candidates[ent.entity_id] = (
                (state.name if state else None)
                or ent.name
                or ent.original_name
                or ent.entity_id
            )
    for state in hass.states.async_all(domain):
        if state.entity_id in seen or state.entity_id in used:
            continue
        if (
            device_classes is None
            or state.attributes.get("device_class") in device_classes
        ):
            candidates[state.entity_id] = state.name
    if domain == "light":
        for entity_id in _groups_with_virtual_lights(hass, list(candidates)):
            del candidates[entity_id]
        owners = _light_owners(hass)
        for entity_id in list(candidates):
            if _shared_lights(hass, [entity_id], owners=owners):
                del candidates[entity_id]
    return candidates


def _filter_discovery_candidates(
    hass: HomeAssistant,
    candidates: dict[str, str],
    areas: list[str],
    labels: list[str],
) -> dict[str, str]:
    """Narrow discovery candidates to the given areas and/or labels.

    An empty filter matches everything. With both set, a candidate must match
    one of the areas AND carry one of the labels. Area and labels come from
    the entity's registry entry, falling back to (for areas) or merged with
    (for labels) its device's; entities that only exist as a state can't
    carry either, so any active filter excludes them.
    """
    if not areas and not labels:
        return candidates
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    filtered: dict[str, str] = {}
    for entity_id, name in candidates.items():
        ent = registry.async_get(entity_id)
        if ent is None:
            continue
        device = devices.async_get(ent.device_id) if ent.device_id else None
        if areas:
            area = ent.area_id or (device.area_id if device else None)
            if area not in areas:
                continue
        if labels:
            ent_labels = set(ent.labels) | (set(device.labels) if device else set())
            if not ent_labels.intersection(labels):
                continue
        filtered[entity_id] = name
    return filtered


def _occupancy_entry_settings(entity_id: str, name: str) -> dict[str, Any]:
    return {
        CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
        CONF_NAME: name,
        CONF_OCCUPANCY_SOURCE: entity_id,
        CONF_OCCUPANCY_TIMEOUT: DEFAULT_OCCUPANCY_TIMEOUT,
        CONF_FALSE_DETECTION_GRACE: DEFAULT_FALSE_DETECTION_GRACE,
        CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT: DEFAULT_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    }


def _illuminance_entry_settings(entity_id: str, name: str) -> dict[str, Any]:
    return {
        CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE,
        CONF_NAME: name,
        CONF_ILLUMINANCE_SOURCE: entity_id,
        CONF_ILLUMINANCE_THRESHOLD: DEFAULT_ILLUMINANCE_THRESHOLD,
        CONF_ILLUMINANCE_HYSTERESIS: DEFAULT_ILLUMINANCE_HYSTERESIS,
    }


# What a new light's form starts from: the timeout is only suggested, so
# clearing it saves a blank one.
_NEW_LIGHT_PREFILL = {CONF_TURN_OFF_TIMEOUT: DEFAULT_TURN_OFF_TIMEOUT}


def _light_entry_settings(entity_id: str, name: str) -> dict[str, Any]:
    # Wraps a single real light with defaults; the discovery defaults step
    # layers the chosen sensors and settings on top.
    return {
        CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
        CONF_NAME: name,
        CONF_LIGHTS: [entity_id],
        CONF_TURN_OFF_TIMEOUT: DEFAULT_TURN_OFF_TIMEOUT,
        CONF_FALSE_OFF_DELAY: DEFAULT_FALSE_OFF_DELAY,
        CONF_OCCUPANCY_TURN_ON: DEFAULT_OCCUPANCY_TURN_ON,
        CONF_ILLUMINANCE_MODE: DEFAULT_ILLUMINANCE_MODE,
        CONF_SCHEDULE_MODE: DEFAULT_SCHEDULE_MODE,
        CONF_DOOR_MODE: DEFAULT_DOOR_MODE,
    }


def _light_members_create_cycle(
    hass: HomeAssistant,
    edited_entry: config_entries.ConfigEntry,
    members: list[str],
) -> bool:
    """Return True when the proposed members lead back to the edited light."""
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    own = {e for e, entry in lights.items() if entry.entry_id == edited_entry.entry_id}
    return not own.isdisjoint(_light_descendants(hass, members, lights))


def _all_light_ids(hass: HomeAssistant) -> set[str]:
    """Every light entity ID with a state or a registry entry."""
    return set(hass.states.async_entity_ids("light")).union(
        e.entity_id for e in er.async_get(hass).entities.values() if e.domain == "light"
    )


def _light_member_cycle_candidates(
    hass: HomeAssistant, edited_entry: config_entries.ConfigEntry
) -> list[str]:
    """Light entity IDs that would make the edited light a member of itself."""
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    own = {e for e, entry in lights.items() if entry.entry_id == edited_entry.entry_id}
    return sorted(
        entity_id
        for entity_id in _all_light_ids(hass)
        if not own.isdisjoint(_light_descendants(hass, [entity_id], lights))
    )


def _shared_light_candidates(
    hass: HomeAssistant, edited_entry: config_entries.ConfigEntry | None = None
) -> list[str]:
    """Light entity IDs that would add a light that another virtual light controls."""
    own = edited_entry.entry_id if edited_entry is not None else None
    owners = _light_owners(hass, own_entry_id=own)
    return sorted(
        entity_id
        for entity_id in _all_light_ids(hass)
        if _shared_lights(hass, [entity_id], owners=owners)
    )


def _groups_with_virtual_lights(
    hass: HomeAssistant, members: Sequence[str]
) -> list[str]:
    """Light groups among the members that contain a virtual light.

    Through a group, the virtual light's own timer and sensors would pass for
    a physical change, so its lights are listed directly instead.
    """
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    return [
        member
        for member in members
        if member not in lights
        and any(
            light in lights
            for light in _light_descendants(hass, [member], lights) - {member}
        )
    ]


def _overlapping_picks(
    hass: HomeAssistant, picks: Sequence[str]
) -> tuple[str, str] | None:
    """Two picks that would each control one light, as separate virtual lights."""
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    owners: dict[str, str] = {}
    for pick in picks:
        controlled = _lights_controlled(hass, [pick], lights)
        for light in controlled:
            if (other := owners.get(light)) is not None:
                return other, pick
        owners.update(dict.fromkeys(controlled, pick))
    return None


def _reserved_by_discovery(hass: HomeAssistant, members: Sequence[str]) -> bool:
    """Whether a discovery that is creating its entries has one of these lights."""
    reserved = hass.data.get(DATA_DISCOVERY_RESERVED, set())
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    return not reserved.isdisjoint(_lights_controlled(hass, members, lights))


def _disjoint_picks(hass: HomeAssistant, candidates: Sequence[str]) -> list[str]:
    """Candidates to preselect: lights first, then groups that overlap none of them."""
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    controlled = {c: _lights_controlled(hass, [c], lights) for c in candidates}
    picks: set[str] = set()
    taken: set[str] = set()
    for candidate in sorted(candidates, key=lambda c: len(controlled[c])):
        if taken.isdisjoint(controlled[candidate]):
            picks.add(candidate)
            taken |= controlled[candidate]
    return [c for c in candidates if c in picks]


def _member_picker_exclusions(
    hass: HomeAssistant, edited_entry: config_entries.ConfigEntry | None = None
) -> list[str]:
    """Lights that a member picker hides: shared ones and groups with virtual lights."""
    return sorted(
        {
            *_shared_light_candidates(hass, edited_entry),
            *_groups_with_virtual_lights(hass, sorted(_all_light_ids(hass))),
        }
    )


def _new_light_in_members(
    hass: HomeAssistant, entity_id: str, members: Sequence[str]
) -> bool:
    """Return True when a light group among the members already names the new light."""
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    under = [m for member in members for m in _light_member_ids(hass, member, lights)]
    return entity_id in _light_descendants(hass, under, lights)


def _new_wrapped_lights(
    hass: HomeAssistant, members: Sequence[str], known: Sequence[str]
) -> list[str]:
    """Virtual lights among the members that are not already known."""
    lights = _virtual_light_entries(hass, _VIRTUAL_LIGHT_TYPES)
    known = current_references(hass, {CONF_LIGHTS: list(known)})[0][CONF_LIGHTS]
    return [m for m in members if m in lights and m not in known]


def _entity_label(hass: HomeAssistant, entity_id: str) -> str:
    """Friendly name of an entity, falling back to its entity_id."""
    state = hass.states.get(entity_id)
    return state.name if state and state.name else entity_id


def _show_wrapped_lights(
    flow: config_entries.ConfigFlow | config_entries.OptionsFlow, lights: list[str]
) -> config_entries.FlowResult:
    """Show the step that names the virtual lights that a light is about to wrap."""
    return flow.async_show_form(
        step_id="confirm_wrapped_lights",
        data_schema=vol.Schema({}),
        description_placeholders={
            "lights": ", ".join(_entity_label(flow.hass, e) for e in lights)
        },
    )


def _show_light_selection(
    flow: config_entries.ConfigFlow | config_entries.OptionsFlow,
    select_entities: list[str],
    previous: dict[str, Any],
    user_input: dict[str, Any] | None,
    errors: dict[str, str],
) -> config_entries.FlowResult:
    """Show the turn-on selection step: the input, else the values it had before."""
    suggested = {CONF_TURN_ON_SELECTION_ENTITIES: select_entities}
    _carry_turn_on_selection(suggested, previous)
    schema = vol.Schema(_turn_on_selection_fields(flow.hass, select_entities))
    return flow.async_show_form(
        step_id="light_selection",
        data_schema=flow.add_suggested_values_to_schema(
            schema, user_input if user_input is not None else suggested
        ),
        errors=errors,
        description_placeholders={"entity_id": ", ".join(select_entities)},
    )


def _own_entity_ids(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> list[str]:
    """Entity IDs registered by an entry, such as a light and its Auto-off switch."""
    registry = er.async_get(hass)
    return sorted(
        ent.entity_id
        for ent in er.async_entries_for_config_entry(registry, entry.entry_id)
    )


def _picker_exclusions(
    exclusions: Sequence[str], stored: Sequence[str] | None
) -> list[str]:
    """Exclusions for a picker, less the values already stored.

    An excluded value that the selector still receives fails schema validation
    before the submit check can name the problem, so a stored one stays
    selectable and the check reports it in a friendly error.
    """
    return [entity_id for entity_id in exclusions if entity_id not in (stored or ())]


def _keep_on_picker_exclusions(
    hass: HomeAssistant, own_entities: Sequence[str], members: Sequence[str]
) -> list[str]:
    """Entities that would hold the light whenever it is lit."""
    candidates = _all_light_ids(hass).union(hass.states.async_entity_ids("group"))
    return sorted(
        _lights_lit_with(hass, own_entities, members, candidates).union(own_entities)
    )


def _validate_keep_on_entities(
    hass: HomeAssistant,
    settings: dict[str, Any],
    own_entities: Sequence[str],
    members: Sequence[str],
) -> dict[str, str]:
    """Reject keep-on entities that are on whenever the light is, or never on."""
    if _kept_on_by_itself(hass, settings, own_entities, members):
        return {"base": "keep_on_entity_own"}
    if any(
        split_entity_id(e)[0] not in _KEEP_ON_ENTITY_DOMAINS
        for e in settings.get(CONF_KEEP_ON_ENTITIES) or []
    ):
        return {"base": "keep_on_entity_never_on"}
    return {}


def _kept_on_by_itself(
    hass: HomeAssistant,
    settings: dict[str, Any],
    own_entities: Sequence[str],
    members: Sequence[str],
) -> bool:
    """Return True when a keep-on entity is on whenever the light is."""
    keep_on_entities = settings.get(CONF_KEEP_ON_ENTITIES) or []
    return (
        not _lights_lit_with(hass, own_entities, members, keep_on_entities)
        .union(own_entities)
        .isdisjoint(keep_on_entities)
    )


def _validate_offered_presets(
    hass: HomeAssistant,
    data: dict[str, Any],
    own_entities: Sequence[str],
    members: Sequence[str],
    placeholders: dict[str, str],
) -> dict[str, str]:
    """Reject a preset whose keep-on entities are on whenever this light is.

    The preset's name goes into placeholders.
    """
    for preset in existing_presets(hass, data):
        cfg = _entry_settings(preset)
        settings_sets = [cfg.get(key) or {} for key in _SCHEDULED_LIGHT_SETTINGS_SETS]
        if any(
            _kept_on_by_itself(hass, settings, own_entities, members)
            for settings in (cfg, *settings_sets)
        ):
            placeholders["preset"] = cfg[CONF_NAME]
            return {CONF_SETTINGS_PRESETS: "preset_keep_on_entity_own"}
    return {}


def _validate_preset_keep_on_entities(
    hass: HomeAssistant,
    settings: dict[str, Any],
    preset: config_entries.ConfigEntry | None,
    placeholders: dict[str, str],
) -> dict[str, str]:
    """Check a preset's keep-on entities against every light that offers it.

    The light's name goes into placeholders.
    """
    for light in lights_offering(hass, preset) if preset else ():
        cfg = _entry_settings(light)
        if _kept_on_by_itself(
            hass, settings, _own_entity_ids(hass, light), cfg.get(CONF_LIGHTS, [])
        ):
            placeholders["light"] = cfg[CONF_NAME]
            return {"base": "keep_on_entity_light"}
    return _validate_keep_on_entities(hass, settings, (), ())


def _conversion_eligible(cfg: dict[str, Any], *, to_scheduled: bool) -> bool:
    """Return True when a light's entry settings may convert in the given direction.

    Schedule-gated → scheduled needs a regular Virtual Light with a schedule in any gate
    mode; scheduled → schedule-gated needs a Virtual Scheduled Light with a schedule.
    """
    if not cfg.get(CONF_SCHEDULE_SENSOR):
        return False
    if to_scheduled:
        return cfg.get(CONF_ENTITY_TYPE) == ENTITY_TYPE_LIGHT and cfg.get(
            CONF_SCHEDULE_MODE, DEFAULT_SCHEDULE_MODE
        ) in (
            SCHEDULE_MODE_GATE_TURN_OFF,
            SCHEDULE_MODE_GATE_SWITCH,
            SCHEDULE_MODE_GATE_KEEP,
        )
    return cfg.get(CONF_ENTITY_TYPE) == ENTITY_TYPE_SCHEDULED_LIGHT


_SCHEDULED_LIGHT_SETTINGS_SETS = (
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_INSIDE_SCHEDULE_SETTINGS,
)
# Keys that live at the top level of a light entry (identity, members, the
# schedule with its schedule mode or At schedule end, the two settings sets, the
# presets) rather than inside one; conversion strips them when lifting a settings
# mapping into a settings set and when flattening one back out.
_LIGHT_ENTRY_KEYS = frozenset(
    {
        CONF_ENTITY_TYPE,
        CONF_ENTITY_ID,
        CONF_NAME,
        CONF_LIGHTS,
        CONF_SCHEDULE_SENSOR,
        CONF_SCHEDULE_MODE,
        CONF_MATCH_SCHEDULE_AFTER_RESTART,
        CONF_SCHEDULE_END_ACTION,
        *_SCHEDULED_LIGHT_SETTINGS_SETS,
        *SETTINGS_PRESET_KEYS,
    }
)


def _stored_presets(cfg: dict[str, Any]) -> dict[str, Any]:
    """Return the presets a light's settings offer, and the one chosen."""
    return {key: cfg[key] for key in SETTINGS_PRESET_KEYS if key in cfg}


_SCHEDULED_LIGHT_STEP_IDS = {
    CONF_OUTSIDE_SCHEDULE_SETTINGS: "scheduled_light_outside",
    CONF_INSIDE_SCHEDULE_SETTINGS: "scheduled_light_inside",
}


class _ScheduledLightSettingsSteps:
    """The Virtual Scheduled Light's outside/inside settings forms.

    Shared by the config and options flows, which differ only in the shared
    first form and in how the flow ends. Each settings set gets the regular Virtual
    Light settings form (minus the schedule fields) and, when it picks a
    turn-on selection entity, the same turn-on selection step.

    Subclasses provide `_scheduled_light_defaults(settings_set)` (what its form
    starts from before anything has been entered for it) and an async
    `_finish_scheduled_light()`.
    """

    hass: HomeAssistant
    # Set by both subclasses' shared first form, before either settings set's form runs.
    _scheduled_light_shared: dict[str, Any] | None

    def _init_scheduled_light_steps(self) -> None:
        """Reset the settings set stash and the one pending its selection step."""
        self._scheduled_light_settings: dict[str, dict[str, Any] | None] = (
            dict.fromkeys(_SCHEDULED_LIGHT_SETTINGS_SETS)
        )
        self._scheduled_light_pending_settings_set: str | None = None

    def _scheduled_light_defaults(self, settings_set: str) -> dict[str, Any] | None:
        """Return what a settings set's form starts from before anything was entered."""
        raise NotImplementedError

    def _keep_on_exclusions(self) -> list[str]:
        """Entities the light itself provides, which can't keep it on."""
        return []

    def _settings_set_step_id(self, settings_set: str) -> str:
        """Return the step ID of a settings set's form."""
        return _SCHEDULED_LIGHT_STEP_IDS[settings_set]

    def _settings_set_errors(
        self, settings: dict[str, Any], placeholders: dict[str, str]
    ) -> dict[str, str]:
        """Check one settings set against the light's members and own entities."""
        members = (self._scheduled_light_shared or {}).get(CONF_LIGHTS, [])
        return {
            **_validate_light_settings(self.hass, settings, members),
            **_validate_keep_on_entities(
                self.hass, settings, self._keep_on_exclusions(), members
            ),
        }

    async def _finish_scheduled_light(self) -> config_entries.FlowResult:
        """Complete the flow once both settings sets are stored."""
        raise NotImplementedError

    def _scheduled_light_previous(self, settings_set: str) -> dict[str, Any] | None:
        """Return a settings set so far: its stash, else its defaults."""
        return self._scheduled_light_settings[
            settings_set
        ] or self._scheduled_light_defaults(settings_set)

    async def _scheduled_light_next(
        self, settings_set: str
    ) -> config_entries.FlowResult:
        """Move on once a settings set is complete: outside → inside form → finish."""
        if settings_set == CONF_OUTSIDE_SCHEDULE_SETTINGS:
            return await self.async_step_scheduled_light_inside()
        return await self._finish_scheduled_light()

    async def _scheduled_light_settings_step(
        self, settings_set: str, user_input: dict[str, Any] | None
    ) -> config_entries.FlowResult:
        """Show or process one settings set's form."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        previous = self._scheduled_light_previous(settings_set)
        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_light(user_input))
            errors = self._settings_set_errors(flat, placeholders)
            if not errors:
                errors = await _validate_triggers(self.hass, flat, placeholders)
            if not errors:
                _carry_turn_on_selection(flat, previous)
                if flat.get(CONF_TURN_ON_SELECTION_ENTITIES):
                    self._scheduled_light_settings[settings_set] = (
                        _clean_optional_values(flat)
                    )
                    self._scheduled_light_pending_settings_set = settings_set
                    return await self.async_step_scheduled_light_selection()
                # No select entities: drop any stale option and option source entity.
                _validate_turn_on_selection(self.hass, flat)
                self._scheduled_light_settings[settings_set] = _clean_optional_values(
                    flat
                )
                return await self._scheduled_light_next(settings_set)
        return self._show_scheduled_light_settings_set_form(
            settings_set, user_input, errors, placeholders
        )

    def _show_scheduled_light_settings_set_form(
        self,
        settings_set: str,
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
        placeholders: dict[str, str] | None = None,
    ) -> config_entries.FlowResult:
        """Render one settings set's form: the input, else its settings so far."""
        previous = self._scheduled_light_previous(settings_set)
        return self.async_show_form(
            step_id=self._settings_set_step_id(settings_set),
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    _light_setting_fields(
                        self.hass,
                        with_schedule=False,
                        with_standby=settings_set == CONF_INSIDE_SCHEDULE_SETTINGS,
                        keep_on_exclusions=_picker_exclusions(
                            _keep_on_picker_exclusions(
                                self.hass,
                                self._keep_on_exclusions(),
                                (self._scheduled_light_shared or {}).get(
                                    CONF_LIGHTS, []
                                ),
                            ),
                            (previous or {}).get(CONF_KEEP_ON_ENTITIES),
                        ),
                    )
                ),
                user_input or _nest_light(previous or _NEW_LIGHT_PREFILL),
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_scheduled_light_outside(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the settings used while the schedule is off."""
        return await self._scheduled_light_settings_step(
            CONF_OUTSIDE_SCHEDULE_SETTINGS, user_input
        )

    async def async_step_scheduled_light_inside(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the settings used while the schedule is on."""
        return await self._scheduled_light_settings_step(
            CONF_INSIDE_SCHEDULE_SETTINGS, user_input
        )

    async def async_step_scheduled_light_selection(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose the turn-on selection values for the pending settings set."""
        settings_set = self._scheduled_light_pending_settings_set
        flat = dict(self._scheduled_light_settings[settings_set])
        errors: dict[str, str] = {}
        if user_input is not None:
            # This step owns both selection fields; an absent option source
            # entity means the user cleared it, so it must not survive the update.
            flat.pop(CONF_TURN_ON_SELECTION_SOURCE_ENTITY, None)
            flat.update(user_input)
            flat = _current_entity_ids(self.hass, flat)
            errors = _validate_turn_on_selection(self.hass, flat)
            if not errors:
                self._scheduled_light_settings[settings_set] = _clean_optional_values(
                    flat
                )
                return await self._scheduled_light_next(settings_set)

        select_entities = flat[CONF_TURN_ON_SELECTION_ENTITIES]
        suggested = {
            key: flat[key]
            for key in (
                CONF_TURN_ON_SELECTION_OPTION,
                CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
            )
            if key in flat
        }
        return self.async_show_form(
            step_id="scheduled_light_selection",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(_turn_on_selection_fields(self.hass, select_entities)),
                user_input or suggested,
            ),
            errors=errors,
            description_placeholders={"entity_id": ", ".join(select_entities)},
        )


# Copying a light's settings into a preset leaves these out.
_NOT_IN_PRESETS = LOOK_KEYS.union(
    (CONF_ENTITY_TYPE, CONF_ENTITY_ID, CONF_NAME, CONF_LIGHTS), SETTINGS_PRESET_KEYS
)
_PRESET_STEP_IDS = {
    CONF_OUTSIDE_SCHEDULE_SETTINGS: "preset_outside",
    CONF_INSIDE_SCHEDULE_SETTINGS: "preset_inside",
}


def _settings_for_preset(cfg: dict[str, Any]) -> dict[str, Any]:
    """Return a light's own settings for a preset to start from, without the look."""
    settings = {k: v for k, v in cfg.items() if k not in _NOT_IN_PRESETS}
    if cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT:
        return {**_NEW_LIGHT_PREFILL, **settings}
    for settings_set in _SCHEDULED_LIGHT_SETTINGS_SETS:
        settings[settings_set] = {
            **_NEW_LIGHT_PREFILL,
            **{
                key: value
                for key, value in cfg.get(settings_set, {}).items()
                if key not in LOOK_KEYS
            },
        }
    return settings


class _LightPresetSteps(_ScheduledLightSettingsSteps):
    """The Virtual Light Preset's forms, shared by the config and options flows.

    They are those of the kind of light that the preset describes, without its
    lights and entity ID. Their step IDs are their own because some of the texts
    differ: a blank look means the light's own. The turn-on selection step is the
    light's. All of it applies only once `_preset_type` is set.

    Subclasses provide `_save_preset(settings)`.
    """

    _preset_type: str | None = None
    # None for a new preset.
    _preset_entry: config_entries.ConfigEntry | None = None
    # What the forms start from: the preset's settings, or those of a light.
    _preset_start: dict[str, Any]
    _light_pending: dict[str, Any] | None
    _light_selection_values: dict[str, Any]

    def _save_preset(self, settings: dict[str, Any]) -> config_entries.FlowResult:
        """Complete the flow with the preset's settings."""
        raise NotImplementedError

    def _settings_set_step_id(self, settings_set: str) -> str:
        if self._preset_type is None:
            return super()._settings_set_step_id(settings_set)
        return _PRESET_STEP_IDS[settings_set]

    def _settings_set_errors(
        self, settings: dict[str, Any], placeholders: dict[str, str]
    ) -> dict[str, str]:
        if self._preset_type is None:
            return super()._settings_set_errors(settings, placeholders)
        return {
            **_validate_light_settings(self.hass, settings, None),
            **_validate_preset_keep_on_entities(
                self.hass, settings, self._preset_entry, placeholders
            ),
        }

    def _scheduled_light_previous(self, settings_set: str) -> dict[str, Any] | None:
        if self._preset_type is None or settings_set not in self._preset_start:
            return super()._scheduled_light_previous(settings_set)
        return (
            self._scheduled_light_settings[settings_set]
            or self._preset_start[settings_set]
        )

    async def _scheduled_light_next(
        self, settings_set: str
    ) -> config_entries.FlowResult:
        if self._preset_type is None or settings_set == CONF_OUTSIDE_SCHEDULE_SETTINGS:
            return await super()._scheduled_light_next(settings_set)
        return self._finish_preset(
            {**self._scheduled_light_shared, **self._scheduled_light_settings}
        )

    async def _preset_first_form(self) -> config_entries.FlowResult:
        if self._preset_type == ENTITY_TYPE_SCHEDULED_LIGHT:
            return await self.async_step_preset_scheduled_light()
        return await self.async_step_preset_light()

    async def async_step_preset_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a preset for a regular Virtual Light."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_light(user_input))
            errors = self._settings_set_errors(flat, placeholders)
            errors.update(_validate_match_schedule_after_restart(flat))
            errors.update(_validate_preset_name(self.hass, flat, self._preset_entry))
            if not _schedule_sensor_is_allowed(
                self.hass,
                flat.get(CONF_SCHEDULE_SENSOR),
                legacy_entity=self._preset_start.get(CONF_SCHEDULE_SENSOR),
            ):
                errors["base"] = "schedule_sensor_not_schedule"
            if not errors:
                errors = await _validate_triggers(self.hass, flat, placeholders)
            if not errors:
                if flat.get(CONF_TURN_ON_SELECTION_ENTITIES):
                    self._light_pending = {"flat": flat}
                    return await self.async_step_light_selection()
                _validate_turn_on_selection(self.hass, flat)
                return self._finish_preset(_clean_optional_values(flat))
        return self._show_preset_light_form(user_input, errors, placeholders)

    def _show_preset_light_form(
        self,
        values: dict[str, Any] | None,
        errors: dict[str, str],
        placeholders: dict[str, str],
    ) -> config_entries.FlowResult:
        """Render a regular preset's form: the input, else what it starts from."""
        start = self._preset_start
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                **_light_setting_fields(
                    self.hass, legacy_schedule=start.get(CONF_SCHEDULE_SENSOR)
                ),
            }
        )
        return self.async_show_form(
            step_id="preset_light",
            data_schema=self.add_suggested_values_to_schema(
                schema, values or _nest_light(start or _NEW_LIGHT_PREFILL)
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def _preset_light_selection(
        self, user_input: dict[str, Any] | None
    ) -> config_entries.FlowResult:
        """Choose the turn-on selection values of a preset for a regular light."""
        flat = dict(self._light_pending["flat"])
        errors: dict[str, str] = {}
        if user_input is not None:
            flat.update(user_input)
            flat = _current_entity_ids(self.hass, flat)
            errors = _validate_turn_on_selection(self.hass, flat)
            if not errors:
                self._light_selection_values = flat
                return self._finish_preset(_clean_optional_values(flat))
        return _show_light_selection(
            self,
            flat[CONF_TURN_ON_SELECTION_ENTITIES],
            self._light_selection_values,
            user_input,
            errors,
        )

    async def async_step_preset_scheduled_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose the name and schedule of a preset for a Virtual Scheduled Light."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _current_entity_ids(self.hass, user_input)
            errors = _validate_preset_name(self.hass, user_input, self._preset_entry)
            if not _schedule_sensor_is_allowed(
                self.hass,
                user_input[CONF_SCHEDULE_SENSOR],
                legacy_entity=self._preset_start.get(CONF_SCHEDULE_SENSOR),
            ):
                errors[CONF_SCHEDULE_SENSOR] = "schedule_sensor_not_schedule"
            if not errors:
                self._scheduled_light_shared = user_input
                return await self.async_step_preset_outside()
        return self._show_preset_scheduled_light_form(user_input, errors)

    def _show_preset_scheduled_light_form(
        self, values: dict[str, Any] | None, errors: dict[str, str]
    ) -> config_entries.FlowResult:
        """Render a scheduled preset's first form: the input, else its start."""
        start = self._preset_start
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_SCHEDULE_SENSOR): _schedule_sensor_selector(
                    self.hass, legacy_entity=start.get(CONF_SCHEDULE_SENSOR)
                ),
                vol.Required(
                    CONF_SCHEDULE_END_ACTION, default=DEFAULT_SCHEDULE_END_ACTION
                ): _schedule_end_action_selector(),
            }
        )
        return self.async_show_form(
            step_id="preset_scheduled_light",
            data_schema=self.add_suggested_values_to_schema(schema, values or start),
            errors=errors,
        )

    async def async_step_preset_outside(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the preset's settings for while the schedule is off."""
        return await self.async_step_scheduled_light_outside(user_input)

    async def async_step_preset_inside(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the preset's settings for while the schedule is on."""
        return await self.async_step_scheduled_light_inside(user_input)

    def _finish_preset(self, data: dict[str, Any]) -> config_entries.FlowResult:
        """Check the preset as things are now, and save it.

        While its forms were open, another preset may have taken the name, a light
        may have started offering this one, and a sensor may have changed.
        """
        data, removed = current_references(self.hass, data)
        scheduled = self._preset_type == ENTITY_TYPE_SCHEDULED_LIGHT
        placeholders: dict[str, str] = {}
        for settings_set in _SCHEDULED_LIGHT_SETTINGS_SETS if scheduled else ():
            if current_references(self.hass, data[settings_set])[1]:
                errors = {"base": "reference_removed"}
            else:
                errors = self._settings_set_errors(data[settings_set], placeholders)
            if errors:
                return self._show_scheduled_light_settings_set_form(
                    settings_set, None, errors, placeholders
                )
        errors = {"base": "reference_removed"} if removed else {}
        if not errors and not scheduled:
            errors = self._settings_set_errors(data, placeholders)
        if not errors:
            errors = _validate_preset_name(self.hass, data, self._preset_entry)
        if not errors:
            return self._save_preset(data)
        if scheduled:
            return self._show_preset_scheduled_light_form(data, errors)
        return self._show_preset_light_form(_nest_light(data), errors, placeholders)


class MoLightConfigFlow(_LightPresetSteps, config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MoLight."""

    VERSION = CONFIG_ENTRY_VERSION
    MINOR_VERSION = CONFIG_ENTRY_MINOR_VERSION

    def __init__(self) -> None:
        """Initialize the config flow's cross-step stash."""
        self._entity_type: str | None = None
        # Set when a create step is re-entered from the Entity ID
        # already exists step's "change" option, so the form comes back
        # prefilled.
        self._prefill: dict[str, Any] | None = None
        # Stashed entry settings while the Entity ID already exists step is
        # shown.
        self._pending: dict[str, Any] | None = None
        # Stashed create while the wrapped-lights step is shown, and the
        # wrapped lights it has already named.
        self._wrapped_pending: dict[str, Any] | None = None
        self._wrapped_confirmed: list[str] = []
        # Stashed Virtual Light form while its turn-on selection step is
        # shown. Selection values are kept separately so a trip through the
        # Entity ID already exists step can prefill them again.
        self._light_pending: dict[str, Any] | None = None
        self._light_selection_values: dict[str, Any] = {}
        # Cross-step state for the Virtual Scheduled Light's shared form; the
        # settings set stash lives in _ScheduledLightSettingsSteps.
        self._scheduled_light_shared: dict[str, Any] | None = None
        self._scheduled_light_shared_input: dict[str, Any] | None = None
        self._init_scheduled_light_steps()
        self._preset_start = {}
        self._schedule_definition = SCHEDULE_DEFINITION_TIME
        # Stashed sensor/role/mode between the two sensor assignment steps.
        self._assign: dict[str, Any] = {}
        # Direction and selected entry ids awaiting a bulk-conversion review.
        self._conversion: dict[str, Any] = {}
        # Stashed discovery state across the three discovery steps: the
        # filter step sets the (narrowed) candidate map and the Pre-select all
        # matches field, the select step adds the selection and affixes, and
        # the "adjust defaults" step consumes it all in _finish_discovery.
        self._discovery: dict[str, Any] = {}

    @staticmethod
    def async_get_options_flow(
        entry: config_entries.ConfigEntry,
    ) -> MoLightOptionsFlow:
        """Create the options flow for an existing entry."""
        return MoLightOptionsFlow(entry)

    def _create_step(self, entity_type: str) -> _StepHandler:
        """Map an entity type to its create step handler."""
        return {
            ENTITY_TYPE_OCCUPANCY: self.async_step_occupancy,
            ENTITY_TYPE_COMBINED_OCCUPANCY: self.async_step_combined_occupancy,
            ENTITY_TYPE_ILLUMINANCE: self.async_step_illuminance,
            ENTITY_TYPE_SCHEDULE: self.async_step_schedule,
            ENTITY_TYPE_COMBINED_SCHEDULE: self.async_step_combined_schedule,
            ENTITY_TYPE_LIGHT: self.async_step_light,
            ENTITY_TYPE_SCHEDULED_LIGHT: self.async_step_scheduled_light,
            ENTITY_TYPE_LIGHT_PRESET: self.async_step_light_preset,
            ENTITY_TYPE_REMOTE: self.async_step_remote,
        }[entity_type]

    # ------------------------------------------------------------------
    # Optional explicit entity_id (create steps)
    # ------------------------------------------------------------------

    def _entity_id_taken(self, entity_id: str) -> bool:
        """Return True if entity_id is already registered or has a live state."""
        return (
            er.async_get(self.hass).async_get(entity_id) is not None
            or self.hass.states.get(entity_id) is not None
        )

    def _available_entity_id(self, entity_id: str, taken: Iterable[str] = ()) -> str:
        """Return entity_id, or the suffixed one Home Assistant gives a new entity."""
        taken = set(taken)
        available, tries = entity_id, 1
        while available in taken or self._entity_id_taken(available):
            tries += 1
            available = f"{entity_id}_{tries}"
        return available

    def _new_entity_id(
        self, name: str, flat: dict[str, Any], entity_id_format: str
    ) -> str | None:
        """Return the entity ID a new entity will get.

        None for an unusable entity_id.
        """
        _, errors, _, candidate = self._resolve_entity_id(name, flat, entity_id_format)
        return None if errors else self._available_entity_id(candidate)

    def _new_light_ids(self, flat: dict[str, Any]) -> list[str]:
        """Return the new light's own entity ID, which no keep-on entity may include."""
        name = flat.get(CONF_NAME)
        entity_id = name and self._new_entity_id(name, flat, LIGHT_ENTITY_ID_FORMAT)
        return [entity_id] if entity_id else []

    def _resolve_entity_id(
        self, name: str, user_input: dict[str, Any], entity_id_format: str
    ) -> tuple[str | None, dict[str, str], bool, str]:
        """Resolve the optional entity_id field of a create step.

        Returns (object_id, errors, needs_confirm, candidate):
          object_id:      slug to store in CONF_ENTITY_ID, or None to derive it
          errors:         {"base": "entity_id_conflict"} on an explicit clash,
                          {"base": "entity_id_invalid"} on an explicit entity ID with
                          no usable characters (base, not field: the entity_id
                          field sits inside a collapsed section where a field
                          error can't anchor); the caller re-shows the form
          needs_confirm:  True when blank and the name-derived entity ID already
                          exists (divert to the Entity ID already exists step)
          candidate:      the would-be entity_id, for the Entity ID already
                          exists step
        """
        explicit = (user_input.get(CONF_ENTITY_ID) or "").strip()
        if explicit:
            # Tolerate a typed domain prefix (e.g. "light.kitchen").
            obj = slugify(explicit.split(".")[-1])
            # Garbage slugifies to "" ("light.") or to slugify's "unknown"
            # substitute ("!!!"): erroring beats silently dropping the input
            # or creating <domain>.unknown. Typing "unknown" itself stands.
            if not obj or (obj == "unknown" and "unknown" not in explicit.lower()):
                return None, {"base": "entity_id_invalid"}, False, explicit
            candidate = entity_id_format.format(obj)
            if self._entity_id_taken(candidate):
                return None, {"base": "entity_id_conflict"}, False, candidate
            return obj, {}, False, candidate
        candidate = entity_id_format.format(slugify(name))
        if self._entity_id_taken(candidate):
            return None, {}, True, candidate
        return None, {}, False, candidate

    def _new_sensor_in_inputs(
        self, name: str, flat: dict[str, Any], inputs: list[str]
    ) -> bool:
        """Whether a group under these inputs already names the new entity ID."""
        entity_id = self._new_entity_id(name, flat, BINARY_SENSOR_ENTITY_ID_FORMAT)
        return entity_id is not None and _sensors_depend_on(
            self.hass, inputs, [entity_id]
        )

    def _new_light_errors(self, flat: dict[str, Any]) -> dict[str, str]:
        """Check a new light's entity ID, and that no member group already names it."""
        _, errors, _, candidate = self._resolve_entity_id(
            flat[CONF_NAME], flat, LIGHT_ENTITY_ID_FORMAT
        )
        if not errors and _new_light_in_members(
            self.hass, self._available_entity_id(candidate), flat[CONF_LIGHTS]
        ):
            return {CONF_LIGHTS: "light_member_cycle"}
        if not errors and (
            _shared_lights(self.hass, flat[CONF_LIGHTS])
            or _reserved_by_discovery(self.hass, flat[CONF_LIGHTS])
        ):
            return {CONF_LIGHTS: "light_shared"}
        if not errors and _groups_with_virtual_lights(self.hass, flat[CONF_LIGHTS]):
            return {CONF_LIGHTS: "light_group_virtual"}
        return errors

    async def _resolve_and_create(
        self,
        *,
        entity_type: str,
        name: str,
        data: dict[str, Any],
        prefill: dict[str, Any],
        entity_id_format: str,
    ) -> tuple[config_entries.FlowResult | None, dict[str, str]]:
        """Finalize a create step: create the entry, or divert to confirm.

        `data` is the flat entry settings (sections already flattened);
        `prefill` is the raw, still-nested form input, stashed so the
        "go back and change" path can re-show the form as submitted.
        Returns (result, errors). When errors is non-empty the caller re-shows
        its form; otherwise result is the FlowResult to return.
        """
        data, removed = current_references(self.hass, data)
        if removed:
            return None, {"base": "reference_removed"}
        obj, errors, needs_confirm, candidate = self._resolve_entity_id(
            name, data, entity_id_format
        )
        if errors:
            return None, errors
        # Another light may have taken a member since the first step checked it.
        if entity_type in _VIRTUAL_LIGHT_TYPES and (
            errors := self._new_light_errors(data)
        ):
            return None, errors
        if entity_type in _VIRTUAL_LIGHT_TYPES and (
            wrapped := _new_wrapped_lights(
                self.hass, data[CONF_LIGHTS], self._wrapped_confirmed
            )
        ):
            self._wrapped_pending = {
                "lights": wrapped,
                "create": {
                    "entity_type": entity_type,
                    "name": name,
                    "data": data,
                    "prefill": prefill,
                    "entity_id_format": entity_id_format,
                },
            }
            return await self.async_step_confirm_wrapped_lights(), {}
        data = {k: v for k, v in data.items() if k != CONF_ENTITY_ID}
        data = _with_existing_presets(self.hass, data)
        if obj:
            data[CONF_ENTITY_ID] = obj
        if needs_confirm:
            self._pending = {
                "entity_type": entity_type,
                "name": name,
                "data": data,
                "user_input": prefill,
                "candidate": candidate,
            }
            return await self.async_step_confirm_entity_id(), {}
        return self.async_create_entry(title=name, data=data), {}

    async def async_step_confirm_entity_id(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Warn that a blank entity_id will collide; let the user choose."""
        return self.async_show_menu(
            step_id="confirm_entity_id",
            menu_options=["entity_id_proceed", "entity_id_change"],
            description_placeholders={"entity_id": self._pending["candidate"]},
        )

    async def async_step_confirm_wrapped_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Point out that wrapped virtual lights keep their own timers."""
        pending = self._wrapped_pending
        if user_input is None:
            return _show_wrapped_lights(self, pending["lights"])
        self._wrapped_confirmed.extend(pending["lights"])
        create = pending["create"]
        if create["entity_type"] == ENTITY_TYPE_SCHEDULED_LIGHT:
            return await self._finish_scheduled_light()
        # An occupancy timeout or a keep-on group may have changed meanwhile.
        data = create["data"]
        placeholders: dict[str, str] = {}
        _, errors = _stale_light_settings(
            self.hass, data, placeholders, self._new_light_ids(data)
        )
        if not errors:
            result, errors = await self._resolve_and_create(**create)
            if result is not None:
                return result
        return self._show_light_form(create["prefill"], errors, placeholders)

    async def async_step_entity_id_proceed(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Create with the name-derived entity ID (Home Assistant appends _2)."""
        pending = self._pending
        data, removed = current_references(self.hass, pending["data"])
        if removed:
            return self.async_abort(
                reason="reference_removed",
                description_placeholders={"entity_id": removed},
            )
        placeholders: dict[str, str] = {}
        settings_set, errors = _stale_light_settings(
            self.hass, data, placeholders, self._new_light_ids(data)
        )
        if settings_set is not None:
            # An occupancy timeout or keep-on group changed while the menu was open.
            return self._show_scheduled_light_settings_set_form(
                settings_set, None, errors
            )
        entity_type = pending["entity_type"]
        if entity_type in _VIRTUAL_LIGHT_TYPES and (
            errors := errors or self._new_light_errors(data)
        ):
            if entity_type == ENTITY_TYPE_SCHEDULED_LIGHT:
                return self._show_scheduled_light_form(
                    pending["user_input"], errors, placeholders
                )
            return self._show_light_form(pending["user_input"], errors, placeholders)
        return self.async_create_entry(
            title=pending["name"], data=_with_existing_presets(self.hass, data)
        )

    async def async_step_entity_id_change(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Go back to the create step, prefilled, to set an entity_id."""
        self._prefill = self._pending["user_input"]
        self._entity_type = self._pending["entity_type"]
        return await self._create_step(self._entity_type)()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Step 1: create or discover entities, assign a sensor, or convert lights."""
        return self.async_show_menu(
            step_id="user",
            menu_options=[
                "create",
                "discover_occupancy",
                "discover_illuminance",
                "discover_light",
                "assign_sensor",
                "convert_lights",
            ],
        )

    async def async_step_create(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose which type of virtual entity to create."""
        if user_input is not None:
            self._entity_type = user_input[CONF_ENTITY_TYPE]
            return await self._create_step(self._entity_type)()

        return self.async_show_form(
            step_id="create",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ENTITY_TYPE): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                ENTITY_TYPE_OCCUPANCY,
                                ENTITY_TYPE_COMBINED_OCCUPANCY,
                                ENTITY_TYPE_ILLUMINANCE,
                                ENTITY_TYPE_SCHEDULE,
                                ENTITY_TYPE_COMBINED_SCHEDULE,
                                ENTITY_TYPE_LIGHT,
                                ENTITY_TYPE_SCHEDULED_LIGHT,
                                ENTITY_TYPE_LIGHT_PRESET,
                                ENTITY_TYPE_REMOTE,
                            ],
                            translation_key=CONF_ENTITY_TYPE,
                        )
                    )
                }
            ),
        )

    # ------------------------------------------------------------------
    # Discovery: bulk-create from scanned real entities
    # ------------------------------------------------------------------

    async def _async_discovery_filter(
        self,
        *,
        step_id: str,
        domain: str,
        device_classes: set[str] | None,
        used_key: str,
        select_step: _StepHandler,
        user_input: dict[str, Any] | None,
    ) -> config_entries.FlowResult:
        """Optionally narrow the discovery candidates before the checklist.

        Areas and labels each match through the entity's own registry
        assignment or its device's; leaving both empty offers every
        candidate. The Pre-select all matches field decides whether the next
        step's checklist starts fully checked (bulk-add) or empty (pick a few).
        """
        candidates = _discovery_candidates(self.hass, domain, device_classes, used_key)
        if not candidates:
            return self.async_abort(reason="no_candidates")

        errors: dict[str, str] = {}
        if user_input is not None:
            filtered = _filter_discovery_candidates(
                self.hass,
                candidates,
                user_input.get(CONF_FILTER_AREAS, []),
                user_input.get(CONF_FILTER_LABELS, []),
            )
            if filtered:
                self._discovery = {
                    "candidates": filtered,
                    "preselect_all": user_input.get(CONF_PRESELECT_ALL, True),
                    "scan": (domain, device_classes, used_key),
                }
                return await select_step()
            errors["base"] = "no_filter_matches"

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Optional(
                            CONF_FILTER_AREAS, default=[]
                        ): selector.AreaSelector(
                            selector.AreaSelectorConfig(multiple=True)
                        ),
                        vol.Optional(
                            CONF_FILTER_LABELS, default=[]
                        ): selector.LabelSelector(
                            selector.LabelSelectorConfig(multiple=True)
                        ),
                        vol.Required(
                            CONF_PRESELECT_ALL, default=True
                        ): selector.BooleanSelector(),
                    }
                ),
                user_input or {},
            ),
            errors=errors,
        )

    async def _async_discovery_select(
        self,
        *,
        step_id: str,
        defaults_step: _StepHandler,
        user_input: dict[str, Any] | None,
    ) -> config_entries.FlowResult:
        """Show a checklist of candidate entities, then adjust their defaults.

        Candidates and the Pre-select all matches field's value were stashed
        by the filter step.
        On submit the selection and affix choices are stashed and the flow
        moves to the type's defaults step, which lets the user edit the
        settings applied to every pick before the bulk-create runs.
        """
        candidates = self._discovery["candidates"]

        is_light = self._discovery["scan"][0] == "light"
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            selected = user_input.get(CONF_SELECTED_ENTITIES, [])
            if is_light and (overlap := _overlapping_picks(self.hass, selected)):
                errors["base"] = "discovery_picks_overlap"
                placeholders = {
                    key: candidates.get(entity_id, entity_id)
                    for key, entity_id in zip(("first", "second"), overlap, strict=True)
                }
            elif not selected:
                errors["base"] = "no_entities_selected"
            else:
                self._discovery.update(
                    {
                        "selected": selected,
                        # Affixes are applied verbatim (no separator inserted)
                        # so the user controls spacing; empty strings leave the
                        # name untouched. The target decides whether the affix
                        # shapes the friendly name or the entity_id only (name
                        # identical to the wrapped entity).
                        "prefix": user_input.get(CONF_AFFIX_PREFIX, ""),
                        "suffix": user_input.get(CONF_AFFIX_SUFFIX, ""),
                        "target": user_input.get(
                            CONF_AFFIX_TARGET, AFFIX_TARGET_ENTITY_ID
                        ),
                    }
                )
                return await defaults_step()

        options = [
            selector.SelectOptionDict(value=eid, label=name)
            for eid, name in sorted(candidates.items(), key=lambda kv: kv[1].lower())
        ]
        if not self._discovery.get("preselect_all", True):
            preselected = []
        elif is_light:
            preselected = _disjoint_picks(self.hass, list(candidates))
        else:
            preselected = list(candidates)
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        # Suggested, not a default, so a full deselection that
                        # omits the field is not refilled with every candidate.
                        vol.Optional(CONF_SELECTED_ENTITIES): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=options,
                                multiple=True,
                                mode=selector.SelectSelectorMode.LIST,
                            )
                        ),
                        vol.Optional(
                            CONF_AFFIX_PREFIX, default=""
                        ): selector.TextSelector(),
                        vol.Optional(
                            CONF_AFFIX_SUFFIX, default=""
                        ): selector.TextSelector(),
                        vol.Required(
                            CONF_AFFIX_TARGET, default=AFFIX_TARGET_ENTITY_ID
                        ): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=AFFIX_TARGETS,
                                translation_key=CONF_AFFIX_TARGET,
                            )
                        ),
                    }
                ),
                user_input or {CONF_SELECTED_ENTITIES: preselected},
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _discovery_light_ids(self) -> list[str]:
        """Return the entity IDs of the selected lights' new regular Virtual Lights."""
        disc = self._discovery
        ids: list[str] = []
        for entity_id in disc.get("selected", []):
            base = disc["candidates"].get(entity_id, entity_id)
            # Named or given the entity ID, each new light's entity ID comes from
            # the affixed base.
            composed = f"{disc['prefix']}{base}{disc['suffix']}"
            ids.append(
                self._available_entity_id(
                    LIGHT_ENTITY_ID_FORMAT.format(slugify(composed)), ids
                )
            )
        return ids

    async def _finish_discovery(
        self,
        build_entry_settings: Callable[[str, str], dict[str, Any]],
        overrides: dict[str, Any],
    ) -> config_entries.FlowResult:
        """Bulk-create the stashed selection, layering the chosen settings on top.

        A config flow can only return one entry, so each selected entity is
        created through the import step, and this flow ends with an abort
        reporting how many were made. The imports are awaited rather than left
        to run detached, so the reported count is what actually got created and
        a failure is surfaced instead of only reaching the log.

        The picks, and the lights a picked group contains, are reserved from
        the eligibility check until their entries exist, so a second flow
        submitted meanwhile skips them.
        """
        overrides, removed = current_references(self.hass, overrides)
        if removed:
            return self.async_abort(
                reason="reference_removed",
                description_placeholders={"entity_id": removed},
            )
        disc = self._discovery
        candidates = disc["candidates"]
        is_light = disc["scan"][0] == "light"
        # A group edited while a later step was open may now overlap a pick.
        if is_light and _overlapping_picks(self.hass, disc["selected"]):
            return await self.async_step_discover_light_select(
                {
                    CONF_SELECTED_ENTITIES: disc["selected"],
                    CONF_AFFIX_PREFIX: disc["prefix"],
                    CONF_AFFIX_SUFFIX: disc["suffix"],
                    CONF_AFFIX_TARGET: disc["target"],
                }
            )
        # Another flow may have wrapped a pick while this one was open.
        eligible = _discovery_candidates(self.hass, *disc["scan"])
        lights = _virtual_light_entries(self.hass, _VIRTUAL_LIGHT_TYPES)
        claims = {
            entity_id: (
                _lights_controlled(self.hass, [entity_id], lights)
                if is_light
                else {entity_id}
            )
            for entity_id in disc["selected"]
        }
        reserved: set[str] = self.hass.data.setdefault(DATA_DISCOVERY_RESERVED, set())
        selected = [
            e
            for e in disc["selected"]
            if e in eligible and reserved.isdisjoint(claims[e])
        ]
        claimed = set().union(*(claims[e] for e in selected))
        reserved.update(claimed)
        skipped = len(disc["selected"]) - len(selected)
        prefix, suffix, target = disc["prefix"], disc["suffix"], disc["target"]
        overrides = _clean_optional_values(overrides)
        flows = []
        for entity_id in selected:
            base = candidates.get(entity_id, entity_id)
            composed = f"{prefix}{base}{suffix}"
            if target == AFFIX_TARGET_NAME:
                data = build_entry_settings(entity_id, composed)
            else:
                data = build_entry_settings(entity_id, base)
                # Only pin an explicit entity ID when the affix actually changes it;
                # otherwise leave the name-derived default (and its _2 dedupe).
                if composed != base:
                    data[CONF_ENTITY_ID] = composed
            # The defaults form supplies every editable setting; the source
            # entity, name and entity_id that it never touches stay as the builder
            # set them.
            data.update(overrides)
            flows.append(
                self.hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": config_entries.SOURCE_IMPORT},
                    data=data,
                )
            )

        try:
            results = await asyncio.gather(*flows, return_exceptions=True)
        finally:
            reserved.difference_update(claimed)
        created = 0
        for entity_id, result in zip(selected, results, strict=True):
            if isinstance(result, BaseException):
                _LOGGER.error(
                    "Failed to create a MoLight entry for %s: %s", entity_id, result
                )
            else:
                created += 1
        if skipped:
            return self.async_abort(
                reason="discovery_done_skipped",
                description_placeholders={
                    "count": str(created),
                    "skipped": str(skipped),
                },
            )
        return self.async_abort(
            reason="discovery_done",
            description_placeholders={"count": str(created)},
        )

    async def async_step_discover_occupancy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Filter the discoverable occupancy sensors."""
        return await self._async_discovery_filter(
            step_id="discover_occupancy",
            domain="binary_sensor",
            # Occupancy sensors are commonly exposed under any of these classes.
            device_classes={"occupancy", "motion", "presence"},
            used_key=CONF_OCCUPANCY_SOURCE,
            select_step=self.async_step_discover_occupancy_select,
            user_input=user_input,
        )

    async def async_step_discover_occupancy_select(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick which discovered occupancy sensors to wrap."""
        return await self._async_discovery_select(
            step_id="discover_occupancy_select",
            defaults_step=self.async_step_discover_occupancy_defaults,
            user_input=user_input,
        )

    async def async_step_discover_occupancy_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Adjust the defaults applied to every discovered occupancy sensor."""
        if user_input is not None:
            return await self._finish_discovery(
                _occupancy_entry_settings,
                _flatten_sections(user_input, _OCCUPANCY_SECTIONS),
            )
        return self.async_show_form(
            step_id="discover_occupancy_defaults",
            data_schema=vol.Schema(_occupancy_setting_fields()),
        )

    async def async_step_discover_illuminance(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Filter the discoverable lux sensors."""
        return await self._async_discovery_filter(
            step_id="discover_illuminance",
            domain="sensor",
            device_classes={"illuminance"},
            used_key=CONF_ILLUMINANCE_SOURCE,
            select_step=self.async_step_discover_illuminance_select,
            user_input=user_input,
        )

    async def async_step_discover_illuminance_select(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick which discovered lux sensors to wrap."""
        return await self._async_discovery_select(
            step_id="discover_illuminance_select",
            defaults_step=self.async_step_discover_illuminance_defaults,
            user_input=user_input,
        )

    async def async_step_discover_illuminance_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Adjust the defaults applied to every discovered lux sensor."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_illuminance_band(user_input)
            if not errors:
                return await self._finish_discovery(
                    _illuminance_entry_settings, user_input
                )
        return self.async_show_form(
            step_id="discover_illuminance_defaults",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(_illuminance_setting_fields()), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_discover_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Filter the discoverable real lights."""
        return await self._async_discovery_filter(
            step_id="discover_light",
            domain="light",
            device_classes=None,
            used_key=CONF_LIGHTS,
            select_step=self.async_step_discover_light_select,
            user_input=user_input,
        )

    async def async_step_discover_light_select(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick which discovered real lights to wrap."""
        return await self._async_discovery_select(
            step_id="discover_light_select",
            defaults_step=self.async_step_discover_light_defaults,
            user_input=user_input,
        )

    async def async_step_discover_light_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Adjust the defaults applied to every discovered light.

        The same turn-off timeout and stage-transition checks that the light create form
        enforces apply here, since one setting set is shared by every pick.
        """
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_light(user_input))
            errors = _validate_turn_off_timeout(self.hass, flat)
            errors.update(_validate_match_schedule_after_restart(flat))
            errors.update(_validate_stage_transitions(flat))
            errors.update(_validate_colors(flat))
            errors.update(
                _validate_keep_on_entities(
                    self.hass,
                    flat,
                    self._discovery_light_ids(),
                    self._discovery.get("selected", []),
                )
            )
            # Each pick becomes its own regular Virtual Light entry, so the capability
            # checks must hold per pick; pooled, one capable pick would let a
            # setting through that another pick's entry could never apply.
            for entity_id in self._discovery.get("selected", []):
                pick_errors = _validate_transition_support(self.hass, flat, [entity_id])
                pick_errors.update(
                    _validate_color_support(self.hass, flat, [entity_id])
                )
                pick_errors.update(
                    _validate_brightness_support(self.hass, flat, [entity_id])
                )
                if pick_errors:
                    errors.update(
                        {field: f"{key}_pick" for field, key in pick_errors.items()}
                    )
                    placeholders["entity_id"] = entity_id
                    break
            if not _schedule_sensor_is_allowed(
                self.hass, flat.get(CONF_SCHEDULE_SENSOR)
            ):
                errors["base"] = "schedule_sensor_not_schedule"
            if not errors:
                errors = await _validate_triggers(self.hass, flat, placeholders)
            if not errors:
                if flat.get(CONF_TURN_ON_SELECTION_ENTITIES):
                    self._light_pending = {"kind": "discovery", "flat": flat}
                    return await self.async_step_light_selection()
                _validate_turn_on_selection(self.hass, flat)
                return await self._finish_discovery(_light_entry_settings, flat)
        return self._show_discover_light_defaults(user_input, errors, placeholders)

    def _show_discover_light_defaults(
        self,
        values: dict[str, Any] | None,
        errors: dict[str, str],
        placeholders: dict[str, str] | None = None,
    ) -> config_entries.FlowResult:
        """Render the discovered lights' shared settings form."""
        return self.async_show_form(
            step_id="discover_light_defaults",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(_light_setting_fields(self.hass)),
                values or _NEW_LIGHT_PREFILL,
            ),
            errors=errors,
            description_placeholders=placeholders or {},
        )

    async def async_step_import(
        self, import_data: dict[str, Any]
    ) -> config_entries.FlowResult:
        """Create a single entry from a discovery selection (defaults applied)."""
        return self.async_create_entry(title=import_data[CONF_NAME], data=import_data)

    # ------------------------------------------------------------------
    # Convert existing virtual lights in place
    # ------------------------------------------------------------------

    async def async_step_convert_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose the direction of an in-place light conversion."""
        return self.async_show_menu(
            step_id="convert_lights",
            menu_options=["convert_to_scheduled", "convert_to_regular"],
        )

    def _conversion_candidates(
        self, *, to_scheduled: bool
    ) -> dict[str, config_entries.ConfigEntry]:
        """Return entity-id keyed entries eligible for one conversion direction."""
        entity_type = ENTITY_TYPE_LIGHT if to_scheduled else ENTITY_TYPE_SCHEDULED_LIGHT
        return {
            entity_id: entry
            for entity_id, entry in _virtual_light_entries(
                self.hass, (entity_type,)
            ).items()
            if _conversion_eligible(_entry_settings(entry), to_scheduled=to_scheduled)
        }

    def _conversion_option(
        self, entity_id: str, label: str, entry: config_entries.ConfigEntry
    ) -> selector.SelectOptionDict:
        """Build a labeled conversion choice including its retained schedule."""
        schedule_name = self._entity_label(_entry_settings(entry)[CONF_SCHEDULE_SENSOR])
        return selector.SelectOptionDict(
            value=entity_id, label=f"{label} ({schedule_name})"
        )

    async def _async_conversion_select(
        self, *, to_scheduled: bool, user_input: dict[str, Any] | None
    ) -> config_entries.FlowResult:
        """Choose one or more eligible lights, then show the review step."""
        candidates = self._conversion_candidates(to_scheduled=to_scheduled)
        if not candidates:
            return self.async_abort(
                reason=(
                    "no_schedule_gated_lights"
                    if to_scheduled
                    else "no_scheduled_lights"
                )
            )

        labels = {entity_id: self._entity_label(entity_id) for entity_id in candidates}
        errors: dict[str, str] = {}
        step_id = "convert_to_scheduled" if to_scheduled else "convert_to_regular"
        if user_input is not None:
            selected = [
                entity_id
                for entity_id in user_input.get(CONF_CONVERT_LIGHTS, [])
                if entity_id in candidates
            ]
            if selected:
                self._conversion = {
                    "to_scheduled": to_scheduled,
                    "entry_ids": [candidates[e].entry_id for e in selected],
                    "lights": ", ".join(labels[e] for e in selected),
                }
                return await self._async_confirm_conversion(user_input=None)
            errors[CONF_CONVERT_LIGHTS] = "no_lights_selected"

        options = [
            self._conversion_option(entity_id, labels[entity_id], candidates[entity_id])
            for entity_id in sorted(candidates, key=lambda e: labels[e].lower())
        ]
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CONVERT_LIGHTS): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            multiple=True,
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_convert_to_scheduled(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Select schedule-gated regular Virtual Lights to convert."""
        return await self._async_conversion_select(
            to_scheduled=True, user_input=user_input
        )

    async def async_step_convert_to_regular(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Select Virtual Scheduled Lights to convert to schedule-gated lights."""
        return await self._async_conversion_select(
            to_scheduled=False, user_input=user_input
        )

    @staticmethod
    def _converted_scheduled_data(cfg: dict[str, Any]) -> dict[str, Any]:
        """Map a schedule-gated regular Virtual Light into two settings sets."""
        inside = {
            key: value for key, value in cfg.items() if key not in _LIGHT_ENTRY_KEYS
        }
        # Outside the former gate, retain manual behavior/timing but remove
        # every input that could turn on or indefinitely hold the light.
        outside = {
            key: value
            for key, value in inside.items()
            if key
            not in (
                CONF_OCCUPANCY_SENSOR,
                CONF_MAINTAIN_OCCUPANCY_SENSOR,
                CONF_ILLUMINANCE_SENSOR,
                CONF_DOOR_SENSOR,
                CONF_TURN_ON_TRIGGERS,
            )
        }
        return {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            CONF_NAME: cfg[CONF_NAME],
            CONF_LIGHTS: cfg.get(CONF_LIGHTS, []),
            CONF_SCHEDULE_SENSOR: cfg[CONF_SCHEDULE_SENSOR],
            CONF_SCHEDULE_END_ACTION: {
                SCHEDULE_MODE_GATE_TURN_OFF: SCHEDULE_END_ACTION_TURN_OFF,
                SCHEDULE_MODE_GATE_SWITCH: SCHEDULE_END_ACTION_SWITCH,
                SCHEDULE_MODE_GATE_KEEP: SCHEDULE_END_ACTION_KEEP,
            }[cfg.get(CONF_SCHEDULE_MODE, DEFAULT_SCHEDULE_MODE)],
            CONF_OUTSIDE_SCHEDULE_SETTINGS: outside,
            CONF_INSIDE_SCHEDULE_SETTINGS: inside,
            **_stored_presets(cfg),
        }

    @staticmethod
    def _converted_regular_data(cfg: dict[str, Any]) -> dict[str, Any]:
        """Map a Virtual Scheduled Light's inside settings to a schedule-gated light.

        A schedule-gated light has no standby, so the inside standby is dropped.
        """
        inside = {
            key: value
            for key, value in cfg.get(CONF_INSIDE_SCHEDULE_SETTINGS, {}).items()
            if key not in _LIGHT_ENTRY_KEYS and key not in STANDBY_KEYS
        }
        return {
            **inside,
            CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT,
            CONF_NAME: cfg[CONF_NAME],
            CONF_LIGHTS: cfg.get(CONF_LIGHTS, []),
            CONF_SCHEDULE_SENSOR: cfg[CONF_SCHEDULE_SENSOR],
            CONF_SCHEDULE_MODE: {
                SCHEDULE_END_ACTION_TURN_OFF: SCHEDULE_MODE_GATE_TURN_OFF,
                SCHEDULE_END_ACTION_SWITCH: SCHEDULE_MODE_GATE_SWITCH,
                SCHEDULE_END_ACTION_KEEP: SCHEDULE_MODE_GATE_KEEP,
            }[cfg.get(CONF_SCHEDULE_END_ACTION, DEFAULT_SCHEDULE_END_ACTION)],
            **_stored_presets(cfg),
        }

    async def async_step_confirm_convert_to_scheduled(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Review schedule-gated → scheduled conversions."""
        return await self._async_confirm_conversion(user_input=user_input)

    async def async_step_confirm_convert_to_regular(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Review scheduled → schedule-gated conversions."""
        return await self._async_confirm_conversion(user_input=user_input)

    async def _async_confirm_conversion(
        self, *, user_input: dict[str, Any] | None
    ) -> config_entries.FlowResult:
        """Review and rewrite the selected config entries in place.

        One step id per direction so the review text is fully translatable.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_CONFIRM_CONVERSION):
                errors[CONF_CONFIRM_CONVERSION] = "confirmation_required"
            else:
                prepared: list[tuple[config_entries.ConfigEntry, dict[str, Any]]] = []
                for entry_id in self._conversion["entry_ids"]:
                    entry = self.hass.config_entries.async_get_entry(entry_id)
                    if entry is None:
                        return self.async_abort(reason="conversion_lights_changed")
                    cfg = _entry_settings(entry)
                    to_scheduled = self._conversion["to_scheduled"]
                    if not _conversion_eligible(cfg, to_scheduled=to_scheduled):
                        return self.async_abort(reason="conversion_lights_changed")
                    data = (
                        self._converted_scheduled_data(cfg)
                        if to_scheduled
                        else self._converted_regular_data(cfg)
                    )
                    # The chosen entity ID is identity, not settings: it
                    # survives conversion in either direction.
                    if entity_id := entry.data.get(CONF_ENTITY_ID):
                        data[CONF_ENTITY_ID] = entity_id
                    prepared.append((entry, data))

                for entry, data in prepared:
                    # Canonicalize the converted entry in data and clear its
                    # old complete-form options in the same update. Keeping
                    # the config entry preserves all entity registry ids.
                    self.hass.config_entries.async_update_entry(
                        entry, data=data, options={}
                    )
                return self.async_abort(
                    reason="conversion_done",
                    description_placeholders={"count": str(len(prepared))},
                )

        return self.async_show_form(
            step_id=(
                "confirm_convert_to_scheduled"
                if self._conversion.get("to_scheduled")
                else "confirm_convert_to_regular"
            ),
            data_schema=vol.Schema(
                {vol.Required(CONF_CONFIRM_CONVERSION, default=False): bool}
            ),
            errors=errors,
            description_placeholders={"lights": self._conversion.get("lights", "")},
        )

    # ------------------------------------------------------------------
    # Assign one virtual sensor to several regular Virtual Lights at once
    # ------------------------------------------------------------------

    async def async_step_assign_sensor(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose which kind of virtual sensor to assign to lights in bulk."""
        return self.async_show_menu(
            step_id="assign_sensor",
            menu_options=[
                "assign_occupancy",
                "assign_illuminance",
                "assign_schedule",
            ],
        )

    async def async_step_assign_occupancy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick an occupancy sensor and its role, then choose the lights to assign."""
        if user_input is not None:
            role = user_input[CONF_ASSIGN_ROLE]
            self._assign = {
                "sensor": user_input[CONF_ASSIGN_SENSOR],
                "key": (
                    CONF_MAINTAIN_OCCUPANCY_SENSOR
                    if role == ASSIGN_ROLE_MAINTAIN
                    else CONF_OCCUPANCY_SENSOR
                ),
                "mode_key": None,
                "mode": None,
                # Occupancy feeds the turn-off timer, so the turn-off timeout check
                # applies to each light the same way the light form enforces it.
                "check_timeout": True,
            }
            return await self.async_step_assign_lights()

        schema = vol.Schema(
            {
                vol.Required(CONF_ASSIGN_SENSOR): selector.EntitySelector(
                    _LIGHT_REF_SELECTORS[CONF_OCCUPANCY_SENSOR]
                ),
                vol.Required(
                    CONF_ASSIGN_ROLE, default=ASSIGN_ROLE_OCCUPANCY
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=ASSIGN_ROLES, translation_key=CONF_ASSIGN_ROLE
                    )
                ),
            }
        )
        return self.async_show_form(step_id="assign_occupancy", data_schema=schema)

    async def async_step_assign_illuminance(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick an illuminance sensor and its mode, then choose the lights to assign."""
        if user_input is not None:
            self._assign = {
                "sensor": user_input[CONF_ASSIGN_SENSOR],
                "key": CONF_ILLUMINANCE_SENSOR,
                "mode_key": CONF_ILLUMINANCE_MODE,
                "mode": user_input[CONF_ILLUMINANCE_MODE],
                "check_timeout": False,
            }
            return await self.async_step_assign_lights()

        schema = vol.Schema(
            {
                vol.Required(CONF_ASSIGN_SENSOR): selector.EntitySelector(
                    _LIGHT_REF_SELECTORS[CONF_ILLUMINANCE_SENSOR]
                ),
                vol.Required(
                    CONF_ILLUMINANCE_MODE, default=DEFAULT_ILLUMINANCE_MODE
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=ILLUMINANCE_MODES,
                        translation_key=CONF_ILLUMINANCE_MODE,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="assign_illuminance", data_schema=schema)

    async def async_step_assign_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick a schedule sensor and its mode, then choose the lights to assign."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not _schedule_sensor_is_allowed(
                self.hass, user_input.get(CONF_ASSIGN_SENSOR)
            ):
                errors[CONF_ASSIGN_SENSOR] = "schedule_sensor_not_schedule"
            else:
                self._assign = {
                    "sensor": user_input[CONF_ASSIGN_SENSOR],
                    "key": CONF_SCHEDULE_SENSOR,
                    "mode_key": CONF_SCHEDULE_MODE,
                    "mode": user_input[CONF_SCHEDULE_MODE],
                    "check_timeout": False,
                }
                return await self.async_step_assign_lights()

        schema = vol.Schema(
            {
                vol.Required(CONF_ASSIGN_SENSOR): _schedule_sensor_selector(self.hass),
                vol.Required(
                    CONF_SCHEDULE_MODE, default=DEFAULT_SCHEDULE_MODE
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=SCHEDULE_MODES, translation_key=CONF_SCHEDULE_MODE
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="assign_schedule", data_schema=schema, errors=errors
        )

    def _entity_label(self, entity_id: str) -> str:
        """Friendly name of an entity, falling back to its entity_id."""
        return _entity_label(self.hass, entity_id)

    async def async_step_assign_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Pick the lights that reference the sensor.

        Those that already do are pre-selected.

        The submitted set is authoritative for this sensor+role: selected
        lights get the reference (overwriting any prior one under the same
        key), and pre-selected lights that were deselected have it removed.
        For an occupancy sensor, lights whose turn-off timeout is shorter than
        its occupancy timeout are skipped and reported rather than silently
        misconfigured.

        Only regular Virtual Lights can be assigned this way: a Virtual
        Scheduled Light has its own sensors in each settings set, so there is no
        single reference to write. They are kept out of the picker and rejected
        on submit (a stale form can still offer one), rather than being
        accepted and silently dropped.
        """
        assign = self._assign
        key = assign["key"]
        current, removed = current_references(self.hass, {key: assign["sensor"]})
        if removed:
            return self.async_abort(
                reason="reference_removed",
                description_placeholders={"entity_id": removed},
            )
        sensor = current[key]
        lights = _virtual_light_entries(self.hass, (ENTITY_TYPE_LIGHT,))
        scheduled = set(
            _virtual_light_entries(self.hass, (ENTITY_TYPE_SCHEDULED_LIGHT,))
        )
        already = {
            eid
            for eid, entry in lights.items()
            if _entry_settings(entry).get(key) == sensor
        }

        errors: dict[str, str] = {}
        if user_input is not None:
            # A light whose entity ID changed while the form was open is still
            # ticked under the former one.
            picked = {CONF_LIGHTS: user_input.get(CONF_ASSIGN_LIGHTS, [])}
            selected = set(_current_entity_ids(self.hass, picked)[CONF_LIGHTS])
            if selected & scheduled:
                errors[CONF_ASSIGN_LIGHTS] = "assign_lights_scheduled"
            else:
                occ_timeout = (
                    _effective_occupancy_timeout(self.hass, sensor)
                    if assign["check_timeout"]
                    else None
                )
                assigned: list[str] = []
                skipped: list[str] = []
                for eid in selected:
                    entry = lights.get(eid)
                    if entry is None:
                        continue  # a stale pick no longer backed by a light entry
                    cfg = _entry_settings(entry)
                    turn_off_timeout = _turn_off_timeout(cfg)
                    if (
                        occ_timeout is not None
                        and turn_off_timeout is not None
                        and turn_off_timeout < occ_timeout
                    ):
                        skipped.append(eid)
                        continue
                    opts = {
                        k: v
                        for k, v in cfg.items()
                        if k not in (CONF_ENTITY_TYPE, CONF_ENTITY_ID)
                    }
                    changed = opts.get(key) != sensor
                    opts[key] = sensor
                    if assign["mode_key"] is not None:
                        changed = (
                            changed or opts.get(assign["mode_key"]) != assign["mode"]
                        )
                        opts[assign["mode_key"]] = assign["mode"]
                    if changed:
                        self.hass.config_entries.async_update_entry(entry, options=opts)
                        assigned.append(eid)

                removed: list[str] = []
                for eid in already - selected:
                    entry = lights[eid]
                    opts = {
                        k: v
                        for k, v in _entry_settings(entry).items()
                        if k not in (CONF_ENTITY_TYPE, CONF_ENTITY_ID, key)
                    }
                    self.hass.config_entries.async_update_entry(entry, options=opts)
                    removed.append(eid)

                placeholders = {
                    "assigned": str(len(assigned)),
                    "removed": str(len(removed)),
                }
                if skipped:
                    placeholders["skipped"] = ", ".join(
                        sorted(self._entity_label(eid) for eid in skipped)
                    )
                    return self.async_abort(
                        reason="assign_done_skipped",
                        description_placeholders=placeholders,
                    )
                return self.async_abort(
                    reason="assign_done", description_placeholders=placeholders
                )

        if not lights:
            return self.async_abort(reason="no_lights")

        # Suggested value, not a default: a default would refill a submission
        # that omits the emptied field, so the last light could not be removed.
        schema = vol.Schema(
            {
                vol.Optional(CONF_ASSIGN_LIGHTS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        integration=DOMAIN,
                        domain="light",
                        exclude_entities=sorted(scheduled),
                        multiple=True,
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="assign_lights",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or {CONF_ASSIGN_LIGHTS: sorted(already)}
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Occupancy (one sensor, one timeout)
    # ------------------------------------------------------------------

    async def async_step_occupancy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a Virtual Occupancy Sensor."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(
                self.hass, _flatten_sections(user_input, _OCCUPANCY_SECTIONS)
            )
            errors = _validate_occupancy_source(self.hass, flat)
            errors.update(_validate_name(flat))
            if not errors and self._new_sensor_in_inputs(
                flat[CONF_NAME], flat, [flat[CONF_OCCUPANCY_SOURCE]]
            ):
                errors[CONF_OCCUPANCY_SOURCE] = "occupancy_source_cycle"
            if not errors:
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_OCCUPANCY,
                    name=flat[CONF_NAME],
                    data={CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY, **flat},
                    prefill=user_input,
                    entity_id_format=BINARY_SENSOR_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        source_exclusions = _molight_occupancy_sensor_ids(self.hass)
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_OCCUPANCY_SOURCE): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="binary_sensor",
                        device_class=["occupancy", "motion", "presence"],
                        exclude_entities=source_exclusions,
                        multiple=False,
                    )
                ),
                **_occupancy_setting_fields(with_entity_id=True),
            }
        )
        return self.async_show_form(
            step_id="occupancy",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._prefill or {}
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Combined Occupancy (trigger + maintain MoLight occupancy sensors)
    # ------------------------------------------------------------------

    async def async_step_combined_occupancy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a Virtual Combined Occupancy Sensor."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(
                self.hass, _flatten_sections(user_input, _ENTITY_ID_SECTIONS)
            )
            errors = _validate_name(flat)
            if not flat.get(CONF_TRIGGER_SENSORS):
                errors[CONF_TRIGGER_SENSORS] = "trigger_sensors_required"
            elif role_errors := _validate_combined_occupancy_roles(flat):
                errors.update(role_errors)
            elif not errors and self._new_sensor_in_inputs(
                flat[CONF_NAME],
                flat,
                flat[CONF_TRIGGER_SENSORS] + flat.get(CONF_MAINTAIN_SENSORS, []),
            ):
                errors["base"] = "combined_occupancy_cycle"
            elif not errors:
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_COMBINED_OCCUPANCY,
                    name=flat[CONF_NAME],
                    data={
                        CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_OCCUPANCY,
                        **flat,
                    },
                    prefill=user_input,
                    entity_id_format=BINARY_SENSOR_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_TRIGGER_SENSORS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        integration=DOMAIN,
                        device_class="occupancy",
                        multiple=True,
                    )
                ),
                vol.Optional(CONF_MAINTAIN_SENSORS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        integration=DOMAIN,
                        device_class="occupancy",
                        multiple=True,
                    )
                ),
                **_entity_id_section(),
            }
        )
        return self.async_show_form(
            step_id="combined_occupancy",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._prefill or {}
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Illuminance
    # ------------------------------------------------------------------

    async def async_step_illuminance(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a Virtual Illuminance Sensor."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _flatten_sections(user_input, _ENTITY_ID_SECTIONS)
            errors = _validate_illuminance_band(flat)
            errors.update(_validate_name(flat))
            if not errors:
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_ILLUMINANCE,
                    name=flat[CONF_NAME],
                    data={CONF_ENTITY_TYPE: ENTITY_TYPE_ILLUMINANCE, **flat},
                    prefill=user_input,
                    entity_id_format=BINARY_SENSOR_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_ILLUMINANCE_SOURCE): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        device_class="illuminance", multiple=False
                    )
                ),
                **_illuminance_setting_fields(),
                **_entity_id_section(),
            }
        )
        return self.async_show_form(
            step_id="illuminance",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._prefill or {}
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Schedule
    # ------------------------------------------------------------------

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose how a Virtual Schedule Sensor is defined."""
        if self._prefill and CONF_SCHEDULE_DEFINITION in self._prefill:
            self._schedule_definition = self._prefill[CONF_SCHEDULE_DEFINITION]
            return await (
                self.async_step_schedule_source()
                if self._schedule_definition == SCHEDULE_DEFINITION_BINARY_SENSOR
                else self.async_step_schedule_time()
            )
        if user_input is not None:
            self._schedule_definition = user_input[CONF_SCHEDULE_DEFINITION]
            return await (
                self.async_step_schedule_source()
                if self._schedule_definition == SCHEDULE_DEFINITION_BINARY_SENSOR
                else self.async_step_schedule_time()
            )
        return self.async_show_form(
            step_id="schedule",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SCHEDULE_DEFINITION, default=SCHEDULE_DEFINITION_TIME
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=SCHEDULE_DEFINITIONS,
                            translation_key=CONF_SCHEDULE_DEFINITION,
                        )
                    )
                }
            ),
        )

    async def async_step_schedule_time(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a time-window Virtual Schedule Sensor.

        Each window edge combines an optional fixed time with an optional sun
        event (e.g. start at the later of sunset and 21:00). The HA frontend
        doesn't have a native multi-window editor, so the flow accepts a
        single window for now.
        """
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_name(user_input)
            window = _window_from_input(user_input)
            if window is None:
                # A half-filled window would be silently dropped and an empty
                # form would create a sensor that is permanently off; either
                # way, a schedule nothing can ever follow.
                errors["base"] = (
                    "window_incomplete"
                    if _window_input_provided(user_input)
                    else "window_required"
                )
            elif _offset_without_sun(user_input):
                errors["base"] = "offset_requires_sun"
            elif not window_ever_opens(self.hass, window):
                errors["base"] = "window_never_opens"
            elif not errors:
                data = {
                    CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
                    CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME,
                    CONF_NAME: user_input[CONF_NAME],
                    CONF_SCHEDULE_INVERT: user_input.get(CONF_SCHEDULE_INVERT, False),
                    CONF_TIME_WINDOWS: [window],
                }
                entity_id = (user_input.get(SECTION_ADVANCED) or {}).get(CONF_ENTITY_ID)
                if entity_id:
                    data[CONF_ENTITY_ID] = entity_id
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_SCHEDULE,
                    name=user_input[CONF_NAME],
                    data=data,
                    prefill={
                        **user_input,
                        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME,
                    },
                    entity_id_format=BINARY_SENSOR_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                **_schedule_edge_fields(),
                vol.Optional(
                    CONF_SCHEDULE_INVERT, default=False
                ): selector.BooleanSelector(),
                **_entity_id_section(),
            }
        )
        return self.async_show_form(
            step_id="schedule_time",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._prefill or {}
            ),
            errors=errors,
        )

    async def async_step_schedule_source(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a binary sensor schedule."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _current_entity_ids(self.hass, user_input)
            errors = _validate_name(user_input)
            source = user_input.get(CONF_SCHEDULE_SOURCE)
            if _schedule_source_is_molight_schedule(self.hass, source):
                errors[CONF_SCHEDULE_SOURCE] = "schedule_source_molight_schedule"
            if not errors:
                data = {
                    CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
                    CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
                    CONF_NAME: user_input[CONF_NAME],
                    CONF_SCHEDULE_SOURCE: source,
                    CONF_SCHEDULE_INVERT: user_input.get(CONF_SCHEDULE_INVERT, False),
                }
                entity_id = (user_input.get(SECTION_ADVANCED) or {}).get(CONF_ENTITY_ID)
                if entity_id:
                    data[CONF_ENTITY_ID] = entity_id
                if self._new_sensor_in_inputs(user_input[CONF_NAME], data, [source]):
                    errors[CONF_SCHEDULE_SOURCE] = "schedule_source_cycle"
            if not errors:
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_SCHEDULE,
                    name=user_input[CONF_NAME],
                    data=data,
                    prefill={
                        **user_input,
                        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
                    },
                    entity_id_format=BINARY_SENSOR_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_SCHEDULE_SOURCE): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=_SCHEDULE_SOURCE_DOMAINS,
                        exclude_entities=_molight_schedule_sensor_ids(self.hass),
                        multiple=False,
                    )
                ),
                vol.Optional(
                    CONF_SCHEDULE_INVERT, default=False
                ): selector.BooleanSelector(),
                **_entity_id_section(),
            }
        )
        return self.async_show_form(
            step_id="schedule_source",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._prefill or {}
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Combined Schedule
    # ------------------------------------------------------------------

    async def async_step_combined_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a Virtual Combined Schedule Sensor."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(
                self.hass, _flatten_sections(user_input, _ENTITY_ID_SECTIONS)
            )
            errors = _validate_combined_schedule_inputs(
                self.hass, flat.get(CONF_SCHEDULE_INPUTS, [])
            )
            errors.update(_validate_name(flat))
            if not errors and self._new_sensor_in_inputs(
                flat[CONF_NAME], flat, flat[CONF_SCHEDULE_INPUTS]
            ):
                errors["base"] = "combined_schedule_cycle"
            if not errors:
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_COMBINED_SCHEDULE,
                    name=flat[CONF_NAME],
                    data={CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE, **flat},
                    prefill=user_input,
                    entity_id_format=BINARY_SENSOR_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                **_combined_schedule_fields(self.hass, []),
                **_entity_id_section(),
            }
        )
        return self.async_show_form(
            step_id="combined_schedule",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._prefill or {}
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # regular Virtual Light
    # ------------------------------------------------------------------

    async def async_step_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a regular Virtual Light.

        Constraint: turn-off timeout >= occupancy timeout of any referenced
        occupancy sensor (enforced here and in the options flow).
        """
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_light(user_input))
            if not flat.get(CONF_LIGHTS):
                errors[CONF_LIGHTS] = "lights_required"
            else:
                errors = _validate_turn_off_timeout(self.hass, flat)
                errors.update(_validate_match_schedule_after_restart(flat))
            errors.update(_validate_name(flat))
            errors.update(
                _validate_keep_on_entities(
                    self.hass,
                    flat,
                    self._new_light_ids(flat),
                    flat.get(CONF_LIGHTS, []),
                )
            )
            errors.update(
                _validate_offered_presets(
                    self.hass,
                    flat,
                    self._new_light_ids(flat),
                    flat.get(CONF_LIGHTS, []),
                    placeholders,
                )
            )
            errors.update(_validate_stage_transitions(flat))
            errors.update(_validate_colors(flat))
            errors.update(
                _validate_transition_support(self.hass, flat, flat.get(CONF_LIGHTS, []))
            )
            errors.update(
                _validate_color_support(self.hass, flat, flat.get(CONF_LIGHTS, []))
            )
            errors.update(
                _validate_brightness_support(self.hass, flat, flat.get(CONF_LIGHTS, []))
            )
            if not _schedule_sensor_is_allowed(
                self.hass, flat.get(CONF_SCHEDULE_SENSOR)
            ):
                errors["base"] = "schedule_sensor_not_schedule"
            if not errors:
                errors = await _validate_triggers(self.hass, flat, placeholders)
            if not errors:
                errors.update(self._new_light_errors(flat))
            if not errors:
                if flat.get(CONF_TURN_ON_SELECTION_ENTITIES):
                    self._light_pending = {
                        "kind": "create",
                        "flat": flat,
                        "prefill": user_input,
                    }
                    return await self.async_step_light_selection()
                _validate_turn_on_selection(self.hass, flat)
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_LIGHT,
                    name=flat[CONF_NAME],
                    data={CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT, **flat},
                    prefill=user_input,
                    entity_id_format=LIGHT_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result

        return self._show_light_form(
            user_input or self._prefill or _NEW_LIGHT_PREFILL, errors, placeholders
        )

    def _show_light_form(
        self,
        prefill: dict[str, Any],
        errors: dict[str, str],
        placeholders: dict[str, str] | None = None,
    ) -> config_entries.FlowResult:
        """Render the regular Virtual Light form, prefilled with `prefill`."""
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_LIGHTS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="light",
                        exclude_entities=_member_picker_exclusions(self.hass),
                        multiple=True,
                    )
                ),
                **_light_setting_fields(
                    self.hass, with_entity_id=True, with_presets=True
                ),
            }
        )
        return self.async_show_form(
            step_id="light",
            data_schema=self.add_suggested_values_to_schema(
                schema, _with_existing_presets(self.hass, prefill)
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_light_selection(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the option source entity and fixed/fallback option."""
        if self._preset_type is not None:
            return await self._preset_light_selection(user_input)
        pending = self._light_pending
        flat = dict(pending["flat"])
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            flat.update(user_input)
            flat = _current_entity_ids(self.hass, flat)
            errors = _validate_turn_on_selection(self.hass, flat)
            discovery = pending["kind"] == "discovery"
            if not errors and (
                errors := _stale_light_settings(
                    self.hass,
                    {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT, **flat},
                    placeholders,
                    self._discovery_light_ids()
                    if discovery
                    else self._new_light_ids(flat),
                    members=self._discovery["selected"] if discovery else None,
                )[1]
            ):
                # An occupancy timeout or keep-on group changed with this step open.
                if discovery:
                    return self._show_discover_light_defaults(_nest_light(flat), errors)
                return self._show_light_form(pending["prefill"], errors, placeholders)
            if not errors:
                self._light_selection_values = {
                    key: flat[key]
                    for key in (
                        CONF_TURN_ON_SELECTION_ENTITIES,
                        CONF_TURN_ON_SELECTION_OPTION,
                        CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
                    )
                    if key in flat
                }
                if pending["kind"] == "discovery":
                    return await self._finish_discovery(_light_entry_settings, flat)
                result, errors = await self._resolve_and_create(
                    entity_type=ENTITY_TYPE_LIGHT,
                    name=flat[CONF_NAME],
                    data={CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT, **flat},
                    prefill=pending["prefill"],
                    entity_id_format=LIGHT_ENTITY_ID_FORMAT,
                )
                if result is not None:
                    return result
                # The entity_id or a light was free on the light form but has
                # been taken since; only that form can change them.
                return self._show_light_form(pending["prefill"], errors)

        return _show_light_selection(
            self,
            flat[CONF_TURN_ON_SELECTION_ENTITIES],
            self._light_selection_values,
            user_input,
            errors,
        )

    # ------------------------------------------------------------------
    # Virtual Scheduled Light
    # ------------------------------------------------------------------

    async def async_step_scheduled_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose the shared identity, member lights and schedule."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_light(user_input))
            errors = _validate_name(flat)
            if not flat.get(CONF_LIGHTS):
                errors[CONF_LIGHTS] = "lights_required"
            if not _schedule_sensor_is_allowed(
                self.hass, flat.get(CONF_SCHEDULE_SENSOR)
            ):
                errors[CONF_SCHEDULE_SENSOR] = "schedule_sensor_not_schedule"
            errors.update(
                _validate_offered_presets(
                    self.hass,
                    flat,
                    self._new_light_ids(flat),
                    flat.get(CONF_LIGHTS, []),
                    placeholders,
                )
            )
            if not errors:
                errors.update(self._new_light_errors(flat))
            if not errors:
                self._scheduled_light_shared = flat
                self._scheduled_light_shared_input = user_input
                return await self.async_step_scheduled_light_outside()

        return self._show_scheduled_light_form(user_input, errors, placeholders)

    def _show_scheduled_light_form(
        self,
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
        placeholders: dict[str, str] | None = None,
    ) -> config_entries.FlowResult:
        """Render the shared first form, prefilled from input or the stash."""
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_LIGHTS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="light",
                        exclude_entities=_member_picker_exclusions(self.hass),
                        multiple=True,
                    )
                ),
                vol.Required(CONF_SCHEDULE_SENSOR): _schedule_sensor_selector(
                    self.hass
                ),
                vol.Required(
                    CONF_SCHEDULE_END_ACTION, default=DEFAULT_SCHEDULE_END_ACTION
                ): _schedule_end_action_selector(),
                **_settings_presets_field(self.hass),
                **_entity_id_section(),
            }
        )
        return self.async_show_form(
            step_id="scheduled_light",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                _with_existing_presets(self.hass, user_input or self._prefill or {}),
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    def _scheduled_light_defaults(self, settings_set: str) -> dict[str, Any] | None:
        """On creation the inside form starts as a copy of the outside one."""
        if settings_set == CONF_INSIDE_SCHEDULE_SETTINGS:
            return self._scheduled_light_settings[CONF_OUTSIDE_SCHEDULE_SETTINGS]
        return None

    def _keep_on_exclusions(self) -> list[str]:
        """Return the new light's own entity ID, from the shared first form."""
        return self._new_light_ids(self._scheduled_light_shared or {})

    async def _finish_scheduled_light(self) -> config_entries.FlowResult:
        """Create the entry after both settings sets are complete."""
        shared = dict(self._scheduled_light_shared)
        data = {
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT,
            **shared,
            **self._scheduled_light_settings,
        }
        for settings_set in _SCHEDULED_LIGHT_SETTINGS_SETS:
            if current_references(self.hass, data[settings_set])[1]:
                return self._show_scheduled_light_settings_set_form(
                    settings_set, None, {"base": "reference_removed"}
                )
        placeholders: dict[str, str] = {}
        settings_set, errors = _stale_light_settings(
            self.hass, data, placeholders, self._keep_on_exclusions()
        )
        if errors and settings_set is None:
            return self._show_scheduled_light_form(
                self._scheduled_light_shared_input, errors, placeholders
            )
        if errors:
            # An occupancy timeout or keep-on group changed while a later step was open.
            return self._show_scheduled_light_settings_set_form(
                settings_set, None, errors
            )
        result, errors = await self._resolve_and_create(
            entity_type=ENTITY_TYPE_SCHEDULED_LIGHT,
            name=shared[CONF_NAME],
            data=data,
            prefill=self._scheduled_light_shared_input,
            entity_id_format=LIGHT_ENTITY_ID_FORMAT,
        )
        if result is not None:
            return result
        # The explicit entity_id or a light was free on the first step but has
        # been taken since: send the user back to that form with the error,
        # keeping both completed settings forms.
        return self._show_scheduled_light_form(
            self._scheduled_light_shared_input, errors
        )

    # ------------------------------------------------------------------
    # Virtual Light Preset
    # ------------------------------------------------------------------

    async def async_step_light_preset(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose which kind of light the preset describes."""
        if user_input is not None:
            self._preset_type = user_input[CONF_PRESET_TYPE]
            return await self.async_step_preset_start()
        return self.async_show_form(
            step_id="light_preset",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_PRESET_TYPE, default=ENTITY_TYPE_LIGHT
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=PRESET_TYPES, translation_key=CONF_PRESET_TYPE
                        )
                    )
                }
            ),
        )

    async def async_step_preset_start(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose a light of that kind to copy settings from, if there is one."""
        lights = _virtual_light_entries(self.hass, (self._preset_type,))
        errors: dict[str, str] = {}
        if user_input is not None and (picked := user_input.get(CONF_START_FROM_LIGHT)):
            light = lights.get(entity_id_changed_to(self.hass, picked) or picked)
            if light is None:
                errors[CONF_START_FROM_LIGHT] = "reference_removed"
            else:
                self._preset_start = _settings_for_preset(_entry_settings(light))
        if not lights or (user_input is not None and not errors):
            return await self._preset_first_form()
        return self.async_show_form(
            step_id="preset_start",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_START_FROM_LIGHT): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="light", include_entities=sorted(lights)
                        )
                    )
                }
            ),
            errors=errors,
        )

    def _save_preset(self, settings: dict[str, Any]) -> config_entries.FlowResult:
        """Create the preset's entry."""
        return self.async_create_entry(
            title=settings[CONF_NAME],
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT_PRESET,
                CONF_PRESET_TYPE: self._preset_type,
                **settings,
            },
        )

    # ------------------------------------------------------------------
    # Virtual Remote
    # ------------------------------------------------------------------

    async def async_step_remote(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure a Virtual Remote entry.

        The entry mostly references button event entities and target lights;
        its only entity is the diagnostic Last Action sensor, whose entity ID
        derives from the name, so there is no entity_id field to resolve.
        """
        errors: dict[str, str] = {}

        if user_input is not None:
            flat, removed = current_references(self.hass, _flatten_remote(user_input))
            errors = _validate_remote(self.hass, flat)
            errors.update(_validate_name(flat))
            if removed:
                errors["base"] = "reference_removed"
            if not errors:
                # Drop empty pickers/values so unbound keys stay absent from
                # the entry rather than being stored as [] or None.
                data = {k: v for k, v in flat.items() if v not in (None, [])}
                return self.async_create_entry(
                    title=flat[CONF_NAME],
                    data={CONF_ENTITY_TYPE: ENTITY_TYPE_REMOTE, **data},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                **_remote_top_fields(),
                **_remote_setting_fields(),
            }
        )
        return self.async_show_form(
            step_id="remote",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )


# ---------------------------------------------------------------------------
# Options flow: edit an existing virtual entity
# ---------------------------------------------------------------------------


class MoLightOptionsFlow(_LightPresetSteps, config_entries.OptionsFlow):
    """Allow editing a virtual entity's settings after creation."""

    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        """Initialize the options flow for the given entry."""
        self._entry = entry
        self._cfg = _entry_settings(entry)
        self._light_pending: dict[str, Any] | None = None
        self._light_selection_values = {
            key: self._cfg[key]
            for key in (
                CONF_TURN_ON_SELECTION_ENTITIES,
                CONF_TURN_ON_SELECTION_OPTION,
                CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
            )
            if key in self._cfg
        }
        self._scheduled_light_shared: dict[str, Any] | None = None
        self._init_scheduled_light_steps()
        if self._cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET:
            # Like the entity type, it is only in the data.
            self._preset_type = entry.data[CONF_PRESET_TYPE]
            self._preset_entry = entry
            self._preset_start = self._cfg
        # Entry settings held while the wrapped-lights step is shown, and the
        # wrapped lights it has already named.
        self._wrapped_pending: dict[str, Any] | None = None
        self._wrapped_confirmed: list[str] = []
        self._schedule_definition = self._cfg.get(
            CONF_SCHEDULE_DEFINITION, SCHEDULE_DEFINITION_TIME
        )

    def _keep_on_exclusions(self) -> list[str]:
        """Entities the light itself provides, which can't keep it on."""
        return _own_entity_ids(self.hass, self._entry)

    def _finish(self, data: dict[str, Any]) -> config_entries.FlowResult:
        """Store the edited options, syncing the entry title to the new name.

        HA ignores an options flow's title, so a rename via the Name field
        would otherwise leave the integrations page showing the old title.
        The options ride along in the same update: create_entry below then
        stores an identical mapping, which HA treats as no change, so a
        rename fires the reload listener once instead of twice.

        Another light's options may have been saved while a multi-step form
        was open, so the member graph is re-checked at the final save; a
        form opened before the light was converted no longer fits its entry,
        and one that offers an entity removed since would bring it back.
        """
        if self._entry.data[CONF_ENTITY_TYPE] != self._cfg[CONF_ENTITY_TYPE]:
            return self.async_abort(reason="entry_converted")
        data, removed = current_references(self.hass, data)
        if removed:
            return self.async_abort(
                reason="reference_removed",
                description_placeholders={"entity_id": removed},
            )
        if self._cfg[CONF_ENTITY_TYPE] in _VIRTUAL_LIGHT_TYPES:
            if _light_members_create_cycle(self.hass, self._entry, data[CONF_LIGHTS]):
                return self.async_abort(reason="light_member_cycle")
            if _shared_lights(
                self.hass, data[CONF_LIGHTS], own_entry_id=self._entry.entry_id
            ):
                return self.async_abort(reason="light_shared")
            if _groups_with_virtual_lights(self.hass, data[CONF_LIGHTS]):
                return self.async_abort(reason="light_group_virtual")
            stored = self._cfg.get(CONF_LIGHTS, [])
            if wrapped := _new_wrapped_lights(
                self.hass, data[CONF_LIGHTS], [*stored, *self._wrapped_confirmed]
            ):
                self._wrapped_pending = {"lights": wrapped, "data": data}
                return _show_wrapped_lights(self, wrapped)
            # As stored now: another may have been picked since the form opened.
            data = _with_existing_presets(self.hass, data, _entry_settings(self._entry))
        name = data[CONF_NAME]
        if name != self._entry.title:
            self.hass.config_entries.async_update_entry(
                self._entry, title=name, options=data
            )
        return self.async_create_entry(title=name, data=data)

    async def async_step_confirm_wrapped_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Save once the wrapped-lights step is submitted."""
        pending = self._wrapped_pending
        self._wrapped_confirmed.extend(pending["lights"])
        if self._cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT:
            return await self._finish_scheduled_light()
        data = pending["data"]
        placeholders: dict[str, str] = {}
        # An occupancy timeout or a keep-on group may have changed meanwhile.
        if errors := _stale_light_settings(
            self.hass,
            {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT, **data},
            placeholders,
            self._keep_on_exclusions(),
        )[1]:
            return self._show_light_form(_nest_light(data), errors, placeholders)
        return self._finish(data)

    def _save_preset(self, settings: dict[str, Any]) -> config_entries.FlowResult:
        """Store the preset's edited settings."""
        return self._finish(settings)

    def _preset_in_use_section(self) -> dict:
        """Return the section that says which settings preset the light uses, if any."""
        if chosen_preset(self.hass, self._entry) is None:
            return {}
        return {
            vol.Optional(SECTION_PRESET_IN_USE): section(
                vol.Schema({}), {"collapsed": False}
            )
        }

    def _with_preset_in_use(self, placeholders: dict[str, str] | None) -> dict:
        """Add the name that the section above shows to a form's placeholders."""
        preset = chosen_preset(self.hass, self._entry)
        name = (
            {}
            if preset is None
            else {"chosen_preset": _entry_settings(preset)[CONF_NAME]}
        )
        return {**(placeholders or {}), **name}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Route to the edit step matching the entry's entity type."""
        return await {
            ENTITY_TYPE_OCCUPANCY: self.async_step_occupancy,
            ENTITY_TYPE_COMBINED_OCCUPANCY: self.async_step_combined_occupancy,
            ENTITY_TYPE_ILLUMINANCE: self.async_step_illuminance,
            ENTITY_TYPE_SCHEDULE: self.async_step_schedule,
            ENTITY_TYPE_COMBINED_SCHEDULE: self.async_step_combined_schedule,
            ENTITY_TYPE_LIGHT: self.async_step_light,
            ENTITY_TYPE_SCHEDULED_LIGHT: self.async_step_scheduled_light,
            ENTITY_TYPE_LIGHT_PRESET: self._preset_first_form,
            ENTITY_TYPE_REMOTE: self.async_step_remote,
        }[self._cfg[CONF_ENTITY_TYPE]]()

    # ------------------------------------------------------------------
    # Occupancy
    # ------------------------------------------------------------------

    async def async_step_occupancy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a Virtual Occupancy Sensor's settings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(
                self.hass, _flatten_sections(user_input, _OCCUPANCY_SECTIONS)
            )
            errors = _validate_occupancy_source(
                self.hass, flat, _entry_entity_ids(self.hass, self._entry)
            )
            errors.update(_validate_name(flat))
            if not errors:
                # A raised occupancy timeout must not outgrow any virtual light
                # that references this sensor (directly or through a combined sensor).
                min_light = _min_referencing_turn_off_timeout(
                    self.hass, self._entry.entry_id
                )
                if (
                    min_light is not None
                    and int(flat[CONF_OCCUPANCY_TIMEOUT]) > min_light
                ):
                    errors[CONF_OCCUPANCY_TIMEOUT] = "occupancy_timeout_too_long"
                else:
                    return self._finish(flat)

        cfg = self._cfg
        source_exclusions = _molight_occupancy_sensor_ids(self.hass)
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                vol.Required(
                    CONF_OCCUPANCY_SOURCE, default=cfg.get(CONF_OCCUPANCY_SOURCE)
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="binary_sensor",
                        device_class=["occupancy", "motion", "presence"],
                        exclude_entities=source_exclusions,
                        multiple=False,
                    )
                ),
                **_occupancy_setting_fields(),
            }
        )
        return self.async_show_form(
            step_id="occupancy",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or _nest_sections(cfg, _OCCUPANCY_SECTIONS)
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Combined Occupancy
    # ------------------------------------------------------------------

    async def async_step_combined_occupancy(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a Virtual Combined Occupancy Sensor's settings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = _current_entity_ids(self.hass, user_input)
            errors = _validate_name(user_input)
            if not user_input.get(CONF_TRIGGER_SENSORS):
                errors[CONF_TRIGGER_SENSORS] = "trigger_sensors_required"
            elif role_errors := _validate_combined_occupancy_roles(user_input):
                errors.update(role_errors)
            elif not errors:
                # The new constituent set must not outgrow any light that references it:
                # the combined sensor's effective occupancy timeout is the max
                # across its constituents.
                constituents = user_input.get(
                    CONF_TRIGGER_SENSORS, []
                ) + user_input.get(CONF_MAINTAIN_SENSORS, [])
                if _combined_creates_cycle(self.hass, self._entry, constituents):
                    errors["base"] = "combined_occupancy_cycle"
                else:
                    timeouts = [
                        t
                        for e in constituents
                        if (t := _effective_occupancy_timeout(self.hass, e)) is not None
                    ]
                    min_light = _min_referencing_turn_off_timeout(
                        self.hass, self._entry.entry_id
                    )
                    if timeouts and min_light is not None and max(timeouts) > min_light:
                        errors["base"] = "combined_occupancy_timeout_too_long"
                    else:
                        return self._finish(user_input)

        cfg = self._cfg
        cycle_exclusions = _combined_cycle_candidates(self.hass, self._entry)
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                vol.Required(
                    CONF_TRIGGER_SENSORS,
                    default=cfg.get(CONF_TRIGGER_SENSORS, []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        integration=DOMAIN,
                        device_class="occupancy",
                        exclude_entities=cycle_exclusions,
                        multiple=True,
                    )
                ),
                # Suggested value, not a default: a default would refill a
                # submission that omits the emptied field, making the last
                # maintain sensor impossible to clear.
                vol.Optional(CONF_MAINTAIN_SENSORS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        integration=DOMAIN,
                        device_class="occupancy",
                        exclude_entities=cycle_exclusions,
                        multiple=True,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="combined_occupancy",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or cfg),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Illuminance
    # ------------------------------------------------------------------

    async def async_step_illuminance(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a Virtual Illuminance Sensor's settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_illuminance_band(user_input)
            errors.update(_validate_name(user_input))
            if not errors:
                return self._finish(user_input)

        cfg = self._cfg
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                vol.Required(
                    CONF_ILLUMINANCE_SOURCE,
                    default=cfg.get(CONF_ILLUMINANCE_SOURCE),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        device_class="illuminance", multiple=False
                    )
                ),
                **_illuminance_setting_fields(),
            }
        )
        return self.async_show_form(
            step_id="illuminance",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or cfg),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Schedule
    # ------------------------------------------------------------------

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose the definition used by a Virtual Schedule Sensor."""
        if user_input is not None:
            self._schedule_definition = user_input[CONF_SCHEDULE_DEFINITION]
            return await (
                self.async_step_schedule_source()
                if self._schedule_definition == SCHEDULE_DEFINITION_BINARY_SENSOR
                else self.async_step_schedule_time()
            )
        return self.async_show_form(
            step_id="schedule",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SCHEDULE_DEFINITION, default=self._schedule_definition
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=SCHEDULE_DEFINITIONS,
                            translation_key=CONF_SCHEDULE_DEFINITION,
                        )
                    )
                }
            ),
        )

    async def async_step_schedule_time(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a time-window Virtual Schedule Sensor."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_name(user_input)
            window = _window_from_input(user_input)
            if window is None:
                errors["base"] = (
                    "window_incomplete"
                    if _window_input_provided(user_input)
                    else "window_required"
                )
            elif _offset_without_sun(user_input):
                errors["base"] = "offset_requires_sun"
            elif not window_ever_opens(self.hass, window):
                errors["base"] = "window_never_opens"
            elif not errors:
                return self._finish(
                    {
                        CONF_NAME: user_input[CONF_NAME],
                        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_TIME,
                        CONF_SCHEDULE_INVERT: user_input.get(
                            CONF_SCHEDULE_INVERT, False
                        ),
                        CONF_TIME_WINDOWS: [window],
                    }
                )

        cfg = self._cfg
        first = (cfg.get(CONF_TIME_WINDOWS) or [None])[0]
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                **_schedule_edge_fields(),
                vol.Optional(
                    CONF_SCHEDULE_INVERT,
                    default=cfg.get(CONF_SCHEDULE_INVERT, False),
                ): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="schedule_time",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or _window_suggested(first)
            ),
            errors=errors,
        )

    async def async_step_schedule_source(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a binary sensor schedule."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _current_entity_ids(self.hass, user_input)
            errors = _validate_name(user_input)
            source = user_input.get(CONF_SCHEDULE_SOURCE)
            if _schedule_source_is_molight_schedule(self.hass, source):
                errors[CONF_SCHEDULE_SOURCE] = "schedule_source_molight_schedule"
            elif source and _sensors_depend_on(
                self.hass, [source], _entry_entity_ids(self.hass, self._entry)
            ):
                errors[CONF_SCHEDULE_SOURCE] = "schedule_source_cycle"
            if not errors:
                return self._finish(
                    {
                        CONF_NAME: user_input[CONF_NAME],
                        CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
                        CONF_SCHEDULE_SOURCE: source,
                        CONF_SCHEDULE_INVERT: user_input.get(
                            CONF_SCHEDULE_INVERT, False
                        ),
                    }
                )

        cfg = self._cfg
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                vol.Required(
                    CONF_SCHEDULE_SOURCE, default=cfg.get(CONF_SCHEDULE_SOURCE)
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=_SCHEDULE_SOURCE_DOMAINS,
                        exclude_entities=_molight_schedule_sensor_ids(self.hass),
                        multiple=False,
                    )
                ),
                vol.Optional(
                    CONF_SCHEDULE_INVERT,
                    default=cfg.get(CONF_SCHEDULE_INVERT, False),
                ): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="schedule_source",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or cfg),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Combined Schedule
    # ------------------------------------------------------------------

    async def async_step_combined_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a Virtual Combined Schedule Sensor."""
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = _current_entity_ids(self.hass, user_input)
            inputs = user_input.get(CONF_SCHEDULE_INPUTS, [])
            errors = _validate_combined_schedule_inputs(self.hass, inputs)
            errors.update(_validate_name(user_input))
            if not errors and _combined_creates_cycle(self.hass, self._entry, inputs):
                errors["base"] = "combined_schedule_cycle"
            if not errors:
                return self._finish(user_input)

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=self._cfg[CONF_NAME]): str,
                **_combined_schedule_fields(
                    self.hass, _combined_cycle_candidates(self.hass, self._entry)
                ),
            }
        )
        return self.async_show_form(
            step_id="combined_schedule",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._cfg
            ),
            errors=errors,
        )

    # ------------------------------------------------------------------
    # regular Virtual Light
    # ------------------------------------------------------------------

    async def async_step_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a regular Virtual Light's settings."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_light(user_input))
            if not flat.get(CONF_LIGHTS):
                errors[CONF_LIGHTS] = "lights_required"
            else:
                errors = _validate_turn_off_timeout(self.hass, flat)
                errors.update(_validate_match_schedule_after_restart(flat))
                if _light_members_create_cycle(
                    self.hass, self._entry, flat[CONF_LIGHTS]
                ):
                    errors[CONF_LIGHTS] = "light_member_cycle"
                elif _shared_lights(
                    self.hass, flat[CONF_LIGHTS], own_entry_id=self._entry.entry_id
                ):
                    errors[CONF_LIGHTS] = "light_shared"
                elif _groups_with_virtual_lights(self.hass, flat[CONF_LIGHTS]):
                    errors[CONF_LIGHTS] = "light_group_virtual"
            errors.update(
                _validate_keep_on_entities(
                    self.hass,
                    flat,
                    self._keep_on_exclusions(),
                    flat.get(CONF_LIGHTS, []),
                )
            )
            errors.update(
                _validate_offered_presets(
                    self.hass,
                    flat,
                    self._keep_on_exclusions(),
                    flat.get(CONF_LIGHTS, []),
                    placeholders,
                )
            )
            errors.update(_validate_name(flat))
            errors.update(_validate_stage_transitions(flat))
            errors.update(_validate_colors(flat))
            errors.update(
                _validate_transition_support(self.hass, flat, flat.get(CONF_LIGHTS, []))
            )
            errors.update(
                _validate_color_support(self.hass, flat, flat.get(CONF_LIGHTS, []))
            )
            errors.update(
                _validate_brightness_support(self.hass, flat, flat.get(CONF_LIGHTS, []))
            )
            if not _schedule_sensor_is_allowed(
                self.hass,
                flat.get(CONF_SCHEDULE_SENSOR),
                legacy_entity=self._cfg.get(CONF_SCHEDULE_SENSOR),
            ):
                errors["base"] = "schedule_sensor_not_schedule"
            if not errors:
                errors = await _validate_triggers(self.hass, flat, placeholders)
            if not errors:
                if flat.get(CONF_TURN_ON_SELECTION_ENTITIES):
                    self._light_pending = {"flat": flat}
                    return await self.async_step_light_selection()
                _validate_turn_on_selection(self.hass, flat)
                return self._finish(_clean_optional_values(flat))
        return self._show_light_form(user_input, errors, placeholders)

    def _show_light_form(
        self,
        values: dict[str, Any] | None,
        errors: dict[str, str],
        placeholders: dict[str, str] | None = None,
    ) -> config_entries.FlowResult:
        """Render the light's options form: the input, else the entry settings."""
        cfg = self._cfg
        # Entry settings are applied as suggested values (not defaults) so the
        # optional fields (sensor references, brightness/transition overrides) can
        # be cleared back to blank once given a value.
        schema = vol.Schema(
            {
                **self._preset_in_use_section(),
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                vol.Required(
                    CONF_LIGHTS, default=cfg.get(CONF_LIGHTS, [])
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="light",
                        exclude_entities=_picker_exclusions(
                            sorted(
                                {
                                    *_light_member_cycle_candidates(
                                        self.hass, self._entry
                                    ),
                                    *_member_picker_exclusions(self.hass, self._entry),
                                }
                            ),
                            cfg.get(CONF_LIGHTS),
                        ),
                        multiple=True,
                    )
                ),
                **_light_setting_fields(
                    self.hass,
                    with_presets=True,
                    legacy_schedule=cfg.get(CONF_SCHEDULE_SENSOR),
                    keep_on_exclusions=_picker_exclusions(
                        _keep_on_picker_exclusions(
                            self.hass,
                            self._keep_on_exclusions(),
                            cfg.get(CONF_LIGHTS, []),
                        ),
                        cfg.get(CONF_KEEP_ON_ENTITIES),
                    ),
                ),
            }
        )
        return self.async_show_form(
            step_id="light",
            data_schema=self.add_suggested_values_to_schema(
                schema, _with_existing_presets(self.hass, values or _nest_light(cfg))
            ),
            errors=errors,
            description_placeholders=self._with_preset_in_use(placeholders),
        )

    async def async_step_light_selection(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit the option source entity and fixed/fallback option."""
        if self._preset_type is not None:
            return await self._preset_light_selection(user_input)
        flat = dict(self._light_pending["flat"])
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            flat.update(user_input)
            flat = _current_entity_ids(self.hass, flat)
            errors = _validate_turn_on_selection(self.hass, flat)
            if not errors and (
                errors := _stale_light_settings(
                    self.hass,
                    {CONF_ENTITY_TYPE: ENTITY_TYPE_LIGHT, **flat},
                    placeholders,
                    self._keep_on_exclusions(),
                )[1]
            ):
                # An occupancy timeout or keep-on group changed with this step open.
                return self._show_light_form(_nest_light(flat), errors, placeholders)
            if not errors:
                return self._finish(_clean_optional_values(flat))

        return _show_light_selection(
            self,
            flat[CONF_TURN_ON_SELECTION_ENTITIES],
            self._light_selection_values,
            user_input,
            errors,
        )

    # ------------------------------------------------------------------
    # Virtual Scheduled Light
    # ------------------------------------------------------------------

    async def async_step_scheduled_light(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit the shared identity, member lights and schedule."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            user_input = _current_entity_ids(self.hass, user_input)
            user_input.pop(SECTION_PRESET_IN_USE, None)
            errors = _validate_name(user_input)
            if not user_input.get(CONF_LIGHTS):
                errors[CONF_LIGHTS] = "lights_required"
            elif _light_members_create_cycle(
                self.hass, self._entry, user_input[CONF_LIGHTS]
            ):
                errors[CONF_LIGHTS] = "light_member_cycle"
            elif _shared_lights(
                self.hass, user_input[CONF_LIGHTS], own_entry_id=self._entry.entry_id
            ):
                errors[CONF_LIGHTS] = "light_shared"
            elif _groups_with_virtual_lights(self.hass, user_input[CONF_LIGHTS]):
                errors[CONF_LIGHTS] = "light_group_virtual"
            if not _schedule_sensor_is_allowed(
                self.hass,
                user_input.get(CONF_SCHEDULE_SENSOR),
                legacy_entity=self._cfg.get(CONF_SCHEDULE_SENSOR),
            ):
                errors[CONF_SCHEDULE_SENSOR] = "schedule_sensor_not_schedule"
            errors.update(
                _validate_offered_presets(
                    self.hass,
                    user_input,
                    self._keep_on_exclusions(),
                    user_input.get(CONF_LIGHTS, []),
                    placeholders,
                )
            )
            if not errors:
                self._scheduled_light_shared = dict(user_input)
                return await self.async_step_scheduled_light_outside()
        return self._show_scheduled_light_form(user_input, errors, placeholders)

    def _show_scheduled_light_form(
        self,
        values: dict[str, Any] | None,
        errors: dict[str, str],
        placeholders: dict[str, str],
    ) -> config_entries.FlowResult:
        """Render the shared first form: the input, else the entry settings."""
        cfg = self._cfg
        schema = vol.Schema(
            {
                **self._preset_in_use_section(),
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                vol.Required(
                    CONF_LIGHTS, default=cfg.get(CONF_LIGHTS, [])
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="light",
                        exclude_entities=_picker_exclusions(
                            sorted(
                                {
                                    *_light_member_cycle_candidates(
                                        self.hass, self._entry
                                    ),
                                    *_member_picker_exclusions(self.hass, self._entry),
                                }
                            ),
                            cfg.get(CONF_LIGHTS),
                        ),
                        multiple=True,
                    )
                ),
                vol.Required(
                    CONF_SCHEDULE_SENSOR, default=cfg.get(CONF_SCHEDULE_SENSOR)
                ): _schedule_sensor_selector(
                    self.hass, legacy_entity=cfg.get(CONF_SCHEDULE_SENSOR)
                ),
                vol.Required(
                    CONF_SCHEDULE_END_ACTION,
                    default=cfg.get(
                        CONF_SCHEDULE_END_ACTION, DEFAULT_SCHEDULE_END_ACTION
                    ),
                ): _schedule_end_action_selector(),
                **_settings_presets_field(self.hass),
            }
        )
        return self.async_show_form(
            step_id="scheduled_light",
            data_schema=self.add_suggested_values_to_schema(
                schema, _with_existing_presets(self.hass, values or cfg)
            ),
            errors=errors,
            description_placeholders=self._with_preset_in_use(placeholders),
        )

    def _scheduled_light_defaults(self, settings_set: str) -> dict[str, Any] | None:
        """Editing starts each settings set from the entry settings."""
        return self._cfg.get(settings_set, {})

    async def _finish_scheduled_light(self) -> config_entries.FlowResult:
        """Store both settings sets as the entry's complete options."""
        data = {**self._scheduled_light_shared, **self._scheduled_light_settings}
        placeholders: dict[str, str] = {}
        settings_set, errors = _stale_light_settings(
            self.hass,
            {CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULED_LIGHT, **data},
            placeholders,
            self._keep_on_exclusions(),
        )
        if errors and settings_set is None:
            return self._show_scheduled_light_form(
                self._scheduled_light_shared, errors, placeholders
            )
        if errors:
            # An occupancy timeout or keep-on group changed while a later step was open.
            return self._show_scheduled_light_settings_set_form(
                settings_set, None, errors
            )
        return self._finish(data)

    # ------------------------------------------------------------------
    # Virtual Remote
    # ------------------------------------------------------------------

    async def async_step_remote(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Edit a Virtual Remote entry's settings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _current_entity_ids(self.hass, _flatten_remote(user_input))
            errors = _validate_remote(self.hass, flat)
            errors.update(_validate_name(flat))
            if not errors:
                clean = {k: v for k, v in flat.items() if v not in (None, [])}
                return self._finish(clean)

        cfg = self._cfg
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg[CONF_NAME]): str,
                **_remote_top_fields(),
                **_remote_setting_fields(),
            }
        )
        return self.async_show_form(
            step_id="remote",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or _nest_remote(cfg)
            ),
            errors=errors,
        )
