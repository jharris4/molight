"""Diagnostics for a MoLight config entry.

The download holds the entry's data and options, the state of every entity it created
and of every entity it references, those its triggers name included, and which other
MoLight entries reference it. A light that uses a settings preset adds the settings
it resolves to, and a preset adds the lights that offer it. Webhook IDs, coordinates,
network addresses, user IDs and access tokens are redacted.
Home Assistant adds the integration's Repairs issues itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import valid_entity_id
from homeassistant.helpers import entity_registry as er

from . import referenced_entity_ids
from .const import (
    CONF_ENTITY_TYPE,
    CONF_INSIDE_SCHEDULE_SETTINGS,
    CONF_OUTSIDE_SCHEDULE_SETTINGS,
    CONF_TURN_OFF_TRIGGERS,
    CONF_TURN_ON_TRIGGERS,
    DOMAIN,
    ENTITY_TYPE_LIGHT_PRESET,
)
from .helpers import (
    active_light_settings,
    chosen_preset,
    entry_settings,
    lights_offering,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

# A webhook trigger's secret, and what places or identifies a person or tracker.
_TO_REDACT = frozenset(
    {
        "webhook_id",
        "latitude",
        "longitude",
        "gps_accuracy",
        "altitude",
        "ip",
        "mac",
        "user_id",
        "access_token",
        "entity_picture",
    }
)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    registry = er.async_get(hass)
    cfg = entry_settings(entry)
    preset = chosen_preset(hass, entry)
    resolved = active_light_settings(hass, entry) if preset else {}
    own = er.async_entries_for_config_entry(registry, entry.entry_id)
    own_ids = {reg_entry.entity_id for reg_entry in own}
    others = [
        other
        for other in hass.config_entries.async_entries(DOMAIN)
        if other.entry_id != entry.entry_id
    ]
    owners = {
        reg_entry.entity_id: other
        for other in others
        for reg_entry in er.async_entries_for_config_entry(registry, other.entry_id)
    }
    payload = {
        "entry": {
            **_summary(entry),
            "state": entry.state.value,
            "disabled_by": entry.disabled_by,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "entities": [
            {
                "entity_id": reg_entry.entity_id,
                "unique_id": reg_entry.unique_id,
                "disabled_by": reg_entry.disabled_by,
                **_state_of(hass, reg_entry.entity_id),
            }
            for reg_entry in own
        ],
        "references": {
            entity_id: {
                **_state_of(hass, entity_id),
                "molight_entry": (
                    _summary(owners[entity_id]) if entity_id in owners else None
                ),
            }
            for entity_id in sorted(
                {
                    entity_id
                    for settings in (cfg, resolved)
                    for named in (referenced_entity_ids, _trigger_entity_ids)
                    for entity_id in named(settings)
                }
            )
        },
        "referenced_by": [
            _summary(other)
            for other in others
            if own_ids & set(referenced_entity_ids(entry_settings(other)))
        ],
        "runtime": dict(hass.data.get(DOMAIN, {}).get(entry.entry_id, {})),
    }
    if preset is not None:
        payload["settings_preset"] = _summary(preset)
        payload["resolved_settings"] = resolved
    if cfg[CONF_ENTITY_TYPE] == ENTITY_TYPE_LIGHT_PRESET:
        payload["offered_by"] = [_summary(o) for o in lights_offering(hass, entry)]
    return async_redact_data(payload, _TO_REDACT)


def _trigger_entity_ids(cfg: Mapping[str, Any]) -> Iterator[str]:
    """Yield every entity ID that the stored triggers name, in both settings sets too.

    Read from the triggers' `entity_id` keys, wherever a trigger keeps them; a
    device trigger's entity registry ID is not one.
    """

    def _named(value: Any) -> Iterator[str]:
        if isinstance(value, Mapping):
            for key, inner in value.items():
                if key != "entity_id":
                    yield from _named(inner)
                elif isinstance(inner, str):
                    yield inner
                elif isinstance(inner, list):
                    yield from (item for item in inner if isinstance(item, str))
        elif isinstance(value, list):
            for inner in value:
                yield from _named(inner)

    for settings in (
        cfg,
        cfg.get(CONF_OUTSIDE_SCHEDULE_SETTINGS),
        cfg.get(CONF_INSIDE_SCHEDULE_SETTINGS),
    ):
        if isinstance(settings, Mapping):
            for key in (CONF_TURN_ON_TRIGGERS, CONF_TURN_OFF_TRIGGERS):
                yield from filter(valid_entity_id, _named(settings.get(key)))


def _summary(entry: ConfigEntry) -> dict[str, Any]:
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "entity_type": entry.data.get(CONF_ENTITY_TYPE),
    }


def _state_of(hass: HomeAssistant, entity_id: str) -> dict[str, Any]:
    state = hass.states.get(entity_id)
    if state is None:
        return {"state": None}
    return {
        "state": state.state,
        "attributes": dict(state.attributes),
        "last_changed": state.last_changed.isoformat(),
        "last_updated": state.last_updated.isoformat(),
    }
