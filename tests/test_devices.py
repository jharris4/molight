"""The device of each light, sensor, schedule and remote, which groups its entities.

An entry from a release without devices gains one at its first start, and the
area of its light or sensor moves to it, as does a name that the user gave that
entity; a remote's Last Action sensor keeps its name. Home Assistant 2026.12 does
not allow an entity named like its device to have an area of its own, and puts the
device's name in front of the entity's.

A new entry's device starts in the area of its real lights, source sensors or
buttons. A schedule's starts without one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant import config_entries
from homeassistant.components.homeassistant.exposed_entities import (
    async_expose_entity,
    async_should_expose,
)
from homeassistant.const import EntityCategory
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    intent,
    issue_registry as ir,
)
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.molight import (
    binary_sensor,
    event,
    helpers,
    light,
    sensor,
    switch,
)
from custom_components.molight.config_flow import SECTION_ADVANCED
from custom_components.molight.const import (
    AFFIX_TARGET_ENTITY_ID,
    CONF_AFFIX_PREFIX,
    CONF_AFFIX_TARGET,
    CONF_CONFIRM_CONVERSION,
    CONF_CONVERT_LIGHTS,
    CONF_ENTITY_ID,
    CONF_ENTITY_TYPE,
    CONF_ILLUMINANCE_SOURCE,
    CONF_ILLUMINANCE_THRESHOLD,
    CONF_LIGHTS,
    CONF_MAINTAIN_SENSORS,
    CONF_NAME,
    CONF_OCCUPANCY_SOURCE,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OFF_BUTTONS_DOUBLE,
    CONF_ON_BUTTONS_SINGLE,
    CONF_SCHEDULE_DEFINITION,
    CONF_SCHEDULE_INPUTS,
    CONF_SCHEDULE_SOURCE,
    CONF_SELECTED_ENTITIES,
    CONF_TARGET_LIGHTS,
    CONF_TIME_WINDOWS,
    CONF_TRIGGER_SENSORS,
    CONF_TURN_OFF_TIMEOUT,
    DEVICE_MODELS,
    DOMAIN,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_REMOTE,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    PLATFORMS_BY_ENTITY_TYPE,
    SCHEDULE_DEFINITION_BINARY_SENSOR,
    SCHEDULE_MODE_GATE_TURN_OFF,
)
from tests.conftest import (
    make_light_entry,
    make_scheduled_light_entry,
    restart_entries,
    settle,
    setup_entries,
)
from tests.real_entities import RealLight, RealSelect, add_real
from tests.test_config_flow import (
    EMPTY_LIGHT_SECTIONS,
    _light_group,
    _reach_discovery_select,
    _start_create,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

NAME = "Hall"
KINDS = [
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_SCHEDULED_LIGHT,
    ENTITY_TYPE_OCCUPANCY,
    ENTITY_TYPE_COMBINED_OCCUPANCY,
    ENTITY_TYPE_ILLUMINANCE,
    ENTITY_TYPE_SCHEDULE,
    ENTITY_TYPE_COMBINED_SCHEDULE,
    ENTITY_TYPE_REMOTE,
]
# The light or sensor of these has the device's name, and a real entity's area.
NAMED_KINDS = [kind for kind in KINDS if kind != ENTITY_TYPE_REMOTE]
REAL_KINDS = [kind for kind in KINDS if "schedule" not in kind or "light" in kind]
LIGHT_IDS = {
    "light.hall": "Hall",
    "switch.hall_auto_off": "Hall Auto-off",
    "event.hall_events": "Hall Events",
}
SENSOR_IDS = {"binary_sensor.hall": "Hall", "event.hall_events": "Hall Events"}
REMOTE_IDS = {"sensor.hall_last_action": "Hall Last Action"}
WINDOWS = [{"start": {"time": "07:00"}, "end": {"time": "22:00"}}]


def _entry(kind: str, name: str = NAME) -> MockConfigEntry:
    if kind == ENTITY_TYPE_LIGHT:
        return make_light_entry(name=name)
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        return make_scheduled_light_entry(name=name)
    data: dict[str, Any] = {CONF_ENTITY_TYPE: kind, CONF_NAME: name}
    data |= {
        ENTITY_TYPE_OCCUPANCY: {
            CONF_OCCUPANCY_SOURCE: "binary_sensor.pir",
            CONF_OCCUPANCY_TIMEOUT: 30,
        },
        ENTITY_TYPE_COMBINED_OCCUPANCY: {CONF_TRIGGER_SENSORS: ["binary_sensor.pir"]},
        ENTITY_TYPE_ILLUMINANCE: {
            CONF_ILLUMINANCE_SOURCE: "sensor.lux",
            CONF_ILLUMINANCE_THRESHOLD: 10.0,
        },
        ENTITY_TYPE_SCHEDULE: {CONF_TIME_WINDOWS: WINDOWS},
        ENTITY_TYPE_COMBINED_SCHEDULE: {
            CONF_SCHEDULE_INPUTS: ["binary_sensor.settings_schedule"]
        },
        ENTITY_TYPE_REMOTE: {
            CONF_ON_BUTTONS_SINGLE: ["event.button"],
            CONF_TARGET_LIGHTS: ["light.real_1"],
        },
    }[kind]
    return MockConfigEntry(domain=DOMAIN, data=data)


def _names(kind: str) -> dict[str, str]:
    """Return the friendly name of each of the entry's entities."""
    if "light" in kind:
        return LIGHT_IDS
    if kind == ENTITY_TYPE_REMOTE:
        return REMOTE_IDS
    if "occupancy" in kind:
        return SENSOR_IDS
    return {"binary_sensor.hall": "Hall"}


def _main(kind: str) -> str:
    return next(iter(_names(kind)))


@pytest.fixture(autouse=True)
async def _home(hass: HomeAssistant) -> None:
    """Real entities, and what exposing one to Assist needs."""
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("light.real_1", "off")
    hass.states.async_set("binary_sensor.pir", "off")
    hass.states.async_set("sensor.lux", "5")
    hass.states.async_set("event.button", "unknown")
    hass.states.async_set("binary_sensor.settings_schedule", "off")


@pytest.fixture
def yard(hass: HomeAssistant) -> str:
    return ar.async_get(hass).async_create("Front Yard").id


@pytest.fixture
def garage(hass: HomeAssistant) -> str:
    return ar.async_get(hass).async_create("Garage").id


def _without_devices(patch: pytest.MonkeyPatch) -> None:
    """Make every entity as a release without devices does, with its full name."""
    patch.setattr(helpers, "DEVICE_MODELS", {})
    for cls, suffix in (
        (light.VirtualLight, ""),
        (binary_sensor.VirtualOccupancySensor, ""),
        (binary_sensor.VirtualCombinedOccupancySensor, ""),
        (binary_sensor.VirtualIlluminanceSensor, ""),
        (binary_sensor.VirtualScheduleSensor, ""),
        (binary_sensor.VirtualCombinedScheduleSensor, ""),
        (sensor.RemoteLastActionSensor, " Last Action"),
        (switch.AutoOffSwitch, " Auto-off"),
        (event.MoLightEvents, " Events"),
    ):

        def _init(
            self: Any, *args: Any, _new: Any = cls.__init__, _suffix: str = suffix
        ) -> None:
            _new(self, *args)
            entry = next(arg for arg in args if isinstance(arg, MockConfigEntry))
            self._attr_has_entity_name = False
            self._attr_name = helpers.entry_settings(entry)[CONF_NAME] + _suffix

        patch.setattr(cls, "__init__", _init)


async def _set_up_without_device(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, *entries: MockConfigEntry
) -> None:
    """Set the entries up as a release without devices does."""
    with monkeypatch.context() as patch:
        _without_devices(patch)
        await setup_entries(hass, *entries)
        await settle(hass)
    for entry in entries:
        assert _devices(hass, entry) == []


def _devices(hass: HomeAssistant, entry: MockConfigEntry) -> list[dr.DeviceEntry]:
    return dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)


def _device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    (device,) = _devices(hass, entry)
    return device


def _registered(hass: HomeAssistant, entity_id: str) -> er.RegistryEntry:
    return er.async_get(hass).async_get(entity_id)


def _friendly_names(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, str]:
    return {
        reg_entry.entity_id: hass.states.get(reg_entry.entity_id).name
        for reg_entry in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
    }


def _area(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the area that a template sees an entity in."""
    return Template(f"{{{{ area_id('{entity_id}') }}}}", hass).async_render()


def _entity_issues(hass: HomeAssistant) -> list[str]:
    """Return Home Assistant's own issues about an entity, not about its setup."""
    return [
        issue.translation_key
        for issue in ir.async_get(hass).issues.values()
        if issue.domain == "homeassistant"
        and "entity_id" in (issue.translation_placeholders or {})
    ]


def _assist_finds(hass: HomeAssistant, **asked: Any) -> list[str]:
    result = intent.async_match_targets(
        hass, intent.MatchTargetsConstraints(assistant="conversation", **asked)
    )
    return [state.entity_id for state in result.states]


@pytest.mark.parametrize("kind", KINDS)
async def test_new_entry_groups_its_entities(hass: HomeAssistant, kind: str) -> None:
    """The entities share one device with the entry's name, named as before."""
    entry = _entry(kind)
    await setup_entries(hass, entry)
    await settle(hass)

    device = _device(hass, entry)
    assert device.identifiers == {(DOMAIN, entry.entry_id)}
    assert (device.name, device.manufacturer, device.model) == (
        NAME,
        "MoLight",
        DEVICE_MODELS[kind],
    )
    assert device.area_id is None
    assert _friendly_names(hass, entry) == _names(kind)
    for entity_id in _names(kind):
        assert _registered(hass, entity_id).device_id == device.id


def test_every_entry_with_an_entity_gets_a_device() -> None:
    """Only a preset has no entities, and so no device."""
    assert (
        set(KINDS)
        == set(DEVICE_MODELS)
        == {kind for kind, platforms in PLATFORMS_BY_ENTITY_TYPE.items() if platforms}
    )


@pytest.mark.parametrize("restart", [True, False], ids=["restart", "reload"])
@pytest.mark.parametrize("kind", KINDS)
async def test_upgrade_moves_the_area_to_the_device(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    yard: str,
    kind: str,
    restart: bool,
) -> None:
    """The light or sensor stays in its area, which its other entities join."""
    entry = _entry(kind)
    main = _main(kind)
    await _set_up_without_device(hass, monkeypatch, entry)
    er.async_get(hass).async_update_entity(main, area_id=yard)
    async_expose_entity(hass, "conversation", main, should_expose=True)

    if restart:
        await restart_entries(hass, entry)
    else:
        await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)

    assert _device(hass, entry).area_id == yard
    assert _registered(hass, main).area_id is None
    assert _friendly_names(hass, entry) == _names(kind)
    assert {_area(hass, entity_id) for entity_id in _names(kind)} == {yard}
    assert _entity_issues(hass) == []
    domain = main.split(".")[0]
    name = _names(kind)[main]
    assert _assist_finds(hass, name=name) == [main]
    assert _assist_finds(hass, name=name, area_name="Front Yard") == [main]
    assert _assist_finds(hass, area_name="Front Yard", domains={domain}) == [main]


@pytest.mark.parametrize("restart", [True, False], ids=["restart", "reload"])
@pytest.mark.parametrize("main_id", ["hall", "attic"], ids=["as named", "renamed"])
@pytest.mark.parametrize(
    "kind", [kind for kind in KINDS if "event.hall_events" in _names(kind)]
)
async def test_upgrade_from_before_the_events_entity_leaves_the_area_out_of_its_id(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    yard: str,
    kind: str,
    main_id: str,
    restart: bool,
) -> None:
    """MoLight 2.0.0 added it, and by now the device it joins has an area.

    Its ID comes from the name, as in 2.0.0, also if the light's was changed.
    """
    entry = _entry(kind)
    main = _main(kind)
    with monkeypatch.context() as patch:
        patch.setattr(event, "_EVENT_TYPES", {})
        await _set_up_without_device(hass, monkeypatch, entry)
    assert _registered(hass, "event.hall_events") is None
    er.async_get(hass).async_update_entity(
        main, area_id=yard, new_entity_id=f"{main.split('.')[0]}.{main_id}"
    )
    await settle(hass)

    if restart:
        await restart_entries(hass, entry)
    else:
        await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)

    assert _device(hass, entry).area_id == yard
    (events,) = (
        reg_entry.entity_id
        for reg_entry in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
        if reg_entry.domain == "event"
    )
    assert events == "event.hall_events"


@pytest.mark.parametrize("in_area", [True, False], ids=["area", "no area"])
@pytest.mark.parametrize("kind", NAMED_KINDS)
async def test_upgrade_moves_the_users_name_to_the_device(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    yard: str,
    kind: str,
    in_area: bool,
) -> None:
    """A light or sensor renamed in Home Assistant keeps that name, also for Assist.

    Its other entities follow it.
    """
    entry = _entry(kind)
    main = _main(kind)
    await _set_up_without_device(hass, monkeypatch, entry)
    er.async_get(hass).async_update_entity(
        main, name="Porch Lamp", area_id=yard if in_area else None
    )
    async_expose_entity(hass, "conversation", main, should_expose=True)

    for _ in range(2):
        await restart_entries(hass, entry)
        await settle(hass)

        device = _device(hass, entry)
        assert (device.name, device.name_by_user) == (NAME, "Porch Lamp")
        assert _registered(hass, main).name is None
        assert _area(hass, main) == (yard if in_area else None)
        assert _friendly_names(hass, entry) == {
            entity_id: name.replace(NAME, "Porch Lamp")
            for entity_id, name in _names(kind).items()
        }
        assert _assist_finds(hass, name="Porch Lamp") == [main]
        assert _entity_issues(hass) == []


async def test_upgrade_leaves_a_renamed_last_action_sensor(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, yard: str
) -> None:
    """Its area moves and its name stays, with the device's in front on newer ones."""
    entry = _entry(ENTITY_TYPE_REMOTE)
    main = _main(ENTITY_TYPE_REMOTE)
    await _set_up_without_device(hass, monkeypatch, entry)
    er.async_get(hass).async_update_entity(main, name="Latest", area_id=yard)

    for _ in range(2):
        await restart_entries(hass, entry)
        await settle(hass)

        device = _device(hass, entry)
        assert (device.name_by_user, device.area_id) == (None, yard)
        reg_entry = _registered(hass, main)
        assert (reg_entry.name, reg_entry.area_id) == ("Latest", None)
        prefixed = hasattr(er, "async_get_full_entity_name")
        assert _friendly_names(hass, entry) == {
            main: "Hall Latest" if prefixed else "Latest"
        }
        assert _entity_issues(hass) == []


async def test_upgrade_leaves_a_renamed_auto_off_switch(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its name stays its own; newer Home Assistant puts the device's in front."""
    entry = _entry(ENTITY_TYPE_LIGHT)
    await _set_up_without_device(hass, monkeypatch, entry)
    er.async_get(hass).async_update_entity("switch.hall_auto_off", name="Hold")

    await restart_entries(hass, entry)

    prefixed = hasattr(er, "async_get_full_entity_name")
    assert _device(hass, entry).name_by_user is None
    assert _friendly_names(hass, entry) == {
        **LIGHT_IDS,
        "switch.hall_auto_off": "Hall Hold" if prefixed else "Hold",
    }


async def test_second_upgrade_takes_the_newer_area_and_name(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, yard: str, garage: str
) -> None:
    """Going back to a release without devices leaves the device behind.

    What the user then gives the light is newer than what the device has.
    """
    entry = _entry(ENTITY_TYPE_LIGHT)
    registry = er.async_get(hass)
    await _set_up_without_device(hass, monkeypatch, entry)
    registry.async_update_entity("light.hall", name="Old", area_id=yard)
    await restart_entries(hass, entry)

    for name, area in (("New", garage), (None, None)):
        with monkeypatch.context() as patch:
            _without_devices(patch)
            await restart_entries(hass, entry)
        assert _registered(hass, "light.hall").device_id is None
        registry.async_update_entity("light.hall", name=name, area_id=area)

        await restart_entries(hass, entry)

        # Given nothing new, the light takes back what the device still has.
        device = _device(hass, entry)
        assert (device.name_by_user, device.area_id) == ("New", garage)
        assert _area(hass, "light.hall") == garage
        assert hass.states.get("light.hall").name == "New"
        assert _entity_issues(hass) == []


async def test_renamed_device_renames_its_entities(hass: HomeAssistant) -> None:
    """So it does for an Auto-off switch that was deleted and comes back later."""
    entry = _entry(ENTITY_TYPE_LIGHT)
    await setup_entries(hass, entry)
    device_id = _device(hass, entry).id

    dr.async_get(hass).async_update_device(device_id, name_by_user="Stairs")
    await settle(hass)
    renamed = {"Stairs", "Stairs Auto-off", "Stairs Events"}
    assert set(_friendly_names(hass, entry).values()) == renamed

    er.async_get(hass).async_remove("switch.hall_auto_off")
    await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert set(_friendly_names(hass, entry).values()) == renamed


async def test_upgrade_without_an_area(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, garage: str
) -> None:
    """An Auto-off switch with an area keeps it, and gives the device none."""
    entry = _entry(ENTITY_TYPE_LIGHT)
    await _set_up_without_device(hass, monkeypatch, entry)
    er.async_get(hass).async_update_entity("switch.hall_auto_off", area_id=garage)

    await restart_entries(hass, entry)

    assert _device(hass, entry).area_id is None
    assert _registered(hass, "switch.hall_auto_off").area_id == garage
    assert _area(hass, "light.hall") is None
    assert _entity_issues(hass) == []


@pytest.mark.parametrize("kind", KINDS)
async def test_upgrade_moves_the_area_of_a_disabled_entity(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, yard: str, kind: str
) -> None:
    """A disabled light or sensor is in its area once it is enabled again."""
    entry = _entry(kind)
    main = _main(kind)
    registry = er.async_get(hass)
    await _set_up_without_device(hass, monkeypatch, entry)
    registry.async_update_entity(
        main, area_id=yard, disabled_by=er.RegistryEntryDisabler.USER
    )

    await restart_entries(hass, entry)
    assert hass.states.get(main) is None
    assert _device(hass, entry).area_id == yard
    assert _registered(hass, main).area_id is None

    registry.async_update_entity(main, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert _area(hass, main) == yard
    assert _friendly_names(hass, entry) == _names(kind)
    assert _entity_issues(hass) == []


@pytest.mark.parametrize("restart", [True, False], ids=["restart", "reload"])
async def test_area_set_after_the_upgrade_is_the_users(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    yard: str,
    garage: str,
    restart: bool,
) -> None:
    """The area moves once: a later start leaves every area as the user set it."""
    entry = _entry(ENTITY_TYPE_LIGHT)
    registry = er.async_get(hass)
    await _set_up_without_device(hass, monkeypatch, entry)
    registry.async_update_entity("light.hall", area_id=yard)
    await restart_entries(hass, entry)

    async def _start() -> None:
        if restart:
            await restart_entries(hass, entry)
        else:
            await hass.config_entries.async_reload(entry.entry_id)
        await settle(hass)

    before = _device(hass, entry), _registered(hass, "light.hall")
    await _start()
    assert (_device(hass, entry), _registered(hass, "light.hall")) == before

    # With a name of its own, 2026.12 lets the light have an area too.
    registry.async_update_entity("light.hall", name="Lamp", area_id=garage)
    await _start()
    assert _registered(hass, "light.hall").area_id == garage
    assert _device(hass, entry).area_id == yard

    registry.async_update_entity("light.hall", area_id=None)
    dr.async_get(hass).async_update_device(_device(hass, entry).id, area_id=None)
    await _start()
    assert _device(hass, entry).area_id is None
    assert _area(hass, "light.hall") is None


async def test_new_name_in_the_form_renames_the_device(hass: HomeAssistant) -> None:
    """The device follows the entry's name, until the user names the device."""
    entry = _entry(ENTITY_TYPE_LIGHT)
    await setup_entries(hass, entry)
    device_id = _device(hass, entry).id

    hass.config_entries.async_update_entry(
        entry, options={**entry.data, CONF_NAME: "Landing"}
    )
    await settle(hass)
    device = _device(hass, entry)
    assert (device.id, device.name) == (device_id, "Landing")
    assert _friendly_names(hass, entry) == {
        entity_id: name.replace("Hall", "Landing")
        for entity_id, name in LIGHT_IDS.items()
    }

    dr.async_get(hass).async_update_device(device_id, name_by_user="Stairs")
    hass.config_entries.async_update_entry(
        entry, options={**entry.data, CONF_NAME: "Attic"}
    )
    await settle(hass)
    device = _device(hass, entry)
    assert (device.name, device.name_by_user) == ("Attic", "Stairs")
    assert hass.states.get("light.hall").name == "Stairs"


@pytest.mark.parametrize("kind", KINDS)
async def test_new_name_renames_every_kind(hass: HomeAssistant, kind: str) -> None:
    """The entities follow the entry's name, and keep their entity IDs."""
    entry = _entry(kind)
    await setup_entries(hass, entry)

    hass.config_entries.async_update_entry(
        entry, options={**entry.data, CONF_NAME: "Landing"}
    )
    await settle(hass)

    assert _device(hass, entry).name == "Landing"
    assert _friendly_names(hass, entry) == {
        entity_id: name.replace(NAME, "Landing")
        for entity_id, name in _names(kind).items()
    }


async def _convert(hass: HomeAssistant, direction: str) -> None:
    """Convert the light through the Convert virtual lights flow."""
    flow = hass.config_entries.flow
    result = await flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    for step in (
        {"next_step_id": "convert_lights"},
        {"next_step_id": direction},
        {CONF_CONVERT_LIGHTS: ["light.hall"]},
        {CONF_CONFIRM_CONVERSION: True},
    ):
        result = await flow.async_configure(result["flow_id"], step)
    assert result["reason"] == "conversion_done"
    await settle(hass)


async def test_convert_keeps_the_device(hass: HomeAssistant, yard: str) -> None:
    """Convert virtual lights keeps the device, its area and its user's name."""
    entry = make_light_entry(
        name=NAME,
        schedule="binary_sensor.settings_schedule",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    await setup_entries(hass, entry)
    device_id = _device(hass, entry).id
    dr.async_get(hass).async_update_device(
        device_id, area_id=yard, name_by_user="Stairs"
    )

    for direction, kind in (
        ("convert_to_scheduled", ENTITY_TYPE_SCHEDULED_LIGHT),
        ("convert_to_regular", ENTITY_TYPE_LIGHT),
    ):
        await _convert(hass, direction)

        assert entry.data[CONF_ENTITY_TYPE] == kind
        device = _device(hass, entry)
        assert (device.id, device.area_id, device.name_by_user, device.model) == (
            device_id,
            yard,
            "Stairs",
            DEVICE_MODELS[kind],
        )
        assert {_registered(hass, entity_id).device_id for entity_id in LIGHT_IDS} == {
            device_id
        }


@pytest.mark.parametrize("kind", KINDS)
async def test_deleted_entry_leaves_no_device(hass: HomeAssistant, kind: str) -> None:
    """Deleting the entry deletes its device."""
    entry = _entry(kind)
    await setup_entries(hass, entry)
    device_id = _device(hass, entry).id

    await hass.config_entries.async_remove(entry.entry_id)
    await settle(hass)

    assert _devices(hass, entry) == []
    assert dr.async_get(hass).async_get(device_id) is None


class _Presets(RealSelect):
    """A select that counts its calls."""

    selected = 0

    async def async_select_option(self, option: str) -> None:
        self.selected += 1
        await super().async_select_option(option)


@pytest.mark.parametrize("inner_has_device", [False, True])
async def test_wrapped_light_is_not_on_the_device_of_the_turn_on_selection(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, inner_has_device: bool
) -> None:
    """A wrapped light that missed a turn-on gets it without a selection call.

    The select entity belongs to the strip next to it, so it says nothing about
    the wrapped light, whether that light has a device of its own or none.
    """
    if not inner_has_device:
        _without_devices(monkeypatch)
    lamp, strip, presets = RealLight("lamp"), RealLight("strip"), _Presets("theme")
    await add_real(hass, lamp)
    await add_real(hass, strip)
    await add_real(hass, presets)
    wled = MockConfigEntry(domain="wled")
    wled.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=wled.entry_id, identifiers={("wled", "strip")}
    )
    for entity_id in (strip.entity_id, presets.entity_id):
        er.async_get(hass).async_update_entity(entity_id, device_id=device.id)
    inner = make_light_entry(name="Inner", lights=[lamp.entity_id])
    outer = make_light_entry(
        name="Outer",
        lights=["light.inner", strip.entity_id],
        turn_on_selection_entities=[presets.entity_id],
        turn_on_selection_option="Bright",
    )
    await setup_entries(hass, inner, outer)
    await settle(hass)
    assert bool(_registered(hass, "light.inner").device_id) == inner_has_device

    assert await hass.config_entries.async_unload(inner.entry_id)
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.outer"}, blocking=True
    )
    await settle(hass)
    assert presets.selected == 1
    assert hass.states.get(lamp.entity_id).state == "off"

    assert await hass.config_entries.async_setup(inner.entry_id)
    await settle(hass)
    assert hass.states.get(lamp.entity_id).state == "on"
    assert presets.selected == 1


REAL_CLASSES = {"binary_sensor": "motion", "sensor": "illuminance", "event": "button"}


def _real(
    hass: HomeAssistant,
    entity_id: str,
    area: str | None = None,
    *,
    device_area: str | None = None,
    name: str | None = None,
) -> None:
    """Register a real entity on a device of its own, each in the area given."""
    integration = MockConfigEntry(domain="real_brand")
    integration.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=integration.entry_id, identifiers={("real_brand", entity_id)}
    )
    devices.async_update_device(device.id, area_id=device_area)
    domain, object_id = entity_id.split(".")
    registry = er.async_get(hass)
    reg_entry = registry.async_get_or_create(
        domain,
        "real_brand",
        object_id,
        config_entry=integration,
        device_id=device.id,
        original_name=name or object_id,  # 2026.12 wants one for an own area
        suggested_object_id=object_id,
        original_device_class=REAL_CLASSES.get(domain),
    )
    assert reg_entry.entity_id == entity_id
    registry.async_update_entity(entity_id, area_id=area)
    hass.states.async_set(
        entity_id,
        {"sensor": "5", "event": "unknown"}.get(domain, "off"),
        {"friendly_name": name or object_id},
    )


def _wrapping(kind: str, *real: str) -> MockConfigEntry:
    """Return an entry with these real lights, source sensors or buttons."""
    if kind == ENTITY_TYPE_LIGHT:
        return make_light_entry(name=NAME, lights=list(real))
    if kind == ENTITY_TYPE_SCHEDULED_LIGHT:
        return make_scheduled_light_entry(name=NAME, lights=list(real))
    data: dict[str, Any] = {CONF_ENTITY_TYPE: kind, CONF_NAME: NAME}
    if kind == ENTITY_TYPE_OCCUPANCY:
        (source,) = real
        data |= {CONF_OCCUPANCY_SOURCE: source, CONF_OCCUPANCY_TIMEOUT: 30}
    elif kind == ENTITY_TYPE_ILLUMINANCE:
        (source,) = real
        data |= {CONF_ILLUMINANCE_SOURCE: source, CONF_ILLUMINANCE_THRESHOLD: 10.0}
    elif kind == ENTITY_TYPE_REMOTE:
        data |= {
            CONF_ON_BUTTONS_SINGLE: list(real[:1]),
            CONF_OFF_BUTTONS_DOUBLE: list(real[1:]),
            CONF_TARGET_LIGHTS: ["light.real_1"],
        }
    else:
        data |= {
            CONF_TRIGGER_SENSORS: list(real[:1]),
            CONF_MAINTAIN_SENSORS: list(real[1:]),
        }
    return MockConfigEntry(domain=DOMAIN, data=data)


def _real_ids(kind: str, count: int) -> list[str]:
    domain = "light" if "light" in kind else "binary_sensor"
    domain = {ENTITY_TYPE_ILLUMINANCE: "sensor", ENTITY_TYPE_REMOTE: "event"}.get(
        kind, domain
    )
    return [f"{domain}.source_{number}" for number in range(count)]


async def _device_area(hass: HomeAssistant, entry: MockConfigEntry) -> str | None:
    """Set a new entry up and return its device's area, which its entities share."""
    await setup_entries(hass, entry)
    await settle(hass)
    area = _device(hass, entry).area_id
    for entity_id in _friendly_names(hass, entry):
        assert _registered(hass, entity_id).area_id is None
        assert _area(hass, entity_id) == area
    assert _entity_issues(hass) == []
    return area


@pytest.mark.parametrize("kind", REAL_KINDS)
@pytest.mark.parametrize("source", ["own", "own first", "device", "none", "gone"])
async def test_new_entry_takes_the_area_of_its_real_entity(
    hass: HomeAssistant, yard: str, garage: str, kind: str, source: str
) -> None:
    """The real entity's own area, else its device's, and no area in an entity ID."""
    (real,) = _real_ids(kind, 1)
    if source == "gone":
        hass.states.async_set(real, "unknown")
    else:
        _real(
            hass,
            real,
            yard if source.startswith("own") else None,
            device_area={"own first": garage, "device": yard}.get(source),
        )
    entry = _wrapping(kind, real)

    area = await _device_area(hass, entry)

    assert area == (None if source in ("none", "gone") else yard)
    assert _friendly_names(hass, entry) == _names(kind)


@pytest.mark.skipif(
    not hasattr(dr, "ChildDeviceEntry"), reason="this Home Assistant has none"
)
async def test_real_light_on_a_child_device(hass: HomeAssistant, yard: str) -> None:
    """A child device without an area is in its parent's, and so is the new light."""
    integration = MockConfigEntry(domain="real_brand")
    integration.add_to_hass(hass)
    devices = dr.async_get(hass)
    parent = devices.async_get_or_create(
        config_entry_id=integration.entry_id, identifiers={("real_brand", "strip")}
    )
    devices.async_update_device(parent.id, area_id=yard)
    child = devices.async_get_or_create_child(
        config_entry_id=integration.entry_id,
        parent_device_id=parent.id,
        identifiers={("real_brand", "outlet")},
        name="Outlet",
    )
    er.async_get(hass).async_get_or_create(
        "light",
        "real_brand",
        "outlet",
        config_entry=integration,
        device_id=child.id,
        suggested_object_id="outlet",
    )
    hass.states.async_set("light.outlet", "off")

    assert await _device_area(hass, make_light_entry(lights=["light.outlet"])) == yard


@pytest.mark.parametrize(
    "kind",
    [
        ENTITY_TYPE_LIGHT,
        ENTITY_TYPE_SCHEDULED_LIGHT,
        ENTITY_TYPE_COMBINED_OCCUPANCY,
        ENTITY_TYPE_REMOTE,
    ],
)
@pytest.mark.parametrize("last", ["same", "other", "none"])
async def test_several_real_entities_must_share_their_area(
    hass: HomeAssistant, yard: str, garage: str, kind: str, last: str
) -> None:
    """One in another area, or without one, leaves the new device without an area."""
    first, second, third = _real_ids(kind, 3)
    _real(hass, first, yard)
    _real(hass, second, device_area=yard)
    _real(hass, third, {"same": yard, "other": garage, "none": None}[last])

    area = await _device_area(hass, _wrapping(kind, first, second, third))

    assert area == (yard if last == "same" else None)


async def test_new_schedule_has_no_area(hass: HomeAssistant, yard: str) -> None:
    """The binary sensor it follows, or its input, is no real entity in a room."""
    _real(hass, "binary_sensor.workday", yard)
    followed = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_SCHEDULE,
            CONF_NAME: "Workday",
            CONF_SCHEDULE_DEFINITION: SCHEDULE_DEFINITION_BINARY_SENSOR,
            CONF_SCHEDULE_SOURCE: "binary_sensor.workday",
        },
    )
    assert await _device_area(hass, followed) is None
    (schedule,) = _friendly_names(hass, followed)
    dr.async_get(hass).async_update_device(_device(hass, followed).id, area_id=yard)

    combined = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_ENTITY_TYPE: ENTITY_TYPE_COMBINED_SCHEDULE,
            CONF_NAME: "Both",
            CONF_SCHEDULE_INPUTS: [schedule],
        },
    )
    assert await _device_area(hass, combined) is None


@pytest.mark.parametrize("last", ["same", "other", "none"])
@pytest.mark.parametrize("nested", [False, True])
async def test_light_group_without_an_area(
    hass: HomeAssistant, yard: str, garage: str, nested: bool, last: str
) -> None:
    """Its lights decide, in a group inside it too."""
    _real(hass, "light.one", yard)
    _real(hass, "light.two", {"same": yard, "other": garage, "none": None}[last])
    members = ["light.one", "light.two"]
    if nested:
        members = ["light.one", await _light_group(hass, "Inside", ["light.two"])]
    group = await _light_group(hass, "Lamps", members)

    area = await _device_area(hass, make_light_entry(lights=[group]))

    assert area == (yard if last == "same" else None)


async def test_light_group_with_an_area(
    hass: HomeAssistant, yard: str, garage: str
) -> None:
    """The group's own area counts, not that of its lights."""
    _real(hass, "light.one", garage)
    group = await _light_group(hass, "Lamps", ["light.one"])
    er.async_get(hass).async_update_entity(group, area_id=yard)

    assert await _device_area(hass, make_light_entry(lights=[group])) == yard


async def test_groups_that_contain_each_other(hass: HomeAssistant, yard: str) -> None:
    """The search ends, with the area of the lights found on the way."""
    _real(hass, "light.one", yard)
    for group, other in (("a", "b"), ("b", "a")):
        hass.states.async_set(
            f"light.{group}", "off", {"entity_id": [f"light.{other}", "light.one"]}
        )

    assert await _device_area(hass, make_light_entry(lights=["light.a"])) == yard


async def test_source_sensor_group_without_an_area(
    hass: HomeAssistant, yard: str
) -> None:
    """The rule of a light group holds for a group of sensors."""
    _real(hass, "binary_sensor.one", yard)
    _real(hass, "binary_sensor.two", device_area=yard)
    hass.states.async_set(
        "binary_sensor.both",
        "off",
        {"entity_id": ["binary_sensor.one", "binary_sensor.two"]},
    )

    entry = _wrapping(ENTITY_TYPE_OCCUPANCY, "binary_sensor.both")
    assert await _device_area(hass, entry) == yard


@pytest.mark.parametrize("inner_in_area", [True, False])
@pytest.mark.parametrize("kind", [ENTITY_TYPE_LIGHT, ENTITY_TYPE_COMBINED_OCCUPANCY])
async def test_virtual_entity_as_the_real_one(
    hass: HomeAssistant, yard: str, garage: str, kind: str, inner_in_area: bool
) -> None:
    """Its device's area counts, and without one its real entity's does not."""
    (real,) = _real_ids(kind, 1)
    _real(hass, real, garage)
    inner = (
        make_light_entry(name="Inner", lights=[real])
        if kind == ENTITY_TYPE_LIGHT
        else MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_ENTITY_TYPE: ENTITY_TYPE_OCCUPANCY,
                CONF_NAME: "Inner",
                CONF_OCCUPANCY_SOURCE: real,
                CONF_OCCUPANCY_TIMEOUT: 30,
            },
        )
    )
    assert await _device_area(hass, inner) == garage
    area = yard if inner_in_area else None
    dr.async_get(hass).async_update_device(_device(hass, inner).id, area_id=area)

    outer = _wrapping(kind, f"{real.split('.')[0]}.inner")
    assert await _device_area(hass, outer) == area


DISCOVERED = [ENTITY_TYPE_LIGHT, ENTITY_TYPE_OCCUPANCY, ENTITY_TYPE_ILLUMINANCE]


@pytest.mark.parametrize("typed", [True, False], ids=["typed ID", "no typed ID"])
@pytest.mark.parametrize("kind", DISCOVERED)
async def test_discovery_gives_each_new_device_its_area(
    hass: HomeAssistant, yard: str, garage: str, kind: str, typed: bool
) -> None:
    """Each device gets its own real entity's area, and no entity ID contains it."""
    reals = _real_ids(kind, 3)
    for real, name, area in zip(
        reals, ("Desk", "Shelf", "Stove"), (yard, garage, None), strict=True
    ):
        _real(hass, real, device_area=area, name=name)
    is_light = kind == ENTITY_TYPE_LIGHT
    result = await _reach_discovery_select(hass, f"discover_{kind}")
    flow = hass.config_entries.flow
    picked: dict[str, Any] = {CONF_SELECTED_ENTITIES: reals}
    if typed:
        picked |= {
            CONF_AFFIX_PREFIX: "virtual_",
            CONF_AFFIX_TARGET: AFFIX_TARGET_ENTITY_ID,
        }
    result = await flow.async_configure(result["flow_id"], picked)
    result = await flow.async_configure(
        result["flow_id"],
        {**EMPTY_LIGHT_SECTIONS, CONF_TURN_OFF_TIMEOUT: 300}
        if is_light
        else ({SECTION_ADVANCED: {}} if kind == ENTITY_TYPE_OCCUPANCY else {}),
    )
    assert result["reason"] == "discovery_done"
    await settle(hass)

    prefix = "virtual_" if typed else ""
    main = "light" if is_light else "binary_sensor"
    companions = {
        ENTITY_TYPE_LIGHT: {"light.{}", "switch.{}_auto_off", "event.{}_events"},
        ENTITY_TYPE_OCCUPANCY: {"binary_sensor.{}", "event.{}_events"},
        ENTITY_TYPE_ILLUMINANCE: {"binary_sensor.{}"},
    }[kind]
    entries = {e.title: e for e in hass.config_entries.async_entries(DOMAIN)}
    assert set(entries) == {"Desk", "Shelf", "Stove"}
    for name, area in (("Desk", yard), ("Shelf", garage), ("Stove", None)):
        entry = entries[name]
        assert _device(hass, entry).area_id == area
        object_id = f"{prefix}{name.lower()}"
        assert _area(hass, f"{main}.{object_id}") == area
        assert set(_friendly_names(hass, entry)) == {
            companion.format(object_id) for companion in companions
        }


@pytest.mark.parametrize("typed", [True, False], ids=["typed ID", "no typed ID"])
@pytest.mark.parametrize("kind", DISCOVERED)
async def test_single_form_gives_the_new_device_its_area(
    hass: HomeAssistant, yard: str, kind: str, typed: bool
) -> None:
    """The area is there when the flow ends, for Home Assistant's last page."""
    (real,) = _real_ids(kind, 1)
    _real(hass, real, yard)
    result = await _start_create(hass)
    flow = hass.config_entries.flow
    result = await flow.async_configure(result["flow_id"], {CONF_ENTITY_TYPE: kind})
    form: dict[str, Any] = {
        CONF_NAME: NAME,
        SECTION_ADVANCED: {CONF_ENTITY_ID: "porch"} if typed else {},
    }
    if kind == ENTITY_TYPE_LIGHT:
        form |= {
            **EMPTY_LIGHT_SECTIONS,
            CONF_LIGHTS: [real],
            CONF_TURN_OFF_TIMEOUT: 60,
        }
    elif kind == ENTITY_TYPE_OCCUPANCY:
        form |= {CONF_OCCUPANCY_SOURCE: real, CONF_OCCUPANCY_TIMEOUT: 60}
    else:
        form |= {CONF_ILLUMINANCE_SOURCE: real, CONF_ILLUMINANCE_THRESHOLD: 10.0}
    result = await flow.async_configure(result["flow_id"], form)

    entry = result["result"]
    assert _device(hass, entry).area_id == yard
    await settle(hass)
    assert set(_friendly_names(hass, entry)) == {
        entity_id.replace("hall", "porch") if typed else entity_id
        for entity_id in _names(kind)
    }


@pytest.mark.parametrize("kind", REAL_KINDS)
async def test_upgrade_takes_no_area_from_the_real_entity(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, yard: str, kind: str
) -> None:
    """An entry from a release without devices that had no area still has none."""
    (real,) = _real_ids(kind, 1)
    _real(hass, real, yard)
    entry = _wrapping(kind, real)
    await _set_up_without_device(hass, monkeypatch, entry)

    for _ in range(2):
        await restart_entries(hass, entry)
        await settle(hass)
        assert _device(hass, entry).area_id is None


async def test_area_that_the_user_removed_stays_removed(
    hass: HomeAssistant, yard: str
) -> None:
    """After a restart, a reload, an edit, a conversion and deleting its entities."""
    _real(hass, "light.lamp", yard)
    entry = make_light_entry(
        name=NAME,
        lights=["light.lamp"],
        schedule="binary_sensor.settings_schedule",
        schedule_mode=SCHEDULE_MODE_GATE_TURN_OFF,
    )
    assert await _device_area(hass, entry) == yard
    dr.async_get(hass).async_update_device(_device(hass, entry).id, area_id=None)

    await restart_entries(hass, entry)
    await settle(hass)
    assert _device(hass, entry).area_id is None

    await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert _device(hass, entry).area_id is None

    hass.config_entries.async_update_entry(
        entry, options={**entry.data, CONF_NAME: "Landing"}
    )
    await settle(hass)
    assert _device(hass, entry).name == "Landing"
    assert _device(hass, entry).area_id is None

    await _convert(hass, "convert_to_scheduled")
    assert entry.data[CONF_ENTITY_TYPE] == ENTITY_TYPE_SCHEDULED_LIGHT
    assert _device(hass, entry).area_id is None

    for entity_id in _friendly_names(hass, entry):
        er.async_get(hass).async_remove(entity_id)
    await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert len(_friendly_names(hass, entry)) == 3
    assert _device(hass, entry).area_id is None


@pytest.mark.parametrize("upgraded", [False, True], ids=["new", "upgraded"])
@pytest.mark.parametrize("kind", KINDS)
async def test_entity_categories(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, kind: str, upgraded: bool
) -> None:
    """Auto-off is a setting; Events and Last Action say what happened.

    An entity from before the categories gets its own at the update.
    """
    entry = _entry(kind)
    if upgraded:
        with monkeypatch.context() as patch:
            for cls in (
                switch.AutoOffSwitch,
                event.MoLightEvents,
                sensor.RemoteLastActionSensor,
            ):
                patch.setattr(cls, "_attr_entity_category", None)
            await _set_up_without_device(hass, patch, entry)
            assert {_registered(hass, e).entity_category for e in _names(kind)} == {
                None
            }
        await restart_entries(hass, entry)
    else:
        await setup_entries(hass, entry)
    await settle(hass)

    expected = {
        "switch": EntityCategory.CONFIG,
        "event": EntityCategory.DIAGNOSTIC,
        "sensor": EntityCategory.DIAGNOSTIC,
    }
    for entity_id in _names(kind):
        reg_entry = _registered(hass, entity_id)
        assert reg_entry.entity_category is expected.get(reg_entry.domain)


@pytest.mark.parametrize("target", ["area_id", "device_id"])
async def test_action_aimed_at_the_area_leaves_the_auto_off_switch(
    hass: HomeAssistant, yard: str, target: str
) -> None:
    """Turning a room off turns its light off and does not hold its auto-off."""
    lamp = RealLight("lamp")
    await add_real(hass, lamp)
    entry = make_light_entry(name=NAME, lights=[lamp.entity_id])
    await setup_entries(hass, entry)
    await settle(hass)
    device = _device(hass, entry)
    dr.async_get(hass).async_update_device(device.id, area_id=yard)
    aimed = {target: {"area_id": yard, "device_id": device.id}[target]}

    await hass.services.async_call("homeassistant", "turn_on", aimed, blocking=True)
    await settle(hass)
    assert hass.states.get("light.hall").state == "on"

    await hass.services.async_call("homeassistant", "turn_off", aimed, blocking=True)
    await hass.services.async_call("switch", "turn_off", aimed, blocking=True)
    await settle(hass)
    assert hass.states.get("light.hall").state == "off"
    assert hass.states.get(lamp.entity_id).state == "off"
    assert hass.states.get("switch.hall_auto_off").state == "on"

    # Naming the switch still works.
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.hall_auto_off"}, blocking=True
    )
    assert hass.states.get("switch.hall_auto_off").state == "off"


async def test_assist_gets_the_light_and_not_its_auto_off_switch(
    hass: HomeAssistant,
) -> None:
    """Home Assistant exposes no setting to Assist by itself."""
    await setup_entries(hass, _entry(ENTITY_TYPE_LIGHT))

    assert async_should_expose(hass, "conversation", "light.hall")
    assert not async_should_expose(hass, "conversation", "switch.hall_auto_off")
