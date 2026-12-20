"""Constants for the MoLight integration."""

DOMAIN = "molight"

SERVICE_EXTEND_TIMER = "extend_timer"
ATTR_DURATION = "duration"

# Config entry version; 2 renamed the settings keys after their field labels.
CONFIG_ENTRY_VERSION = 2
# Minor version; 2 made the turn-on selection entity a list under a plural key, 3
# renamed the mirror schedule's definition from binary_sensor to mirror.
CONFIG_ENTRY_MINOR_VERSION = 3

# Union of every platform below and the Settings Preset picker's, which only a light
# that offers presets has; the fallback for an unrecognized entity type.
PLATFORMS = ["binary_sensor", "event", "light", "select", "sensor", "switch"]

# Entity type stored in config entry data
ENTITY_TYPE_OCCUPANCY = "occupancy"
ENTITY_TYPE_COMBINED_OCCUPANCY = "combined_occupancy"
ENTITY_TYPE_ILLUMINANCE = "illuminance"
ENTITY_TYPE_SCHEDULE = "schedule"
ENTITY_TYPE_COMBINED_SCHEDULE = "combined_schedule"
ENTITY_TYPE_LIGHT = "light"
ENTITY_TYPE_SCHEDULED_LIGHT = "scheduled_light"
ENTITY_TYPE_REMOTE = "remote"
ENTITY_TYPE_LIGHT_PRESET = "light_preset"

ENTITY_TYPES = [
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    ENTITY_TYPE_REMOTE,
    ENTITY_TYPE_LIGHT_PRESET,
]

# Forwarding only the platforms an entry actually uses avoids setting up (and
# immediately returning from) the other three on every sensor entry.
PLATFORMS_BY_ENTITY_TYPE = {
    ENTITY_TYPE_OCCUPANCY: ["binary_sensor", "event"],
    ENTITY_TYPE_COMBINED_OCCUPANCY: ["binary_sensor", "event"],
    ENTITY_TYPE_ILLUMINANCE: ["binary_sensor"],
    ENTITY_TYPE_SCHEDULE: ["binary_sensor"],
    ENTITY_TYPE_COMBINED_SCHEDULE: ["binary_sensor"],
    ENTITY_TYPE_LIGHT: ["light", "switch", "event"],
    ENTITY_TYPE_SCHEDULED_LIGHT: ["light", "switch", "event"],
    ENTITY_TYPE_REMOTE: ["sensor"],
    ENTITY_TYPE_LIGHT_PRESET: [],
}

# The model of each entity type's device. A preset has no entities, and no device.
DEVICE_MODELS = {
    ENTITY_TYPE_OCCUPANCY: "Virtual Occupancy Sensor",
    ENTITY_TYPE_COMBINED_OCCUPANCY: "Virtual Combined Occupancy Sensor",
    ENTITY_TYPE_ILLUMINANCE: "Virtual Illuminance Sensor",
    ENTITY_TYPE_SCHEDULE: "Virtual Schedule Sensor",
    ENTITY_TYPE_COMBINED_SCHEDULE: "Virtual Combined Schedule Sensor",
    ENTITY_TYPE_LIGHT: "Virtual Light",
    ENTITY_TYPE_SCHEDULED_LIGHT: "Virtual Scheduled Light",
    ENTITY_TYPE_REMOTE: "Virtual Remote",
}

# --- Shared entry settings keys ---
CONF_ENTITY_TYPE = "entity_type"
CONF_NAME = "name"
# Optional explicit object_id for the entity this entry creates, applied as a
# suggested object_id at first registration (HA still uniquifies with _2 on a
# clash). Absent = derive the entity_id from the name, as usual. Immutable, so
# it lives only in entry.data and is never edited by the options flow; read it
# straight from entry.data (entry_settings would drop it once options exist).
CONF_ENTITY_ID = "entity_id"

# Discovery filter step, shown before the entity checklist: optional area and
# label multiselects narrow the candidates (an entity matches through its own
# registry assignment or its device's), and the Pre-select all matches field
# decides whether the checklist starts with everything checked (bulk-add) or
# nothing (pick a few). None of these are stored on created entries.
CONF_FILTER_AREAS = "filter_areas"
CONF_FILTER_LABELS = "filter_labels"
CONF_PRESELECT_ALL = "preselect_all"

# Multiselect field in the discovery config-flow steps: the real entities the
# user picked to wrap in virtual entities (created with defaults).
CONF_SELECTED_ENTITIES = "selected_entities"
# Optional text prepended/appended to each discovered entity, applied verbatim
# (so include your own separator, e.g. a trailing/leading space). The affix
# target selects what it shapes: the friendly name, or the entity_id only
# (leaving the name identical to the wrapped entity).
CONF_AFFIX_PREFIX = "affix_prefix"
CONF_AFFIX_SUFFIX = "affix_suffix"
CONF_AFFIX_TARGET = "affix_target"
AFFIX_TARGET_ENTITY_ID = "entity_id"
AFFIX_TARGET_NAME = "name"
AFFIX_TARGETS = [AFFIX_TARGET_ENTITY_ID, AFFIX_TARGET_NAME]

# The "Assign a sensor to several lights" steps: assign one virtual sensor to
# many regular Virtual Lights at once. The chosen sensor and (for occupancy) its
# role are picked first; the second step lists all regular Virtual Lights, pre-selecting
# those that already reference the sensor. The submitted set is the source of truth:
# deselecting a pre-selected light removes the reference.
CONF_ASSIGN_SENSOR = "assign_sensor"  # the virtual sensor entity_id to assign
CONF_ASSIGN_ROLE = "assign_role"  # occupancy only: occupancy vs maintain
CONF_ASSIGN_LIGHTS = "assign_lights"  # regular Virtual Light entity_ids to assign
CONF_CONVERT_LIGHTS = "convert_lights"  # virtual light entity_ids to convert
CONF_CONFIRM_CONVERSION = "confirm_conversion"
ASSIGN_ROLE_OCCUPANCY = "occupancy"
ASSIGN_ROLE_MAINTAIN = "maintain"
ASSIGN_ROLES = [ASSIGN_ROLE_OCCUPANCY, ASSIGN_ROLE_MAINTAIN]

# --- Virtual Occupancy Sensor (one real sensor) ---
CONF_OCCUPANCY_SOURCE = "occupancy_source"  # the real binary_sensor
# latest_occupied_time is computed as last_off minus this timeout
CONF_OCCUPANCY_TIMEOUT = "occupancy_timeout"
DEFAULT_OCCUPANCY_TIMEOUT = 120
# A visit whose on-duration exceeds the timeout by no more than this many
# seconds contained exactly one instantaneous detection (the sensor never
# re-triggered during its hold time), almost always a false detection.
# Such visits don't advance latest_occupied_time and are counted in the
# false_detection_count attribute. 0 disables classification.
CONF_FALSE_DETECTION_GRACE = "false_detection_grace"
DEFAULT_FALSE_DETECTION_GRACE = 3
# When the source sensor is unavailable/unknown for this many seconds while
# occupied, treat it as occupancy having cleared (the room may
# still be occupied, so the clear is flagged via last_clear_unavailable and
# never classified as a false detection). latest_occupied_time is advanced
# to the dropout moment immediately. 0 disables; occupancy then keeps its
# last known value for as long as the source is unavailable.
CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT = "clear_after_unavailable_timeout"
DEFAULT_CLEAR_AFTER_UNAVAILABLE_TIMEOUT = 60

# --- Virtual Combined Occupancy Sensor ---
# trigger_sensors: any one going ON starts occupancy
CONF_TRIGGER_SENSORS = "trigger_sensors"
# maintain_sensors: extend occupancy once started, but cannot start it
CONF_MAINTAIN_SENSORS = "maintain_sensors"

# --- Virtual Illuminance Sensor ---
CONF_ILLUMINANCE_SOURCE = "illuminance_source"  # the real sensor
CONF_ILLUMINANCE_THRESHOLD = "illuminance_threshold"  # on = value >= threshold (bright)
DEFAULT_ILLUMINANCE_THRESHOLD = 10.0
# Hysteresis band (lx) around the threshold: becomes bright at
# threshold + hysteresis, dark below threshold - hysteresis; readings inside
# the band hold the current state. 0 = plain comparator.
CONF_ILLUMINANCE_HYSTERESIS = "illuminance_hysteresis"
DEFAULT_ILLUMINANCE_HYSTERESIS = 0.0

# --- Virtual Schedule Sensor ---
# A schedule is either calculated from time windows or mirrors a source binary
# sensor or Schedule helper. Existing entries predate the discriminator and are
# therefore treated as time-window schedules when this key is absent.
CONF_SCHEDULE_DEFINITION = "schedule_definition"
SCHEDULE_DEFINITION_TIME = "time"
SCHEDULE_DEFINITION_MIRROR = "mirror"
# Its value before entry version 2.3, which an entry not migrated yet still has.
SCHEDULE_DEFINITION_MIRROR_BEFORE_2_3 = "binary_sensor"
SCHEDULE_DEFINITIONS = [
    SCHEDULE_DEFINITION_TIME,
    SCHEDULE_DEFINITION_MIRROR,
]
CONF_SCHEDULE_SOURCE = "schedule_source"
CONF_SCHEDULE_INVERT = "schedule_invert"
# List of {"start": <edge>, "end": <edge>} dicts. An edge is a dict:
#   {"time": "HH:MM", "sun": "sunset"|"sunrise", "offset": <minutes>,
#    "combine": "latest"|"earliest"}
# with at least one of time/sun present. offset shifts the sun event
# (negative = before it). When both time and sun are present, combine picks
# which wins (e.g. start at the later of sunset-15min and 21:00).
CONF_TIME_WINDOWS = "time_windows"
EDGE_TIME = "time"
EDGE_SUN = "sun"
EDGE_OFFSET = "offset"
EDGE_COMBINE = "combine"
COMBINE_LATEST = "latest"
COMBINE_EARLIEST = "earliest"
SUN_EVENTS = ["sunset", "sunrise"]

# --- Virtual Combined Schedule Sensor ---
# Combines MoLight schedules with any/all logic; nested combined schedules are
# expanded down to plain ones rather than read by state.
CONF_SCHEDULE_INPUTS = "schedule_inputs"
CONF_SCHEDULE_OPERATOR = "schedule_operator"
SCHEDULE_OPERATOR_ANY = "any"
SCHEDULE_OPERATOR_ALL = "all"
SCHEDULE_OPERATORS = [SCHEDULE_OPERATOR_ANY, SCHEDULE_OPERATOR_ALL]
DEFAULT_SCHEDULE_OPERATOR = SCHEDULE_OPERATOR_ANY

# --- regular Virtual Light and Virtual Scheduled Light ---
CONF_LIGHTS = "lights"  # list of real light entity_ids
# A Virtual Scheduled Light keeps its shared identity/member lights/schedule at the
# entry's top level and stores two complete Virtual Light settings sets.
# The schedule's binary state selects outside (off) vs inside (on).
CONF_OUTSIDE_SCHEDULE_SETTINGS = "outside_schedule_settings"
CONF_INSIDE_SCHEDULE_SETTINGS = "inside_schedule_settings"
# State attribute naming the settings set a Virtual Scheduled Light is
# currently using; also what it restores from while the schedule is unreadable.
ATTR_ACTIVE_SETTINGS = "active_settings"
ACTIVE_SETTINGS_OUTSIDE = "outside_schedule"
ACTIVE_SETTINGS_INSIDE = "inside_schedule"
# Seconds, None for no timer; >= occupancy_timeout.
CONF_TURN_OFF_TIMEOUT = "turn_off_timeout"
DEFAULT_TURN_OFF_TIMEOUT = 300
# Brightness (percent, 1-100) applied when the light is turned on
# *automatically* (by occupancy, a door opening, a turn-on trigger, illuminance
# going dark, or a schedule window). Manual turn-ons are never affected (they
# keep whatever brightness the person or last state set). Blank = don't set a
# brightness on automatic turn-ons either (the real lights use their own
# last/default).
CONF_AUTO_ON_BRIGHTNESS = "auto_on_brightness"
# Optional color applied when the light is turned on *automatically*, exactly
# like auto_on_brightness (manual turn-ons are never affected).
# At most one may be set (the config/options flows enforce it):
#   auto_on_color_temp: white color temperature in Kelvin
#   auto_on_rgb_color:  an [r, g, b] color
# Members that can't show the color get only the brightness; Home Assistant
# filters/converts color parameters per real light.
CONF_AUTO_ON_COLOR_TEMP = "auto_on_color_temp"
CONF_AUTO_ON_RGB_COLOR = "auto_on_rgb_color"
# A Virtual Scheduled Light's inside-schedule settings can stay at a standby
# brightness instead of turning off: an off light comes on at it on switching to those
# settings, and a finished timer drops back to it rather than off.
# The brightness (percent, 1-100) enables standby; the optional color is one
# of a color temperature or an [r, g, b], like the auto-on color.
CONF_STANDBY_BRIGHTNESS = "standby_brightness"
CONF_STANDBY_COLOR_TEMP = "standby_color_temp"
CONF_STANDBY_RGB_COLOR = "standby_rgb_color"
STANDBY_KEYS = (
    CONF_STANDBY_BRIGHTNESS,
    CONF_STANDBY_COLOR_TEMP,
    CONF_STANDBY_RGB_COLOR,
)
# State attribute: a manual off keeps standby off until the next schedule
# boundary. Restored so a restart inside the same window keeps it.
ATTR_STANDBY_SUPPRESSED = "standby_suppressed"
# State attribute: a schedule boundary ended the last manual off. Restored
# so a restart does not bring that off back.
ATTR_MANUAL_OFF_CLEARED = "manual_off_cleared"
# Optional select entities and option applied immediately before MoLight turns an
# off virtual light on. This is intentionally generic rather than WLED-specific:
# WLED presets are exposed as select entities, and the same mechanism works for
# any integration with a select-backed scene/preset. Both keys must be present;
# absent = no turn-on selection. Physical member-light turn-ons are not affected.
# The option goes to the first listed entity that offers it.
CONF_TURN_ON_SELECTION_ENTITIES = "turn_on_selection_entities"
CONF_TURN_ON_SELECTION_OPTION = "turn_on_selection_option"
# Optional select/input_select whose current state supplies the option at
# turn-on time. When it is missing, unavailable, unknown, or not offered by
# any turn-on selection entity, turn_on_selection_option is used as the
# fixed/fallback option.
CONF_TURN_ON_SELECTION_SOURCE_ENTITY = "turn_on_selection_source_entity"
# When occupancy clears and the sensor flags the visit as a false detection,
# lights that were lit BY that visit turn off after this short delay instead
# of the turn-off timer. Lights turned on manually are never affected.
CONF_FALSE_OFF_DELAY = "false_detection_off_delay"
DEFAULT_FALSE_OFF_DELAY = 5
# Off warning sequence before an automatic turn-off. When the turn-off
# timer finishes the light can flag the impending off before turning off:
#   EFFECT: the effect stage (a blink/dip to effect_brightness), shown
#           for effect_duration seconds. effect_brightness is a percent 0-100
#           where 0 blinks the real lights fully off.
#   WARN:   the warn stage, at warn_brightness for warn_duration seconds, then
#           the lights turn off. warn_brightness is an optional percent 1-100;
#           blank = keep whatever brightness was in effect before the warning.
# Each stage is skipped when its duration is 0 (both default 0 = feature off,
# so the light turns straight off exactly as before). Any re-trigger during
# either stage (occupancy, a manual on, a dim, ...) cancels it and
# behaves as if the turn-off timer were still running, restoring the brightness.
CONF_EFFECT_DURATION = "effect_duration"
DEFAULT_EFFECT_DURATION = 0
CONF_EFFECT_BRIGHTNESS = "effect_brightness"
DEFAULT_EFFECT_BRIGHTNESS = 0
CONF_WARN_DURATION = "warn_duration"
DEFAULT_WARN_DURATION = 0
CONF_WARN_BRIGHTNESS = "warn_brightness"
# Optional colors for the effect and warn stages, e.g. a red warn stage is
# much harder to miss than a dim. Like the auto-on color, each stage takes a
# color temperature (Kelvin) OR an [r, g, b] color (mutually exclusive keys,
# enforced by the config/options flows), so color-temperature-only bulbs can show
# a color too. Color-capable members show the color; brightness-only members just
# show the stage brightness. An effect color requires effect_brightness > 0 (a blink
# fully off has no color to show; enforced by the config/options flows). Any
# re-trigger restores the pre-warning brightness AND color.
CONF_EFFECT_COLOR_TEMP = "effect_color_temp"
CONF_EFFECT_RGB_COLOR = "effect_rgb_color"
CONF_WARN_COLOR_TEMP = "warn_color_temp"
CONF_WARN_RGB_COLOR = "warn_rgb_color"
# Optional transition settings (seconds), sent with the service calls the
# virtual light makes itself. Blank/0 = no transition attribute is sent
# (the real lights use their own default).
#   auto_on_transition:   automatic turn-ons only (occupancy, a door opening,
#                         a turn-on trigger, illuminance going dark, a schedule
#                         window start); manual turn-ons are untouched.
#   auto_off_transition:  automatic turn-offs (the timer finishing, false-detection
#                         off delay, bright-forces-off, schedule window end) and a
#                         turn-off trigger's off; any other manual off is untouched.
#   effect_transition:    fade into the effect stage's brightness.
#   warn_transition:      fade into the warn stage's brightness.
# A stage transition must fit inside its stage: effect_transition <= effect_duration
# and warn_transition <= warn_duration (enforced by the config/options flows,
# which also rejects a transition on a disabled stage since its duration is 0).
CONF_AUTO_ON_TRANSITION = "auto_on_transition"
CONF_AUTO_OFF_TRANSITION = "auto_off_transition"
CONF_EFFECT_TRANSITION = "effect_transition"
CONF_WARN_TRANSITION = "warn_transition"
# Optional references to virtual entities (entity_ids).
CONF_OCCUPANCY_SENSOR = "occupancy_sensor"
CONF_ILLUMINANCE_SENSOR = "illuminance_sensor"
# What turns the light on for occupancy:
#   molight:                  MoLight does.
#   own_system:               the light's own system (a Lutron occupancy
#                             group); a turn-on from off within
#                             OCCUPANCY_TURN_ON_WAIT of the occupancy edge is
#                             an occupancy turn-on. MoLight never sends one.
#   own_system_then_molight:  as own_system, and MoLight turns the light on
#                             when it is still off at the wait's end.
CONF_OCCUPANCY_TURN_ON = "occupancy_turn_on"
OCCUPANCY_TURN_ON_MOLIGHT = "molight"
OCCUPANCY_TURN_ON_OWN_SYSTEM = "own_system"
OCCUPANCY_TURN_ON_OWN_SYSTEM_THEN_MOLIGHT = "own_system_then_molight"
OCCUPANCY_TURN_ON_CHOICES = [
    OCCUPANCY_TURN_ON_MOLIGHT,
    OCCUPANCY_TURN_ON_OWN_SYSTEM,
    OCCUPANCY_TURN_ON_OWN_SYSTEM_THEN_MOLIGHT,
]
DEFAULT_OCCUPANCY_TURN_ON = OCCUPANCY_TURN_ON_MOLIGHT
OCCUPANCY_TURN_ON_WAIT = 1.0
# Maintain occupancy sensor: keeps an already-on light on while it is on, but
# never turns the light on. Unlike the combined sensor's maintain_sensors
# (which only extend occupancy started by a trigger sensor), this holds the
# light regardless of how it was lit: manually or by occupancy.
CONF_MAINTAIN_OCCUPANCY_SENSOR = "maintain_occupancy_sensor"
CONF_SCHEDULE_SENSOR = "schedule_sensor"
# Keep-on entities: while ANY of these entities is "on", every automatic
# turn-off (the timer finishing, false-detection off delay, bright-forces-off,
# schedule window end) is suspended. Turn-ons and manual control are never
# affected. When the last hold releases the light re-checks its rules.
CONF_KEEP_ON_ENTITIES = "keep_on_entities"
# Turn-on and turn-off triggers: Home Assistant trigger configs, as an
# automation's When section stores them. A turn-on trigger firing is an
# automatic turn-on, gated like the door in On open mode; a turn-off trigger
# firing is a manual off made by MoLight. Both are edges: nothing holds after.
CONF_TURN_ON_TRIGGERS = "turn_on_triggers"
CONF_TURN_OFF_TRIGGERS = "turn_off_triggers"

# Each virtual light entry also creates a companion "<name> Auto-off" switch;
# turning it OFF holds the light the same way a keep-on entity does. The
# switch mirrors its state into hass.data[DOMAIN][entry_id] and notifies the
# light via this dispatcher signal (formatted with the entry_id).
DATA_AUTO_OFF_ENABLED = "auto_off_enabled"
# hass.data key of the flags of unloaded entries, by entry_id: a reloaded
# light seeds before its switch has restored.
DATA_AUTO_OFF_KEPT = DOMAIN + "_auto_off_kept"
# hass.data key of the entity ID changes that were followed this run, former entity ID
# to current one: a state saved under the former one describes the same entity.
DATA_ENTITY_ID_CHANGED = DOMAIN + "_entity_id_changed"
# hass.data key of the entity IDs of entities removed with their entry this
# run, until another entity takes the entity ID: a form left open may still offer one.
DATA_REMOVED = DOMAIN + "_removed"
# What each unloaded schedule entry still learns from its sources, by entry ID.
DATA_SCHEDULE_WATCH = DOMAIN + "_schedule_watch"
# hass.data key of the sources a Discover flow is wrapping right now.
DATA_DISCOVERY_RESERVED = DOMAIN + "_discovery_reserved"
# The platforms actually forwarded, so unload matches setup even if the
# entity type changed in between (converting a regular Virtual Light to a
# Virtual Scheduled Light or back).
DATA_PLATFORMS = "platforms"
SIGNAL_AUTO_OFF_TOGGLED = DOMAIN + "_auto_off_toggled_{}"

# --- Events entity ---
# A virtual light or occupancy sensor sends what it did on this signal
# (event type, attributes); its "<name> Events" entity records the last one.
SIGNAL_EVENT = DOMAIN + "_event_{}"

# A light's event types. The lists are a public contract: values are only
# ever added, so an automation written against one keeps working.
EVENT_TURNED_ON = "turned_on"
EVENT_TURNED_OFF = "turned_off"
EVENT_OFF_WARNING = "off_warning"
EVENT_TURN_ON_BLOCKED = "turn_on_blocked"
EVENT_ADJUSTED = "adjusted"
LIGHT_EVENT_TYPES = [
    EVENT_TURNED_ON,
    EVENT_TURNED_OFF,
    EVENT_OFF_WARNING,
    EVENT_TURN_ON_BLOCKED,
    EVENT_ADJUSTED,
]
# An occupancy sensor's.
EVENT_FALSE_DETECTION = "false_detection"
OCCUPANCY_EVENT_TYPES = [EVENT_FALSE_DETECTION]

# The `reason` of a turned_on, turned_off, turn_on_blocked or adjusted event.
REASON_VIRTUAL = "virtual"  # through the virtual light entity
REASON_PHYSICAL = "physical"  # a real light changed by something other than MoLight
REASON_WRAPPED = "wrapped"  # a wrapped virtual light acting by itself
REASON_REJECTED = "rejected"  # a real light's integration rejected the turn-on
REASON_GONE = "gone"  # the only lit real light was deleted or disabled
REASON_OCCUPANCY = "occupancy"
REASON_DOOR = "door"
REASON_TURN_ON_TRIGGER = "turn_on_trigger"
REASON_ILLUMINANCE = "illuminance"  # going dark turned the light on
REASON_RESUME = "resume"  # going dark resumed an on-period that going bright cut short
REASON_SCHEDULE_START = "schedule_start"
# A restart found the lights on or off, or turned them on or off.
REASON_STARTUP = "startup"
REASON_TIMER = "timer"
REASON_FALSE_DETECTION = "false_detection"
REASON_BRIGHT = "bright"
REASON_SCHEDULE_END = "schedule_end"
REASON_TURN_OFF_TRIGGER = "turn_off_trigger"
REASON_SCHEDULE = "schedule"  # blocked: outside a gate-mode window

# The `stage` of an off_warning event.
STAGE_EFFECT = "effect"
STAGE_WARN = "warn"
STAGE_CANCELLED = "cancelled"

# How the light's illuminance sensor affects it:
#   Control:    dark gates turn-ons AND going bright forces the lights off
#   Gate only:  dark gates turn-ons only; bright never turns the lights off.
#               Use when the lux sensor can see the virtual light's member
#               lights, which would otherwise oscillate (lights on → bright →
#               forced off → dark → on ...).
CONF_ILLUMINANCE_MODE = "illuminance_mode"
ILLUMINANCE_MODE_CONTROL = "control"
ILLUMINANCE_MODE_GATE_ONLY = "gate_only"
ILLUMINANCE_MODES = [ILLUMINANCE_MODE_CONTROL, ILLUMINANCE_MODE_GATE_ONLY]
DEFAULT_ILLUMINANCE_MODE = ILLUMINANCE_MODE_CONTROL

# How the schedule sensor affects the light:
#   follow:       lights turn on at window start and off at window end (porch lights)
#   gate_turn_off: occupancy may only turn lights on inside the window; the
#                 window end forces the lights off (the original behavior)
#   gate_switch:  the same turn-on gate, but the window end recalculates an
#                 already-on light from current sensor state and
#                 latest_occupied_time
#   gate_keep:    the same turn-on gate, but the window end leaves an
#                 already-on light in its current state
CONF_SCHEDULE_MODE = "schedule_mode"
SCHEDULE_MODE_FOLLOW = "follow"
SCHEDULE_MODE_GATE_TURN_OFF = "gate_turn_off"
SCHEDULE_MODE_GATE_SWITCH = "gate_switch"
SCHEDULE_MODE_GATE_KEEP = "gate_keep"
SCHEDULE_MODES = [
    SCHEDULE_MODE_FOLLOW,
    SCHEDULE_MODE_GATE_TURN_OFF,
    SCHEDULE_MODE_GATE_SWITCH,
    SCHEDULE_MODE_GATE_KEEP,
]
DEFAULT_SCHEDULE_MODE = SCHEDULE_MODE_FOLLOW

# What a Follow light found on or off gets at a Home Assistant restart or an
# options reload: left as found, or turned on inside its window, off outside.
CONF_MATCH_SCHEDULE_AFTER_RESTART = "match_schedule_after_restart"
MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND = "as_found"
MATCH_SCHEDULE_AFTER_RESTART_INSIDE = "inside"
MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE = "outside"
MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE = "inside_and_outside"
MATCH_SCHEDULE_AFTER_RESTART_CHOICES = [
    MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE,
    MATCH_SCHEDULE_AFTER_RESTART_OUTSIDE,
    MATCH_SCHEDULE_AFTER_RESTART_INSIDE_AND_OUTSIDE,
]
DEFAULT_MATCH_SCHEDULE_AFTER_RESTART = MATCH_SCHEDULE_AFTER_RESTART_AS_FOUND

# A Virtual Scheduled Light's schedule sensor selects its inside/outside
# settings. The At schedule end field chooses whether the on -> off boundary
# turns an on light off, recalculates it from the outside settings, or preserves
# its running state/timer while switching to the outside settings.
CONF_SCHEDULE_END_ACTION = "schedule_end_action"
ATTR_SCHEDULE_END_OFF_PENDING = "schedule_end_off_pending"
# The schedule sensor that active_settings was last derived from; a missed
# boundary is only caught up at startup when it is still the same schedule.
ATTR_ACTIVE_SETTINGS_SCHEDULE = "active_settings_schedule"
# That schedule's window marker while its inside settings are active, so a
# restart can tell the window it left from a later one.
ATTR_ACTIVE_SETTINGS_WINDOW = "active_settings_window_start"
# The follow schedule that a light's schedule_window_start was saved for; a marker
# only belongs to the schedule that set it.
ATTR_SCHEDULE_WINDOW_SCHEDULE = "schedule_window_schedule"
SCHEDULE_END_ACTION_KEEP = "keep"
SCHEDULE_END_ACTION_SWITCH = "switch"
SCHEDULE_END_ACTION_TURN_OFF = "turn_off"
SCHEDULE_END_ACTIONS = [
    SCHEDULE_END_ACTION_TURN_OFF,
    SCHEDULE_END_ACTION_SWITCH,
    SCHEDULE_END_ACTION_KEEP,
]
DEFAULT_SCHEDULE_END_ACTION = SCHEDULE_END_ACTION_KEEP

# Optional real door/contact binary_sensor (on = open) or door/garage/gate
# cover (open until closed) that drives the light.
# Opening the door turns the lights on, gated by illuminance/schedule exactly
# like occupancy (only lights up when dark and inside a gate-mode window).
# door_mode controls what the door state does after that:
#   On open:       opening turns the lights on with the turn-off timer; the door
#                  is otherwise ignored (closing does nothing). A momentary
#                  turn-on, like a light switch that pops back out.
#   Open & close:  the open door holds the lights on (no timer) while it stays
#                  open, and closing starts the turn-off timer, deferring to
#                  occupancy/auto-off holds (a closed door never cuts the lights
#                  over someone the occupancy sensor still sees).
CONF_DOOR_SENSOR = "door_sensor"
CONF_DOOR_MODE = "door_mode"
DOOR_MODE_OPEN = "open"
DOOR_MODE_OPEN_CLOSE = "open_close"
DOOR_MODES = [DOOR_MODE_OPEN, DOOR_MODE_OPEN_CLOSE]
DEFAULT_DOOR_MODE = DOOR_MODE_OPEN
# An open door whose sensor stays unavailable/unknown this long counts as
# closed, as an occupancy sensor clears after its default
# clear-after-unavailable timeout.
DOOR_UNAVAILABLE_TIMEOUT = 60
# How long an entity removed by a reload of its integration may take to come
# back before it counts as gone (seconds).
RELOAD_GRACE = 10

# --- Virtual Light Preset ---
# A preset entry stores the settings of one kind of light under the same keys
# as that light, and has no entities. A light that offers presets gets a
# "<name> Settings Preset" picker, and loads with the settings of the chosen one.
CONF_PRESET_TYPE = "preset_type"  # ENTITY_TYPE_LIGHT or ENTITY_TYPE_SCHEDULED_LIGHT
CONF_START_FROM_LIGHT = "start_from_light"  # form-only: the light to copy from
PRESET_TYPES = [ENTITY_TYPE_LIGHT, ENTITY_TYPE_SCHEDULED_LIGHT]
# On a light: the entry IDs of the presets it offers, and of the one chosen,
# which is absent while the light uses its own settings.
CONF_SETTINGS_PRESETS = "settings_presets"
CONF_SETTINGS_PRESET = "settings_preset"
SETTINGS_PRESET_KEYS = (CONF_SETTINGS_PRESETS, CONF_SETTINGS_PRESET)
# The picker's option for the light's own settings.
OPTION_OWN_SETTINGS = "own_settings"
# No preset can have the option's name, or the one it is shown with (lower case).
RESERVED_PRESET_NAMES = (OPTION_OWN_SETTINGS, "own settings")
# Tells the pickers that a preset was edited, since its name may have changed.
SIGNAL_PRESET_EDITED = DOMAIN + "_preset_edited"

# --- Virtual Remote ---
# A Virtual Remote entry drives one or more lights from the buttons of a
# remote control (a Lutron Pico, an IKEA Bilresa, ...). Buttons are the
# `event` entities Home Assistant creates per physical button; every binding
# is a (button, click) pair bound to a remote action, stored as the flat keys
# below. Each click is a light service call, so a bound click on a virtual light
# gets full manual-control semantics (never gated, cancels an off warning
# sequence, restarts the timer).
#
# Which event_type string means a single vs. a double click differs per
# integration and is resolved per button from the event_types its event
# entity has (see remote.py).
CONF_TARGET_LIGHTS = "target_lights"  # light entity_ids the buttons control
# Brightness step, in percent, applied once per brightness up/down click (a step
# below the minimum turns the light off, per the light domain's own brightness_step
# handling, and a step on an off light turns it on dim).
CONF_BRIGHTNESS_STEP = "brightness_step"
DEFAULT_BRIGHTNESS_STEP = 10

CONF_ON_BUTTONS_SINGLE = "on_buttons_single"
CONF_ON_BUTTONS_DOUBLE = "on_buttons_double"
CONF_ON_BRIGHTNESS = "on_brightness"
CONF_ON_COLOR_TEMP = "on_color_temp"
CONF_ON_RGB_COLOR = "on_rgb_color"
CONF_OFF_BUTTONS_SINGLE = "off_buttons_single"
CONF_OFF_BUTTONS_DOUBLE = "off_buttons_double"
CONF_TOGGLE_BUTTONS_SINGLE = "toggle_buttons_single"
CONF_TOGGLE_BUTTONS_DOUBLE = "toggle_buttons_double"
CONF_BRIGHTNESS_UP_BUTTONS_SINGLE = "brightness_up_buttons_single"
CONF_BRIGHTNESS_UP_BUTTONS_DOUBLE = "brightness_up_buttons_double"
CONF_BRIGHTNESS_DOWN_BUTTONS_SINGLE = "brightness_down_buttons_single"
CONF_BRIGHTNESS_DOWN_BUTTONS_DOUBLE = "brightness_down_buttons_double"
# Presets turn the lights on at a fixed brightness and/or color, like the Pico's
# favorite button. The color temperature and RGB color are mutually
# exclusive, like the virtual light's auto-on color pair.
CONF_PRESET_1_BUTTONS_SINGLE = "preset_1_buttons_single"
CONF_PRESET_1_BUTTONS_DOUBLE = "preset_1_buttons_double"
CONF_PRESET_1_BRIGHTNESS = "preset_1_brightness"
CONF_PRESET_1_COLOR_TEMP = "preset_1_color_temp"
CONF_PRESET_1_RGB_COLOR = "preset_1_rgb_color"
CONF_PRESET_2_BUTTONS_SINGLE = "preset_2_buttons_single"
CONF_PRESET_2_BUTTONS_DOUBLE = "preset_2_buttons_double"
CONF_PRESET_2_BRIGHTNESS = "preset_2_brightness"
CONF_PRESET_2_COLOR_TEMP = "preset_2_color_temp"
CONF_PRESET_2_RGB_COLOR = "preset_2_rgb_color"

# Bindable actions. The values double as the form's section keys and
# translation keys, so they must never collide with a flat CONF_* key.
REMOTE_ACTION_ON = "turn_on"
REMOTE_ACTION_OFF = "turn_off"
REMOTE_ACTION_TOGGLE = "toggle"
REMOTE_ACTION_BRIGHTNESS_UP = "brightness_up"
REMOTE_ACTION_BRIGHTNESS_DOWN = "brightness_down"
REMOTE_ACTION_PRESET_1 = "preset_1"
REMOTE_ACTION_PRESET_2 = "preset_2"

# (single-click key, double-click key, action) per bindable remote action:
# the one table that the config and options flows, the runtime, and the cleanup
# all iterate.
REMOTE_ACTION_FIELDS = (
    (CONF_ON_BUTTONS_SINGLE, CONF_ON_BUTTONS_DOUBLE, REMOTE_ACTION_ON),
    (CONF_OFF_BUTTONS_SINGLE, CONF_OFF_BUTTONS_DOUBLE, REMOTE_ACTION_OFF),
    (CONF_TOGGLE_BUTTONS_SINGLE, CONF_TOGGLE_BUTTONS_DOUBLE, REMOTE_ACTION_TOGGLE),
    (
        CONF_BRIGHTNESS_UP_BUTTONS_SINGLE,
        CONF_BRIGHTNESS_UP_BUTTONS_DOUBLE,
        REMOTE_ACTION_BRIGHTNESS_UP,
    ),
    (
        CONF_BRIGHTNESS_DOWN_BUTTONS_SINGLE,
        CONF_BRIGHTNESS_DOWN_BUTTONS_DOUBLE,
        REMOTE_ACTION_BRIGHTNESS_DOWN,
    ),
    (
        CONF_PRESET_1_BUTTONS_SINGLE,
        CONF_PRESET_1_BUTTONS_DOUBLE,
        REMOTE_ACTION_PRESET_1,
    ),
    (
        CONF_PRESET_2_BUTTONS_SINGLE,
        CONF_PRESET_2_BUTTONS_DOUBLE,
        REMOTE_ACTION_PRESET_2,
    ),
)

# Each Virtual Remote entry also creates a diagnostic "<name> Last Action"
# sensor. The runtime sends every executed binding on this dispatcher
# signal (formatted with the entry_id); the payload is a dict with the
# executed action, the source button entity_id, the resolved click, the raw
# event_type, and the time.
SIGNAL_REMOTE_ACTION = DOMAIN + "_remote_action_{}"

# Preset action -> its (brightness, color temperature, rgb color) value keys.
# (brightness, color temperature, rgb) keys of the actions that take values. Turn on
# works with none; a preset with buttons needs at least one.
REMOTE_ACTION_VALUE_KEYS = {
    REMOTE_ACTION_ON: (CONF_ON_BRIGHTNESS, CONF_ON_COLOR_TEMP, CONF_ON_RGB_COLOR),
    REMOTE_ACTION_PRESET_1: (
        CONF_PRESET_1_BRIGHTNESS,
        CONF_PRESET_1_COLOR_TEMP,
        CONF_PRESET_1_RGB_COLOR,
    ),
    REMOTE_ACTION_PRESET_2: (
        CONF_PRESET_2_BRIGHTNESS,
        CONF_PRESET_2_COLOR_TEMP,
        CONF_PRESET_2_RGB_COLOR,
    ),
}

# --- virtual light state machine states ---
STATE_IDLE = "idle"
STATE_ACTIVE = "active"  # lights on, timer running (no occupancy / not occupied)
STATE_OCCUPIED = "occupied"  # lights on, occupied, no timer
STATE_COUNTDOWN = "countdown"  # occupancy cleared, turn-off timer running
STATE_SCHEDULED = "scheduled"  # lights on, inside a follow-mode window, no timer
STATE_STANDBY = "standby"  # lights at the standby brightness, no timer
STATE_EFFECT = "effect"  # automatic turn-off imminent, effect stage
STATE_WARN = "warn"  # automatic turn-off imminent, warn stage
