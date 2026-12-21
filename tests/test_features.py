"""Tests for settings, maintenance and cleaning by room."""

from homeassistant.components.vacuum import VacuumEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
import pytest

from .conftest import DO_NOT_DISTURB, DUST_BAG, FILTER, MAPS, REPEAT, STATE, TURBO, VOLUME

VACUUM = "vacuum.robot"
CLEANING_MODE = "samsungce.robotCleanerCleaningMode"


@pytest.fixture(autouse=True)
async def _loaded(hass: HomeAssistant, client, entry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _map_rooms(hass: HomeAssistant, mapping: dict[str, list[str]], *rooms) -> None:
    """Store a room mapping the way the frontend does."""
    er.async_get(hass).async_update_entity_options(
        VACUUM,
        "vacuum",
        {
            "area_mapping": mapping,
            "last_seen_segments": [{"id": i, "name": n, "group": None} for i, n in rooms],
        },
    )


async def test_maintenance(hass: HomeAssistant, client) -> None:
    """Anything but normal is a problem."""
    push = client.callbacks["on_event"]
    for entity, key, value in (
        ("binary_sensor.robot_dust_bag", DUST_BAG, "full"),
        ("binary_sensor.robot_motor_filter", FILTER, "wash"),
    ):
        assert hass.states.get(entity).state == "off"
        push("vac", key, value)
        assert hass.states.get(entity).state == "on"


@pytest.mark.parametrize(
    ("entity", "key", "value", "on", "off"),
    [
        ("switch.robot_do_not_disturb", DO_NOT_DISTURB, "on", "doNotDisturbOn", "doNotDisturbOff"),
        ("switch.robot_double_pass", REPEAT, True, "enableRepeatMode", "disableRepeatMode"),
    ],
)
async def test_switches(hass: HomeAssistant, client, entity, key, value, on, off) -> None:
    """Switches have separate commands and follow the reported state."""
    assert hass.states.get(entity).state == "off"
    for service, command in (("turn_on", on), ("turn_off", off)):
        await hass.services.async_call("switch", service, {"entity_id": entity}, blocking=True)
        client.send_command.assert_awaited_with("vac", key[0], command)
    client.callbacks["on_event"]("vac", key, value)
    assert hass.states.get(entity).state == "on"


async def test_volume(hass: HomeAssistant, client) -> None:
    """The volume is sent as an integer."""
    state = hass.states.get("number.robot_volume")
    assert (state.state, state.attributes["step"]) == ("60", 20)
    await hass.services.async_call(
        "number", "set_value", {"entity_id": state.entity_id, "value": 40}, blocking=True
    )
    client.send_command.assert_awaited_once_with("vac", VOLUME[0], "setVolume", 40)
    assert type(client.send_command.await_args.args[3]) is int


async def test_fan_speed(hass: HomeAssistant, client) -> None:
    """Names map to SmartThings modes."""
    state = hass.states.get(VACUUM)
    assert state.attributes["fan_speed"] == "smart"
    assert state.attributes["fan_speed_list"] == ["quiet", "smart", "max"]
    data = {"entity_id": VACUUM, "fan_speed": "max"}
    await hass.services.async_call("vacuum", "set_fan_speed", data, blocking=True)
    client.send_command.assert_awaited_once_with("vac", TURBO[0], "setRobotCleanerTurboMode", "on")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "vacuum", "set_fan_speed", {**data, "fan_speed": "warp"}, blocking=True
        )


async def test_unsupported_features(hass: HomeAssistant) -> None:
    """A vacuum without these attributes does not offer them."""
    assert hass.states.get("switch.old_robot_do_not_disturb") is None
    assert hass.states.get("number.old_robot_volume") is None
    features = hass.states.get("vacuum.old_robot").attributes["supported_features"]
    assert not features & (VacuumEntityFeature.FAN_SPEED | VacuumEntityFeature.CLEAN_AREA)


async def test_clean_rooms(hass: HomeAssistant, client) -> None:
    """Home Assistant areas become rooms on the robot's map."""
    _map_rooms(hass, {"hall": ["1:1"], "bath": ["1:2"], "gone": ["1:9"]}, ("1:1", "Hall"))
    data = {"entity_id": VACUUM, "cleaning_area_id": ["bath", "hall"]}
    await hass.services.async_call("vacuum", "clean_area", data, blocking=True)
    client.send_command.assert_awaited_once_with(
        "vac", CLEANING_MODE, "setCleaningMode", "area", {"mapId": "1", "areaIds": ["2", "1"]}
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "vacuum", "clean_area", {**data, "cleaning_area_id": ["gone"]}, blocking=True
        )


async def test_rooms_on_two_maps(hass: HomeAssistant, client) -> None:
    """One command can only use one map."""
    maps = [{"id": i, "name": i, "areaInfo": [{"id": "1", "name": "A"}]} for i in ("1", "2")]
    client.callbacks["on_event"]("vac", MAPS, maps)
    _map_rooms(hass, {"a": ["1:1", "2:1"]})
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "vacuum", "clean_area", {"entity_id": VACUUM, "cleaning_area_id": ["a"]}, blocking=True
        )
    client.send_command.assert_not_awaited()


async def test_changed_rooms_raise_an_issue(hass: HomeAssistant, client) -> None:
    """The user is told to map rooms again when they change."""
    issues = ir.async_get(hass).issues
    _map_rooms(hass, {"hall": ["1:1"]}, ("1:1", "Hall"), ("1:2", "Bath"))
    client.callbacks["on_event"]("vac", STATE, "idle")
    assert not issues
    maps = [{"id": "1", "name": "Map1", "areaInfo": [{"id": "1", "name": "Kitchen"}]}]
    client.callbacks["on_event"]("vac", MAPS, maps)
    assert [domain for domain, _ in issues] == ["vacuum"]
