"""The MoLight integration."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import timedelta
from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import CoreState, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    service,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_state_change_event

from .const import (
    ATTR_DURATION,
    CONF_BRIGHTNESS_STEP,
    CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    CONF_DOOR_SENSOR,
    CONF_EFFECT_DURATION,
    CONF_ENTITY_TYPE,
    CONF_ILLUMINANCE_MODE,
    CONF_ILLUMINANCE_SENSOR,
    CONF_ILLUMINANCE_SOURCE,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_KEEP_ON_ENTITIES,
    CONF_LIGHTS,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_MAINTAIN_SENSORS,
    CONF_OCCUPANCY_SENSOR,
    CONF_OCCUPANCY_SOURCE,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_MODE,
    CONF_SCHEDULE_SENSOR,
    CONF_SCHEDULE_SOURCE,
    CONF_SETTINGS_PRESET,
    CONF_SETTINGS_PRESETS,
    CONF_TARGET_LIGHTS,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    CONF_TURN_ON_SELECTION_ENTITIES,
    CONF_TURN_ON_SELECTION_OPTION,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
    CONF_WARN_DURATION,
    CONFIG_ENTRY_MINOR_VERSION,
    CONFIG_ENTRY_VERSION,
    DATA_AUTO_OFF_ENABLED,
    DATA_AUTO_OFF_KEPT,
    DATA_ENTITY_ID_CHANGED,
    DATA_PLATFORMS,
    DATA_REMOVED,
    DATA_SCHEDULE_WATCH,
    DOMAIN,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT_PRESET,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_REMOTE,
    ILLUMINANCE_MODE_GATE_ONLY,
    PLATFORMS,
    PLATFORMS_BY_ENTITY_TYPE,
    REMOTE_ACTION_FIELDS,
    SCHEDULE_DEFINITION_MIRROR,
    SCHEDULE_MODE_GATE_TURN_OFF,
    SERVICE_EXTEND_TIMER,
    SIGNAL_PRESET_EDITED,
)
from .helpers import (
    VIRTUAL_LIGHT_TYPES,
    device_fields,
    entry_settings,
    lights_offering,
    offered_presets,
    real_entity_ids,
    settings_as_options,
    shared_area,
)
from .issues import (
    async_check_shared_members,
    async_clear_entry_issues,
    async_clear_issues_naming,
)
from .remote import async_setup_remote

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from typing import Any

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import Event, HomeAssistant
    from homeassistant.helpers.typing import ConfigType

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Entry settings keys under which one MoLight entry may reference another entry's
# entities. Cleaned up when the referenced entry is removed: a dangling
# reference is worse than a missing one (a light whose gate-mode schedule
# sensor no longer exists would read the gate as permanently closed and
# silently stop automating).
_REFERENCE_KEYS = (
    CONF_DOOR_SENSOR,
    CONF_OCCUPANCY_SENSOR,
    CONF_MAINTAIN_OCCUPANCY_SENSOR,
    CONF_ILLUMINANCE_SENSOR,
    CONF_SCHEDULE_SENSOR,
    CONF_SCHEDULE_SOURCE,
    CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
)
_REFERENCE_LIST_KEYS = (
    CONF_TRIGGER_SENSORS,
    CONF_MAINTAIN_SENSORS,
    CONF_SCHEDULE_INPUTS,
    CONF_KEEP_ON_ENTITIES,
    CONF_TARGET_LIGHTS,
    # A virtual light may wrap another virtual light (the member picker is any
    # light entity). A removed member must not linger: _all_lights_off treats
    # a registered member with no state as "maybe still on", which would pin
    # the outer light on forever.
    CONF_LIGHTS,
)
# Every key that stores an entity ID. The further ones only ever name
# entities MoLight does not create, so a removed entry cannot leave them.
_ENTITY_ID_KEYS = (
    *_REFERENCE_KEYS,
    CONF_OCCUPANCY_SOURCE,
    CONF_ILLUMINANCE_SOURCE,
)
_ENTITY_ID_LIST_KEYS = (
    *_REFERENCE_LIST_KEYS,
    CONF_TURN_ON_SELECTION_ENTITIES,
    *(key for single, double, _ in REMOTE_ACTION_FIELDS for key in (single, double)),
)
# How long an entity may take to report under its new entity ID (seconds).
ENTITY_ID_CHANGE_SETTLE_SECONDS = 10
# What one extend_timer call may add to a timer.
MIN_EXTEND = timedelta(seconds=1)
MAX_EXTEND = timedelta(hours=24)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Register the action, and follow entity ID changes while Home Assistant runs."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_EXTEND_TIMER,
        entity_domain=LIGHT_DOMAIN,
        func="async_extend_timer",
        schema={
            vol.Required(ATTR_DURATION): vol.All(
                cv.positive_time_period, vol.Range(min=MIN_EXTEND, max=MAX_EXTEND)
            )
        },
    )
    entity_id_changed: dict[str, str] = hass.data.setdefault(DATA_ENTITY_ID_CHANGED, {})
    removed: set[str] = hass.data.setdefault(DATA_REMOVED, set())
    # Entity ID changes whose entity has yet to report under the new one.
    pending: dict[str, str] = {}
    # For a former entity ID that another entity has taken meanwhile, the entries that
    # named it then: only they mean the entity that had it before.
    reused: dict[str, set[str]] = {}

    @callback
    def _rewrite(entity_id: str) -> None:
        mapping = {old: new for old, new in pending.items() if new == entity_id}
        for old in mapping:
            del pending[old]
        if mapping:
            _follow_entity_id_changes(
                hass,
                mapping,
                {old: reused.pop(old) for old in mapping if old in reused},
            )

    @callback
    def _on_registry_updated(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        data = event.data
        if data["action"] == "create":
            # A new entity under a former entity ID is not the one that had it.
            entity_id_changed.pop(data["entity_id"], None)
            removed.discard(data["entity_id"])
            if data["entity_id"] in pending:
                reused[data["entity_id"]] = _entries_naming(hass, data["entity_id"])
        if data["action"] != "update" or "old_entity_id" not in data:
            return
        old_entity_id, new_entity_id = data["old_entity_id"], data["entity_id"]
        removed.discard(new_entity_id)
        for mapping in (entity_id_changed, pending):
            # A second entity ID change moves every earlier one on to the newest.
            for former, current in mapping.items():
                if current == old_entity_id:
                    mapping[former] = new_entity_id
            mapping[old_entity_id] = new_entity_id
            mapping.pop(new_entity_id, None)
        _when_reporting(hass, new_entity_id, _rewrite)

    hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _on_registry_updated)
    return True


@callback
def _when_reporting(
    hass: HomeAssistant, entity_id: str, action: Callable[[str], None]
) -> None:
    """Run action once the entity has a state, or at once if none is due.

    Changing an entity ID removes the entity and adds it again under the new
    one. The entries that reference it reload when their reference is
    rewritten, and one that reloads before the entity is back would find, say,
    its real light gone.
    """
    registry_entry = er.async_get(hass).async_get(entity_id)
    entry = (
        hass.config_entries.async_get_entry(registry_entry.config_entry_id)
        if registry_entry is not None and registry_entry.config_entry_id
        else None
    )
    if (
        hass.states.get(entity_id) is not None
        or registry_entry is None
        or registry_entry.disabled
        or (entry is not None and entry.state is not ConfigEntryState.LOADED)
    ):
        action(entity_id)
        return

    @callback
    def _done(_event: object) -> None:
        unsub_state()
        unsub_timer()
        action(entity_id)

    unsub_state = async_track_state_change_event(hass, [entity_id], _done)
    unsub_timer = async_call_later(hass, ENTITY_ID_CHANGE_SETTLE_SECONDS, _done)


@callback
def _follow_entity_id_changes(
    hass: HomeAssistant,
    mapping: dict[str, str],
    only: Mapping[str, set[str]] | None = None,
) -> None:
    """Point every entry's references at the new entity IDs.

    Data and options are both rewritten; an entry that changed reloads. A
    former entity ID in `only` is rewritten in the entries it lists alone.
    """
    only = only or {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        ids = {
            old: new
            for old, new in mapping.items()
            if old not in only or entry.entry_id in only[old]
        }
        _async_update_references(
            hass,
            entry,
            data=_remap_references(
                entry.data, ids, _ENTITY_ID_KEYS, _ENTITY_ID_LIST_KEYS
            ),
            options=_remap_references(
                entry.options, ids, _ENTITY_ID_KEYS, _ENTITY_ID_LIST_KEYS
            ),
        )


def _entries_naming(hass: HomeAssistant, entity_id: str) -> set[str]:
    """Return the IDs of the entries that store this entity ID."""
    return {
        entry.entry_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entity_id in referenced_entity_ids(entry.data)
        or entity_id in referenced_entity_ids(entry.options)
    }


def current_references(
    hass: HomeAssistant, cfg: Mapping[str, Any]
) -> tuple[dict[str, Any], str | None]:
    """Return cfg with references at their new entity IDs, and one since removed.

    A form left open still holds the entity IDs it showed, which an entity ID change or
    a removal has since rewritten in every saved entry.
    """
    current = _remap_references(
        cfg,
        hass.data.get(DATA_ENTITY_ID_CHANGED, {}),
        _ENTITY_ID_KEYS,
        _ENTITY_ID_LIST_KEYS,
    )
    removed = hass.data.get(DATA_REMOVED, set())
    return current, next(
        (
            entity_id
            for entity_id in referenced_entity_ids(current)
            if entity_id in removed
        ),
        None,
    )


def referenced_entity_ids(cfg: Mapping[str, Any]) -> Iterator[str]:
    """Yield every entity ID cfg stores, in both settings sets too."""
    for settings in (
        cfg,
        cfg.get(CONF_OUTSIDE_SCHEDULE_SETTINGS),
        cfg.get(CONF_INSIDE_SCHEDULE_SETTINGS),
    ):
        if not isinstance(settings, Mapping):
            continue
        for key in _ENTITY_ID_KEYS:
            if isinstance(value := settings.get(key), str):
                yield value
        for key in _ENTITY_ID_LIST_KEYS:
            yield from settings.get(key) or ()


def _remap_references(
    cfg: Mapping[str, Any],
    mapping: Mapping[str, str | None],
    keys: tuple[str, ...],
    list_keys: tuple[str, ...],
) -> dict[str, Any]:
    """Return cfg with each mapped entity ID replaced, or dropped if mapped to None."""
    return _in_each_settings_set(
        cfg, lambda settings: _remap_settings(settings, mapping, keys, list_keys)
    )


def _in_each_settings_set(
    cfg: Mapping[str, Any],
    rewrite: Callable[[Mapping[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Return cfg rewritten at the top level and in both settings sets."""
    rewritten = rewrite(cfg)
    for settings_set in (CONF_OUTSIDE_SCHEDULE_SETTINGS, CONF_INSIDE_SCHEDULE_SETTINGS):
        if isinstance(settings := rewritten.get(settings_set), dict):
            rewritten[settings_set] = rewrite(settings)
    return rewritten


def _remap_settings(
    cfg: Mapping[str, Any],
    mapping: Mapping[str, str | None],
    keys: tuple[str, ...],
    list_keys: tuple[str, ...],
) -> dict[str, Any]:
    remapped = dict(cfg)
    for key in keys:
        value = remapped.get(key)
        if isinstance(value, str) and value in mapping:
            if mapping[value] is None:
                del remapped[key]
            else:
                remapped[key] = mapping[value]
    for key in list_keys:
        values = remapped.get(key)
        if values and any(e in mapping for e in values):
            # A list that already held the new entity ID must not hold it twice.
            remapped[key] = list(
                dict.fromkeys(
                    new for e in values if (new := mapping.get(e, e)) is not None
                )
            )
    return remapped


# The version 2 key of the one select entity that version 2.2 made a list.
_TURN_ON_SELECTION_ENTITY = "turn_on_selection_entity"
# The mirror schedule's definition before entry version 2.3.
_BINARY_SENSOR_DEFINITION = "binary_sensor"
# Entry version 2 renamed these settings keys after their field labels, in every
# settings set and in data and options alike.
_RENAMED_KEYS = {
    "light_timeout": CONF_TURN_OFF_TIMEOUT,
    "effect_timeout": CONF_EFFECT_DURATION,
    "warn_timeout": CONF_WARN_DURATION,
    "hold_entities": CONF_KEEP_ON_ENTITIES,
    "occupancy_entity": CONF_OCCUPANCY_SENSOR,
    "maintain_occupancy_entity": CONF_MAINTAIN_OCCUPANCY_SENSOR,
    "illuminance_entity": CONF_ILLUMINANCE_SENSOR,
    "schedule_entity": CONF_SCHEDULE_SENSOR,
    "door_entity": CONF_DOOR_SENSOR,
    "clear_on_unavailable_timeout": CONF_CLEAR_AFTER_UNAVAILABLE_TIMEOUT,
    "dim_step": CONF_BRIGHTNESS_STEP,
    "turn_on_select_entity": _TURN_ON_SELECTION_ENTITY,
    "turn_on_select_option": CONF_TURN_ON_SELECTION_OPTION,
    "turn_on_select_source_entity": CONF_TURN_ON_SELECTION_SOURCE_ENTITY,
}
# A sensor entry's source had the key that a light's sensor reference now has.
_RENAMED_SOURCE_KEYS = {
    ENTITY_TYPE_OCCUPANCY: {"occupancy_sensor": CONF_OCCUPANCY_SOURCE},
    ENTITY_TYPE_ILLUMINANCE: {"illuminance_sensor": CONF_ILLUMINANCE_SOURCE},
}
_RENAMED_MODES = {
    CONF_ILLUMINANCE_MODE: {"gate": ILLUMINANCE_MODE_GATE_ONLY},
    CONF_SCHEDULE_MODE: {"gate": SCHEDULE_MODE_GATE_TURN_OFF},
}


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Bring an entry saved by an earlier release up to the current version."""
    if entry.version > CONFIG_ENTRY_VERSION:
        return False  # saved by a later release, under keys unknown here
    steps: list[Callable[[Mapping[str, Any]], dict[str, Any]]] = []
    if entry.version < CONFIG_ENTRY_VERSION:
        keys = _RENAMED_KEYS | _RENAMED_SOURCE_KEYS.get(
            entry.data[CONF_ENTITY_TYPE], {}
        )
        steps.append(lambda cfg: _rename_settings(cfg, keys))
    if (entry.version, entry.minor_version) < (2, 2):
        steps.append(_list_turn_on_selection_entities)
    if (entry.version, entry.minor_version) < (2, 3):
        steps.append(_name_mirror_definition)
    data, options = entry.data, entry.options
    for step in steps:
        data = _in_each_settings_set(data, step)
        options = _in_each_settings_set(options, step)
    if steps:
        hass.config_entries.async_update_entry(
            entry,
            data=data,
            options=options,
            version=CONFIG_ENTRY_VERSION,
            minor_version=CONFIG_ENTRY_MINOR_VERSION,
        )
    return True


def _rename_settings(cfg: Mapping[str, Any], keys: Mapping[str, str]) -> dict[str, Any]:
    """Return cfg under the version-2 keys, every other value copied as it is."""
    renamed = {keys.get(key, key): value for key, value in cfg.items()}
    for key, modes in _RENAMED_MODES.items():
        mode = renamed.get(key)
        if isinstance(mode, str) and mode in modes:
            renamed[key] = modes[mode]
    return renamed


def _list_turn_on_selection_entities(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Return cfg with its one turn-on selection entity as a list, under the new key."""
    listed = dict(cfg)
    if entity_id := listed.pop(_TURN_ON_SELECTION_ENTITY, None):
        listed[CONF_TURN_ON_SELECTION_ENTITIES] = [entity_id]
    return listed


def _name_mirror_definition(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Return cfg with a mirror schedule's definition under its new value."""
    named = dict(cfg)
    if named.get(CONF_SCHEDULE_DEFINITION) == _BINARY_SENSOR_DEFINITION:
        named[CONF_SCHEDULE_DEFINITION] = SCHEDULE_DEFINITION_MIRROR
    return named


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a MoLight virtual entity from a config entry."""
    platforms = PLATFORMS_BY_ENTITY_TYPE.get(entry.data[CONF_ENTITY_TYPE], PLATFORMS)
    if _is_virtual_light(entry):
        platforms = [*platforms, *_picker_platform(hass, entry)]
    new_device = _prepare_device(hass, entry)
    # Seeded before the platforms load so the light can always read the
    # auto-off flag; the Auto-off switch overwrites it when it restores. A
    # switch disabled in the registry is not added and could never release
    # the hold, so its kept state is dropped, as a restart would drop it.
    auto_off_kept = hass.data.get(DATA_AUTO_OFF_KEPT, {}).pop(entry.entry_id, True)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        DATA_AUTO_OFF_ENABLED: auto_off_kept or _auto_off_switch_disabled(hass, entry),
        DATA_PLATFORMS: platforms,
    }
    # Reload the entry on an options edit so entities read the new entry settings.
    # Added before the platforms, as the picker can be used while the light loads.
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    if entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_REMOTE:
        # A Virtual Remote's runtime is the event-entity listener set up
        # here (torn down with the entry); its Last Action sensor rides the
        # normal platform forwarding below.
        entry.async_on_unload(async_setup_remote(hass, entry))
    # Once running, the Auto-off switch restores first, and the Events entity
    # listens first: the light seeds when added, reading the one and
    # sending on the other. The picker comes last: its entity ID follows the
    # light's. At startup one call, as HA bills all but the last import wait
    # (core #184898).
    calls = [platforms]
    if hass.state is CoreState.running:
        first, last = ("switch", "event"), ("select",)
        calls = [
            [platform for platform in platforms if platform in first],
            [platform for platform in platforms if platform not in first + last],
            [platform for platform in platforms if platform in last],
        ]
    for call in filter(None, calls):
        await hass.config_entries.async_forward_entry_setups(entry, call)
    if new_device is not None:
        # Not before: Home Assistant 2026.12 puts the area in new entity IDs.
        dr.async_get(hass).async_update_device(
            new_device, area_id=shared_area(hass, real_entity_ids(entry))
        )
    return True


@callback
def _picker_platform(hass: HomeAssistant, entry: ConfigEntry) -> list[str]:
    """Return the picker's platform for a light that offers a preset.

    For any other light, delete the picker it no longer needs: Home Assistant
    would keep it as an unavailable entity.
    """
    if offered_presets(hass, entry):
        return ["select"]
    registry = er.async_get(hass)
    if picker := registry.async_get_entity_id(
        "select", DOMAIN, f"{entry.entry_id}_settings_preset"
    ):
        registry.async_remove(picker)
    return []


@callback
def _prepare_device(hass: HomeAssistant, entry: ConfigEntry) -> str | None:
    """Create the entry's device; the entity that joins it hands it its area and name.

    Returns the ID of the device of a new entry, and None for any other.

    Home Assistant 2026.12 does not allow an entity named like its device to
    have an area of its own, and puts the device's name in front of a name that
    the user gave the entity. A remote's Last Action sensor is not named like its
    device, so it hands over only its area.
    """
    fields = device_fields(entry)
    if fields is None:
        return None
    devices = dr.async_get(hass)
    registry = er.async_get(hass)
    reg_entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    # A device whose entities were all deleted is not new either.
    new = not reg_entries and not dr.async_entries_for_config_entry(
        devices, entry.entry_id
    )
    device = devices.async_get_or_create(config_entry_id=entry.entry_id, **fields)
    last_action = f"{entry.entry_id}_last_action"
    for reg_entry in reg_entries:
        if (
            # Not the Auto-off switch, Events or the picker.
            reg_entry.unique_id not in (entry.entry_id, last_action)
            or reg_entry.device_id == device.id
        ):
            continue
        named_like_device = reg_entry.unique_id == entry.entry_id
        name = reg_entry.name if named_like_device else None
        # A device that MoLight 2.2.0 left behind may have older ones.
        devices.async_update_device(
            device.id,
            area_id=reg_entry.area_id or device.area_id,
            name_by_user=name or device.name_by_user,
        )
        registry.async_update_entity(
            reg_entry.entity_id,
            area_id=None,
            name=None if named_like_device else reg_entry.name,
        )
    return device.id if new else None


def _auto_off_switch_disabled(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Return True when the entry's Auto-off switch is disabled in the registry."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_auto_off"
    )
    reg_entry = registry.async_get(entity_id) if entity_id else None
    return reg_entry is not None and reg_entry.disabled


def _is_virtual_light(entry: ConfigEntry) -> bool:
    return entry_settings(entry).get(CONF_ENTITY_TYPE) in VIRTUAL_LIGHT_TYPES


async def _async_entry_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    if entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET:
        _async_preset_edited(hass, entry)
    else:
        await hass.config_entries.async_reload(entry.entry_id)


@callback
def _async_preset_edited(hass: HomeAssistant, preset: ConfigEntry) -> None:
    """Reload the lights that a preset is chosen on, and rename it in every picker.

    A light that only offers it is not reloaded, which would restart its timer.
    """
    async_dispatcher_send(hass, SIGNAL_PRESET_EDITED)
    for light in lights_offering(hass, preset):
        if entry_settings(light).get(CONF_SETTINGS_PRESET) == preset.entry_id:
            hass.config_entries.async_schedule_reload(light.entry_id)


@callback
def _async_update_references(
    hass: HomeAssistant, entry: ConfigEntry, **changes: Any
) -> None:
    """Store an entry's rewritten references.

    A disabled preset stays in use but has no listener to reload its lights.
    """
    if (
        hass.config_entries.async_update_entry(entry, **changes)
        and entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET
        and not entry.update_listeners
    ):
        _async_preset_edited(hass, entry)


@callback
def _async_take_off_lights(hass: HomeAssistant, preset: ConfigEntry) -> None:
    """Take a deleted preset off the lights that offer it.

    One that had it chosen goes back to its own settings.
    """
    for light in lights_offering(hass, preset):
        settings = settings_as_options(entry_settings(light))
        settings[CONF_SETTINGS_PRESETS] = [
            entry_id
            for entry_id in settings[CONF_SETTINGS_PRESETS]
            if entry_id != preset.entry_id
        ]
        if settings.get(CONF_SETTINGS_PRESET) == preset.entry_id:
            del settings[CONF_SETTINGS_PRESET]
        hass.config_entries.async_update_entry(light, options=settings)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a MoLight config entry."""
    platforms = (
        hass.data.get(DOMAIN, {}).get(entry.entry_id, {}).get(DATA_PLATFORMS, PLATFORMS)
    )
    unload_ok = await hass.config_entries.async_unload_platforms(entry, platforms)
    if unload_ok:
        if _is_virtual_light(entry) and not hass.is_stopping:
            # Its edits may have dropped a shared light named in another light's issue.
            async_check_shared_members(hass)
        # A corrected entry starts clean; one still broken raises them again.
        async_clear_entry_issues(hass, entry.entry_id)
        entry_data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, {})
        hass.data.setdefault(DATA_AUTO_OFF_KEPT, {})[entry.entry_id] = entry_data.get(
            DATA_AUTO_OFF_ENABLED, True
        )
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove references to a removed entry's entities from surviving entries.

    Runs before HA clears the entity registry, so the removed entry's entity
    ids can still be resolved. Every surviving entry that referenced one of
    them is updated (which reloads it), so lights lose their sensor instead of
    keeping a reference to an entity that no longer exists.
    """
    async_clear_entry_issues(hass, entry.entry_id)
    if _is_virtual_light(entry):
        async_check_shared_members(hass)  # the entry is already gone from the list
    hass.data.get(DATA_AUTO_OFF_KEPT, {}).pop(entry.entry_id, None)
    if watch := hass.data.get(DATA_SCHEDULE_WATCH, {}).pop(entry.entry_id, None):
        watch.unsub()
    if entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET:
        _async_take_off_lights(hass, entry)
    registry = er.async_get(hass)
    removed = {
        e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    # Entities deleted from the registry earlier, unless another took the entity
    # ID since.
    removed.update(
        deleted.entity_id
        for deleted in registry.deleted_entities.values()
        if deleted.config_entry_id == entry.entry_id
        and registry.async_get(deleted.entity_id) is None
    )
    if not removed:
        return
    hass.data.setdefault(DATA_REMOVED, set()).update(removed)
    async_clear_issues_naming(hass, removed)
    # The unload left restored placeholders that read as a reload in
    # progress; drop them now, as HA's registry cleanup would after the
    # reloads below, so the watchers see the removal for what it is.
    for entity_id in removed:
        state = hass.states.get(entity_id)
        if state is not None and state.attributes.get(ATTR_RESTORED):
            hass.states.async_remove(entity_id)
    # Some HA versions dispatch tracked state changes one loop iteration
    # later; yield once so the removed entities' unavailable state reaches the
    # entries that watched them before the reloads below unsubscribe those
    # listeners.
    await asyncio.sleep(0)

    for other in hass.config_entries.async_entries(DOMAIN):
        if other.entry_id == entry.entry_id:
            continue
        cfg = entry_settings(other)
        cleaned = _remap_references(
            cfg, dict.fromkeys(removed), _REFERENCE_KEYS, _REFERENCE_LIST_KEYS
        )
        if cleaned == cfg:
            continue
        _async_update_references(hass, other, options=settings_as_options(cleaned))
