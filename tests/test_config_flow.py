"""Tests for the config flow."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.smartthings_web.client import AuthError, CannotConnect
from custom_components.smartthings_web.const import DOMAIN

COOKIES = {"cookies": "cake_session=s"}


async def _submit(hass: HomeAssistant, user_input=COOKIES):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_setup(hass: HomeAssistant, client) -> None:
    """Only vacuums are offered, and offline ones are not preselected."""
    result = await _submit(hass)
    assert result["step_id"] == "devices"
    key, selector = next(iter(result["data_schema"].schema.items()))
    assert key.default() == ["vac"]
    assert [o["value"] for o in selector.config["options"]] == ["vac", "old"]

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"devices": []})
    assert result["errors"] == {"base": "no_selection"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"devices": ["vac"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"cookies": client.cookies, "devices": ["vac"]}
    assert result["result"].unique_id == "user-1"
    client.close.assert_awaited()
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("raw", "side_effect", "error"),
    [
        ("x=1", None, "invalid_cookies"),
        ("cake_session=s", AuthError("no"), "invalid_auth"),
        ("cake_session=s", CannotConnect("no"), "cannot_connect"),
    ],
)
async def test_errors(hass: HomeAssistant, client, raw, side_effect, error) -> None:
    """Problems are shown on the form."""
    client.connect.side_effect = side_effect
    result = await _submit(hass, {"cookies": raw})
    assert result["errors"] == {"base": error}


async def test_no_vacuums_and_duplicate(hass: HomeAssistant, client, entry) -> None:
    """Accounts are added once, and only if they have a vacuum."""
    assert (await _submit(hass))["reason"] == "already_configured"
    client.user_id = "user-2"
    client.get_devices.return_value = {}
    assert (await _submit(hass))["reason"] == "no_vacuums"


async def test_reauth(hass: HomeAssistant, client, entry) -> None:
    """New cookies must come from the same account."""
    result = await entry.start_reauth_flow(hass)
    client.user_id = "user-2"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], COOKIES)
    assert result["reason"] == "wrong_account"

    client.user_id = "user-1"
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], COOKIES)
    assert result["reason"] == "reauth_successful"
    assert entry.data == {"cookies": client.cookies, "devices": ["vac", "old"]}
    await hass.async_block_till_done()
