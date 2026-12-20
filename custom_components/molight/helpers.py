"""Shared helpers for the MoLight integration."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.light import (
    ATTR_SUPPORTED_COLOR_MODES,
    COLOR_MODES_BRIGHTNESS,
    COLOR_MODES_COLOR,
    ColorMode,
    LightEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_RESTORED,
    ATTR_SUPPORTED_FEATURES,
    STATE_UNAVAILABLE,
)
from homeassistant.core import callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    restore_state,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity import async_generate_entity_id
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.template.helpers import resolve_area_id
from homeassistant.util import dt as dt_util

from .const import (
    CONF_AUTO_ON_BRIGHTNESS,
    CONF_AUTO_ON_COLOR_TEMP,
    CONF_AUTO_ON_RGB_COLOR,
    CONF_ENTITY_ID,
    CONF_ENTITY_TYPE,
    CONF_ILLUMINANCE_SOURCE,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_LIGHTS,
    CONF_MAINTAIN_SENSORS,
    CONF_NAME,
    CONF_OCCUPANCY_SOURCE,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_PRESET_TYPE,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_SOURCE,
    CONF_SETTINGS_PRESET,
    CONF_SETTINGS_PRESETS,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    DATA_ENTITY_ID_CHANGED,
    DEFAULT_TURN_OFF_TIMEOUT,
    DEVICE_MODELS,
    DOMAIN,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_LIGHT_PRESET,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_REMOTE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    OPTION_OWN_SETTINGS,
    RELOAD_GRACE,
    REMOTE_ACTION_FIELDS,
    SCHEDULE_DEFINITION_MIRROR,
    SCHEDULE_DEFINITION_MIRROR_BEFORE_2_3,
    SIGNAL_EVENT,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from datetime import datetime

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State


def entry_settings(entry: ConfigEntry) -> dict:
    """Return the entry settings of a MoLight entry.

    Options flows store the complete edited form, so once options exist they
    fully replace the original data; merging the two would resurrect
    optional fields the user cleared (e.g. removing a light's occupancy
    reference). entity_type is authoritative in data (and is changed only by
    the explicit Convert virtual lights flow), never by ordinary options edits.
    """
    cfg = dict(entry.options) if entry.options else dict(entry.data)
    cfg[CONF_ENTITY_TYPE] = entry.data[CONF_ENTITY_TYPE]
    return cfg


def settings_as_options(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Return entry settings as the options to store.

    Options replace the data completely, so they must hold every setting; the
    entity type and the entity ID are only ever read from the data.
    """
    return {
        key: value
        for key, value in cfg.items()
        if key not in (CONF_ENTITY_TYPE, CONF_ENTITY_ID)
    }


# A light's look: for each group a preset's value is used if it has one, and
# otherwise the light's own.
_LOOK_GROUPS = (
    (CONF_AUTO_ON_BRIGHTNESS,),
    (CONF_AUTO_ON_COLOR_TEMP, CONF_AUTO_ON_RGB_COLOR),
    (
        CONF_TURN_ON_SELECTION_ENTITIES,
        CONF_TURN_ON_SELECTION_OPTION,
        CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    ),
)
LOOK_KEYS = frozenset(key for group in _LOOK_GROUPS for key in group)
_SETTINGS_SETS = (CONF_OUTSIDE_SCHEDULE_SETTINGS, CONF_INSIDE_SCHEDULE_SETTINGS)


def offered_presets(hass: HomeAssistant, entry: ConfigEntry) -> list[ConfigEntry]:
    """Return the presets that a light offers, without any that no longer exist."""
    return existing_presets(hass, entry_settings(entry))


def existing_presets(hass: HomeAssistant, cfg: Mapping[str, Any]) -> list[ConfigEntry]:
    """Return the presets that a light's settings offer and that exist."""
    presets = (
        hass.config_entries.async_get_entry(entry_id)
        for entry_id in cfg.get(CONF_SETTINGS_PRESETS) or ()
    )
    return [
        preset
        for preset in presets
        if preset is not None
        and preset.data.get(CONF_ENTITY_TYPE) == ENTITY_TYPE_LIGHT_PRESET
    ]


def chosen_preset(hass: HomeAssistant, entry: ConfigEntry) -> ConfigEntry | None:
    """Return the preset a light is using, or None for its own settings."""
    chosen = entry_settings(entry).get(CONF_SETTINGS_PRESET)
    return next((p for p in offered_presets(hass, entry) if p.entry_id == chosen), None)


def chosen_preset_name(hass: HomeAssistant, entry: ConfigEntry) -> str | None:
    """Return the name of the preset a light is using, or None for its own settings."""
    preset = chosen_preset(hass, entry)
    return None if preset is None else entry_settings(preset)[CONF_NAME]


def settings_preset_option(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """Return the option that a light's Settings Preset picker shows."""
    name = chosen_preset_name(hass, entry)
    return OPTION_OWN_SETTINGS if name is None else name


def reloading_picker_option(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return what an unavailable Settings Preset picker shows once it is back.

    None for any other entity.
    """
    picker = er.async_get(hass).async_get(entity_id)
    if picker is None or (picker.domain, picker.platform) != ("select", DOMAIN):
        return None
    entry = hass.config_entries.async_get_entry(picker.config_entry_id)
    return None if entry is None else settings_preset_option(hass, entry)


def lights_offering(hass: HomeAssistant, preset: ConfigEntry) -> list[ConfigEntry]:
    """Return the lights that offer a preset."""
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if preset.entry_id in (entry_settings(entry).get(CONF_SETTINGS_PRESETS) or ())
    ]


def active_light_settings(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Return the settings a light runs on: its own, or the chosen preset's.

    A preset's come with the light's own name and lights, and with its look where
    the preset leaves that blank. The entity type is then the preset's, which can
    differ from the light's. The preset's entry is read whether it is loaded or not.
    """
    own = entry_settings(entry)
    preset = chosen_preset(hass, entry)
    if preset is None:
        return own
    cfg = {
        **entry_settings(preset),
        CONF_ENTITY_TYPE: preset.data[CONF_PRESET_TYPE],
        CONF_NAME: own[CONF_NAME],
        CONF_LIGHTS: own.get(CONF_LIGHTS, []),
    }
    cfg.pop(CONF_PRESET_TYPE, None)
    own_is_scheduled = own[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    if cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT:
        look = own.get(CONF_INSIDE_SCHEDULE_SETTINGS, {}) if own_is_scheduled else own
        return _with_look(cfg, look)
    for settings_set in _SETTINGS_SETS:
        cfg[settings_set] = _with_look(
            cfg.get(settings_set, {}),
            own.get(settings_set, {}) if own_is_scheduled else own,
        )
    return cfg


def _with_look(settings: dict[str, Any], look: dict[str, Any]) -> dict[str, Any]:
    """Return settings with each group of the look they leave blank filled in."""
    filled = dict(settings)
    for group in _LOOK_GROUPS:
        if not any(settings.get(key) for key in group):
            filled.update({key: look[key] for key in group if key in look})
    return filled


def device_fields(entry: ConfigEntry) -> dict[str, Any] | None:
    """Return what describes an entry's device, or None for an entry without one."""
    cfg = entry_settings(entry)
    model = DEVICE_MODELS.get(cfg[CONF_ENTITY_TYPE])
    if model is None:
        return None
    return {
        "identifiers": {(DOMAIN, entry.entry_id)},
        "name": cfg[CONF_NAME],
        "manufacturer": "MoLight",
        "model": model,
    }


def entry_device_info(entry: ConfigEntry) -> dr.DeviceInfo | None:
    """Return the device_info that all of an entry's entities share."""
    fields = device_fields(entry)
    return None if fields is None else dr.DeviceInfo(**fields)


def real_entity_ids(entry: ConfigEntry) -> list[str]:
    """Return the real entities that an entry works from; a schedule has none.

    They are a virtual light's lights, a sensor's sources, or a remote's buttons.
    """
    cfg = entry_settings(entry)
    if cfg[CONF_ENTITY_TYPE] in VIRTUAL_LIGHT_TYPES:
        return cfg.get(CONF_LIGHTS, [])
    if cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_OCCUPANCY:
        return [cfg[CONF_OCCUPANCY_SOURCE]]
    if cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_ILLUMINANCE:
        return [cfg[CONF_ILLUMINANCE_SOURCE]]
    if cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_REMOTE:
        return [
            button
            for single, double, _action in REMOTE_ACTION_FIELDS
            for button in cfg.get(single, []) + cfg.get(double, [])
        ]
    return cfg.get(CONF_TRIGGER_SENSORS, []) + cfg.get(CONF_MAINTAIN_SENSORS, [])


def shared_area(hass: HomeAssistant, entity_ids: Iterable[str]) -> str | None:
    """Return the area that all of these entities are in, or None.

    An entity's own area wins over its device's. A group without either is in
    the area that its members share.
    """
    areas: set[str | None] = set()
    seen: set[str] = set()
    pending = list(entity_ids)
    while pending:
        entity_id = pending.pop()
        entity_id = entity_id_changed_to(hass, entity_id) or entity_id
        if entity_id in seen:
            continue
        seen.add(entity_id)
        area = resolve_area_id(hass, entity_id)
        if area is None and (members := group_member_ids(hass, entity_id)):
            pending.extend(members)
        else:
            areas.add(area)
    return areas.pop() if len(areas) == 1 else None


def turn_off_timeout(settings: dict[str, Any]) -> int | None:
    """Return a settings mapping's turn-off timeout: None if blank, 300 s if absent."""
    timeout = settings.get(CONF_TURN_OFF_TIMEOUT, DEFAULT_TURN_OFF_TIMEOUT)
    return None if timeout is None else int(timeout)


def suggested_entity_id(
    hass: HomeAssistant,
    entry: ConfigEntry,
    entity_id_format: str,
    suffix: str = "",
) -> str | None:
    """Suggested entity_id from an entry's stored object_id, or None to derive.

    Honored only at first registration: HA uniquifies with _2 on a clash and
    the registry pins the entity ID thereafter. The object_id is read straight from
    entry.data (the entity ID is immutable and absent from entry_settings once
    options exist). `suffix` lets the Auto-off switch parallel its light, e.g.
    light.kitchen -> switch.kitchen_auto_off.
    """
    obj = entry.data.get(CONF_ENTITY_ID)
    if not obj:
        return None
    return async_generate_entity_id(entity_id_format, f"{obj}{suffix}", hass=hass)


def send_event(
    hass: HomeAssistant, entry_id: str, event_type: str, **attributes: Any
) -> None:
    """Send what an entry's light or sensor did to its Events entity.

    Nobody listens while the entity is disabled or not yet added, and the
    event is simply dropped.
    """
    async_dispatcher_send(hass, SIGNAL_EVENT.format(entry_id), event_type, attributes)


def entity_id_changed_to(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the new entity ID of one changed since Home Assistant started."""
    return hass.data.get(DATA_ENTITY_ID_CHANGED, {}).get(entity_id)


def same_entity(hass: HomeAssistant, saved: str | None, current: str | None) -> bool:
    """Return whether a saved entity ID names the current entity.

    A state saved before an entity ID change carries the former one.
    """
    if saved == current:
        return True
    return (
        saved is not None
        and current is not None
        and (entity_id_changed_to(hass, saved) == current)
    )


def match_option(value: str, options: Sequence[Any]) -> str | None:
    """Return the offered select option that a value names, or None.

    An exact match wins, so an option's own padding is kept; padding typed
    around an option is ignored when that leaves a single option.
    """
    if value in options:
        return value
    stripped = value.strip()
    if stripped in options:
        return stripped
    found = [o for o in options if isinstance(o, str) and o.strip() == stripped]
    return found[0] if len(found) == 1 else None


def entity_gone(hass: HomeAssistant, entity_id: str) -> bool:
    """Return True for an entity that is deleted or disabled.

    It has no state, or only the placeholder its disabled entry left,
    and can never report one. A registered, enabled entity without a
    state may yet load.
    """
    state = hass.states.get(entity_id)
    if state is not None and not (
        state.state == STATE_UNAVAILABLE and state.attributes.get(ATTR_RESTORED)
    ):
        return False
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None:
        return state is None
    return registry_entry.disabled


def _just_deleted(hass: HomeAssistant, entity_id: str) -> bool:
    """Return True when the registry deleted this entity ID moments ago."""
    since = dt_util.utcnow() - timedelta(seconds=RELOAD_GRACE)
    return any(
        entry.entity_id == entity_id and entry.modified_at >= since
        for entry in er.async_get(hass).deleted_entities.values()
    )


class GoneJudge:
    """Judge whether entities whose state was removed are gone, one per entity ID."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start with nothing pending."""
        self._hass = hass
        self._pending: dict[str, CALLBACK_TYPE] = {}

    @callback
    def run_unless_entity_id_changed(
        self, entity_id: str, action: Callable[[], None], *, grace: bool = True
    ) -> None:
        """Run action for an entity whose state is gone, unless its entity ID changed.

        An entity ID change removes the state under the former entity ID too,
        possibly before the registry has fired its update: an entity ID the
        registry no longer knows is judged one loop pass later. Unless the registry just
        deleted it, it may be an entity with no registry entry whose
        integration is reloading, so with grace it gets RELOAD_GRACE to come
        back.
        """
        hass = self._hass
        if (cancel := self._pending.pop(entity_id, None)) is not None:
            cancel()
        if er.async_get(hass).async_get(entity_id) is not None:
            action()
            return

        def _gone() -> bool:
            return (
                hass.states.get(entity_id) is None
                and entity_id_changed_to(hass, entity_id) is None
            )

        @callback
        def _finished(_now: datetime) -> None:
            del self._pending[entity_id]
            if _gone():
                action()

        @callback
        def _judge() -> None:
            if grace and _gone() and not _just_deleted(hass, entity_id):
                self._pending[entity_id] = async_call_later(
                    hass, RELOAD_GRACE, _finished
                )
                return
            del self._pending[entity_id]
            if _gone():
                action()

        self._pending[entity_id] = hass.loop.call_soon(_judge).cancel

    @callback
    def cancel_all(self) -> None:
        """Drop every pending judgment."""
        for cancel in self._pending.values():
            cancel()
        self._pending.clear()


class EntityIdFollowingRestoreEntity(RestoreEntity):
    """A RestoreEntity that keeps its saved state when its entity ID changes.

    Changing an entity ID makes Home Assistant remove the entity, saving its
    state under the entity ID it leaves, and add the same object again under
    the new one.
    """

    async def async_will_remove_from_hass(self) -> None:
        """Move the state just saved to the new entity ID."""
        await super().async_will_remove_from_hass()
        entry = self.registry_entry
        if entry is None or entry.entity_id == self.entity_id:
            return
        data = restore_state.async_get(self.hass)
        # Home Assistant 2026.11 saves state by registry ID, so it follows the entity.
        if not hasattr(data, "last_states"):
            return
        if (stored := data.last_states.pop(self.entity_id, None)) is not None:
            data.last_states[entry.entity_id] = stored


def _judge_lights(
    hass: HomeAssistant,
    entity_ids: Sequence[str],
    capable: Callable[[State], bool | None],
) -> bool | None:
    """Tri-state capability judgment across a set of real lights.

    True once any member is capable, False only once every member is judged and
    none is, None while any can't be judged. Shared so the runtime and the
    config and options flows can't drift apart.
    """
    all_judged = True
    for entity_id in entity_ids:
        state = hass.states.get(entity_id)
        verdict = capable(state) if state is not None else None
        if verdict is None:
            all_judged = False
        elif verdict:
            return True
    return False if all_judged else None


def _color_modes(state: State) -> set[str] | None:
    """Return the color modes a light offers, or None if it hasn't said yet.

    A light that reports nothing but "unknown" is explicitly undecided, which
    is not the same as being incapable.
    """
    modes = state.attributes.get(ATTR_SUPPORTED_COLOR_MODES)
    if not modes:
        return None
    modes = set(modes)
    return None if modes <= {ColorMode.UNKNOWN} else modes


def lights_support_transition(
    hass: HomeAssistant, entity_ids: Sequence[str]
) -> bool | None:
    """Whether any of these real lights can fade; None when it can't be judged.

    A light always reports supported_features, even as 0 and even while
    unavailable, so an absent one is genuinely unknown rather than incapable.
    """

    def _capable(state: State) -> bool | None:
        features = state.attributes.get(ATTR_SUPPORTED_FEATURES)
        if features is None:
            return None
        return bool(features & LightEntityFeature.TRANSITION)

    return _judge_lights(hass, entity_ids, _capable)


def lights_support_color_temp(
    hass: HomeAssistant, entity_ids: Sequence[str]
) -> bool | None:
    """Whether any of these real lights can show a white color temperature."""

    def _capable(state: State) -> bool | None:
        modes = _color_modes(state)
        return None if modes is None else ColorMode.COLOR_TEMP in modes

    return _judge_lights(hass, entity_ids, _capable)


def lights_support_color(hass: HomeAssistant, entity_ids: Sequence[str]) -> bool | None:
    """Whether any of these real lights can show a color.

    Uses Home Assistant's own color-capable mode set, which is also what the
    virtual light checks before offering HS.
    """

    def _capable(state: State) -> bool | None:
        modes = _color_modes(state)
        return None if modes is None else not COLOR_MODES_COLOR.isdisjoint(modes)

    return _judge_lights(hass, entity_ids, _capable)


def lights_support_brightness(
    hass: HomeAssistant, entity_ids: Sequence[str]
) -> bool | None:
    """Whether any of these real lights is dimmable.

    Every color-bearing mode implies brightness, so this only decides the
    floor: brightness-only versus on/off-only.
    """

    def _capable(state: State) -> bool | None:
        modes = _color_modes(state)
        return None if modes is None else not COLOR_MODES_BRIGHTNESS.isdisjoint(modes)

    return _judge_lights(hass, entity_ids, _capable)


def virtual_light_entries(
    hass: HomeAssistant, entity_types: tuple[str, ...]
) -> dict[str, ConfigEntry]:
    """Map each virtual light's entity_id to its config entry.

    Only entries that have actually registered a light entity appear: the
    entity_id is what the sensor assignment's light picker stores, and what a light's
    sensor references are keyed against.
    """
    registry = er.async_get(hass)
    result: dict[str, ConfigEntry] = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry_settings(entry).get(CONF_ENTITY_TYPE) not in entity_types:
            continue
        for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
            if ent.domain == "light":
                result[ent.entity_id] = entry
                break
    return result


VIRTUAL_LIGHT_TYPES = (ENTITY_TYPE_LIGHT, ENTITY_TYPE_SCHEDULED_LIGHT)


def light_member_ids(
    hass: HomeAssistant,
    entity_id: str,
    lights: dict[str, ConfigEntry],
) -> list[str]:
    """Return the members of a virtual light or a light group."""
    if (entry := lights.get(entity_id)) is not None:
        return entry_settings(entry).get(CONF_LIGHTS, [])
    return group_member_ids(hass, entity_id)


def group_member_ids(hass: HomeAssistant, entity_id: str) -> list[str]:
    """Return the members a group names; none for any other entity."""
    if (state := hass.states.get(entity_id)) is not None:
        for key in (ATTR_ENTITY_ID, "group_entities"):
            if isinstance(members := state.attributes.get(key), (list, tuple)):
                return [m for m in members if isinstance(m, str)]
    # An unavailable or unloaded group helper still names them in its options.
    reg_entry = er.async_get(hass).async_get(entity_id)
    if reg_entry is None or reg_entry.platform != "group":
        return []
    group = hass.config_entries.async_get_entry(reg_entry.config_entry_id or "")
    return list(group.options.get("entities", [])) if group is not None else []


# The settings that name the sensors a MoLight binary sensor is computed from.
_SENSOR_INPUT_KEYS = (
    CONF_SCHEDULE_SOURCE,
    CONF_SCHEDULE_INPUTS,
    CONF_OCCUPANCY_SOURCE,
    CONF_TRIGGER_SENSORS,
    CONF_MAINTAIN_SENSORS,
)


def is_mirror_schedule(cfg: dict) -> bool:
    """Whether a schedule's entry settings are a mirror schedule's.

    Another entry's settings can be read before that entry is migrated.
    """
    return cfg.get(CONF_SCHEDULE_DEFINITION) in (
        SCHEDULE_DEFINITION_MIRROR,
        SCHEDULE_DEFINITION_MIRROR_BEFORE_2_3,
    )


def sensor_input_ids(hass: HomeAssistant, entity_id: str) -> list[str]:
    """Return the entities a MoLight binary sensor or a group is computed from.

    What any other entity reads, such as a template, cannot be told.
    """
    reg_entry = er.async_get(hass).async_get(entity_id)
    entry = (
        hass.config_entries.async_get_entry(reg_entry.config_entry_id)
        if reg_entry is not None and reg_entry.config_entry_id is not None
        else None
    )
    if entry is None or entry.domain != DOMAIN:
        return group_member_ids(hass, entity_id)
    if reg_entry.domain != "binary_sensor":
        return []
    cfg = entry_settings(entry)
    inputs: list[str] = []
    for key in _SENSOR_INPUT_KEYS:
        if key == CONF_SCHEDULE_SOURCE and not is_mirror_schedule(cfg):
            continue  # left over from before a change to a time window
        value = cfg.get(key) or []
        inputs.extend([value] if isinstance(value, str) else value)
    return inputs


def sensors_depend_on(
    hass: HomeAssistant, entity_ids: Iterable[str], targets: Iterable[str]
) -> bool:
    """Whether any of these sensors is computed from one of the targets.

    Followed through groups and MoLight's own sensors, at any depth.
    """
    return not sensor_dependencies(hass, entity_ids, until=targets).isdisjoint(targets)


def sensor_dependencies(
    hass: HomeAssistant, entity_ids: Iterable[str], *, until: Iterable[str] = ()
) -> set[str]:
    """Return these sensors and all they are computed from, at any depth.

    Followed through groups and MoLight's own sensors, no further than the
    first of the `until` entities met.
    """
    until = set(until)
    found: set[str] = set()
    pending = list(entity_ids)
    while pending:
        entity_id = pending.pop()
        entity_id = entity_id_changed_to(hass, entity_id) or entity_id
        if entity_id not in found:
            found.add(entity_id)
            if entity_id in until:
                break
            pending.extend(sensor_input_ids(hass, entity_id))
    return found


def light_descendants(
    hass: HomeAssistant,
    entity_ids: Sequence[str],
    lights: dict[str, ConfigEntry],
) -> set[str]:
    """Return the given lights and every light under them, through any nesting."""
    found: set[str] = set()
    pending = list(entity_ids)
    while pending:
        entity_id = pending.pop()
        entity_id = entity_id_changed_to(hass, entity_id) or entity_id
        if entity_id not in found:
            found.add(entity_id)
            pending.extend(light_member_ids(hass, entity_id, lights))
    return found


def lights_controlled(
    hass: HomeAssistant, members: Sequence[str], lights: dict[str, ConfigEntry]
) -> set[str]:
    """Return the lights that a virtual light with these members controls itself.

    A light group stands for itself and the lights it contains; a virtual
    light stands for itself alone, since it controls its own members.
    """
    found: set[str] = set()
    pending = list(members)
    while pending:
        entity_id = pending.pop()
        entity_id = entity_id_changed_to(hass, entity_id) or entity_id
        if entity_id in found:
            continue
        found.add(entity_id)
        if entity_id not in lights:
            pending.extend(light_member_ids(hass, entity_id, lights))
    return found


def group_leaves(
    hass: HomeAssistant, group_id: str, lights: dict[str, ConfigEntry]
) -> set[str]:
    """Return the lights a light group ends at, through any nested groups.

    A virtual light is one of them: it answers for its member lights.
    """
    return {
        entity_id
        for entity_id in lights_controlled(hass, [group_id], lights)
        if entity_id in lights or not light_member_ids(hass, entity_id, lights)
    }


def light_owners(
    hass: HomeAssistant, *, own_entry_id: str | None = None
) -> tuple[dict[str, ConfigEntry], dict[str, str]]:
    """Return the virtual light entries and the owner of each of their member lights.

    An owner is named by its light's entity ID, or its entry's title while it
    has no light entity; the first owner by name wins a member light that two share.
    A disabled light owns nothing.
    """
    lights = virtual_light_entries(hass, VIRTUAL_LIGHT_TYPES)
    names = {entry.entry_id: entity_id for entity_id, entry in lights.items()}
    # An entry whose light entity was deleted or not yet set up still has its lights.
    owners = sorted(
        (
            (names.get(entry.entry_id, entry.title), entry)
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry_settings(entry).get(CONF_ENTITY_TYPE) in VIRTUAL_LIGHT_TYPES
            and entry.entry_id != own_entry_id
            and entry.disabled_by is None
        ),
        key=lambda owner: owner[0],
    )
    owned: dict[str, str] = {}
    for name, entry in owners:
        for light in lights_controlled(
            hass, entry_settings(entry).get(CONF_LIGHTS, []), lights
        ):
            owned.setdefault(light, name)
    return lights, owned


def shared_lights(
    hass: HomeAssistant,
    members: Sequence[str],
    *,
    own_entry_id: str | None = None,
    owners: tuple[dict[str, ConfigEntry], dict[str, str]] | None = None,
) -> dict[str, str]:
    """Return lights among these members that another virtual light controls.

    Maps each such light to its owner (see light_owners), which a caller
    checking many member lists computes once and passes in. Two virtual
    lights controlling one light fight over it, so each light belongs to one;
    a light under a wrapped virtual light is that light's, not the wrapping light's.
    """
    lights, owned = owners or light_owners(hass, own_entry_id=own_entry_id)
    mine = lights_controlled(hass, members, lights)
    return {light: owned[light] for light in sorted(mine) if light in owned}


# A keep-on entity holds while it is "on", so only these domains can hold.
KEEP_ON_ENTITY_DOMAINS = [
    "alert",
    "automation",
    "binary_sensor",
    "calendar",
    "fan",
    "group",
    "humidifier",
    "input_boolean",
    "light",
    "remote",
    "schedule",
    "script",
    "siren",
    "switch",
    "update",
]


def lights_lit_with(
    hass: HomeAssistant,
    own_entities: Sequence[str],
    members: Sequence[str],
    candidates: Iterable[str],
) -> set[str]:
    """Of the candidates, the lights and groups that are on whenever this light is lit.

    That is one sharing a member with it, at any depth, or one that includes
    it; a generic group counts like a light group.
    """
    lights = virtual_light_entries(hass, VIRTUAL_LIGHT_TYPES)
    lit = light_descendants(hass, members, lights).union(own_entities)
    return {
        entity_id
        for entity_id in candidates
        if entity_id.startswith(("light.", "group."))
        and not lit.isdisjoint(light_descendants(hass, [entity_id], lights))
    }
