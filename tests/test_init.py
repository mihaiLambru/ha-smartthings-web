"""Tests for setup, state and commands."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.smartthings_web.client import AuthError, CannotConnect, CommandError

from .conftest import BATTERY, STATE

VACUUM = "vacuum.robot"


async def _setup(hass: HomeAssistant, entry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int = 61) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_states(hass: HomeAssistant, client, entry) -> None:
    """State follows push events; offline devices are unavailable."""
    await _setup(hass, entry)
    assert hass.states.get(VACUUM).state == "docked"
    assert hass.states.get("sensor.robot_battery").state == "99"
    assert hass.states.get("vacuum.old_robot").state == "unavailable"
    client.subscribe.assert_awaited_once()
    client.extend_session.assert_awaited_once()

    push = client.callbacks["on_event"]
    for value, state in (
        ("processing", "cleaning"),
        ("cleaning", "cleaning"),
        ("paused", "paused"),
        ("homing", "returning"),
        ("emitDust", "docked"),
        ("error", "error"),
        ("somethingNew", "unknown"),
    ):
        push("vac", STATE, value)
        assert hass.states.get(VACUUM).state == state
    push("vac", BATTERY, 50)
    assert hass.states.get("sensor.robot_battery").state == "50"
    push("missing", BATTERY, 1)

    assert await hass.config_entries.async_unload(entry.entry_id)
    client.close.assert_awaited()


@pytest.mark.parametrize(
    ("service", "command"),
    [("start", "start"), ("pause", "pause"), ("return_to_base", "returnToHome")],
)
async def test_commands(hass: HomeAssistant, client, entry, service, command) -> None:
    """Services map to commands, and refusals are reported."""
    await _setup(hass, entry)
    target = {"entity_id": VACUUM}
    await hass.services.async_call("vacuum", service, target, blocking=True)
    client.send_command.assert_awaited_once_with("vac", STATE[0], command)
    client.send_command.side_effect = CommandError("no")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("vacuum", service, target, blocking=True)


async def test_reconnect(hass: HomeAssistant, client, entry, freezer) -> None:
    """A dropped connection is reopened; meanwhile entities are unavailable."""
    await _setup(hass, entry)
    await _tick(hass, freezer)
    client.refresh.assert_awaited_once()

    client.connected = False
    connect = client.connect.side_effect
    client.connect.side_effect = CannotConnect("down")
    client.callbacks["on_disconnect"]()
    await _tick(hass, freezer)
    assert hass.states.get(VACUUM).state == "unavailable"

    client.connect.side_effect = connect
    await _tick(hass, freezer)
    assert hass.states.get(VACUUM).state == "docked"


async def test_session_expires(hass: HomeAssistant, client, entry, freezer) -> None:
    """An expired session asks for new cookies."""
    await _setup(hass, entry)
    client.refresh.side_effect = AuthError("expired")
    await _tick(hass, freezer)
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_setup_failures(hass: HomeAssistant, client, entry) -> None:
    """Setup is retried when the dashboard is down."""
    client.connect.side_effect = CannotConnect("down")
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    client.close.assert_awaited()


async def test_cookies_are_saved(hass: HomeAssistant, client, entry) -> None:
    """Renewed cookies survive a restart, without reloading the entry."""
    await _setup(hass, entry)
    client.callbacks["on_cookies_changed"]({"cake_session": "new"})
    await hass.async_block_till_done()
    assert entry.data["cookies"] == {"cake_session": "new"}
    assert entry.data["devices"] == ["vac", "old"]
    client.connect.assert_awaited_once()


async def test_silent_connection_is_replaced(hass: HomeAssistant, client, entry, freezer) -> None:
    """A socket that stays open without answering is closed and reopened."""

    async def close() -> None:
        client.connected = False

    client.close.side_effect = close
    await _setup(hass, entry)
    client.refresh.side_effect = CannotConnect("no answer")
    await _tick(hass, freezer)
    assert hass.states.get(VACUUM).state == "unavailable"
    await _tick(hass, freezer)
    assert client.connect.await_count == 2
    assert hass.states.get(VACUUM).state == "docked"
