"""Config flow."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)
import voluptuous as vol

from .client import (
    AuthError,
    Device,
    InvalidCookies,
    SmartThingsWebClient,
    SmartThingsWebError,
    parse_cookies,
)
from .const import ATTR_OPERATING_STATE, CAP_OPERATING_STATE, CONF_COOKIES, CONF_DEVICES, DOMAIN

_LOGGER = logging.getLogger(__name__)

COOKIES_SCHEMA = vol.Schema(
    {vol.Required(CONF_COOKIES): TextSelector(TextSelectorConfig(multiline=True))}
)
DASHBOARD = {"url": "https://my.smartthings.com"}


class SmartThingsWebConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for cookies, then for the vacuums to add."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._cookies: dict[str, str] = {}
        self._vacuums: dict[str, Device] = {}

    async def _async_check(self, raw: str) -> str | None:
        """Log in with the pasted cookies. Return an error key, or None."""
        try:
            cookies = parse_cookies(raw)
        except InvalidCookies:
            return "invalid_cookies"
        client = SmartThingsWebClient(
            async_create_clientsession(self.hass, cookie_jar=aiohttp.DummyCookieJar()), cookies
        )
        try:
            await client.connect()
            devices = await client.get_devices()
        except AuthError:
            return "invalid_auth"
        except SmartThingsWebError as err:
            _LOGGER.warning("Could not connect to SmartThings: %s", err)
            return "cannot_connect"
        finally:
            await client.close()
        if not client.user_id:
            _LOGGER.warning("SmartThings did not identify the account")
            return "cannot_connect"
        await self.async_set_unique_id(client.user_id)
        self._cookies = client.cookies
        self._vacuums = {
            device.id: device
            for device in devices.values()
            if (CAP_OPERATING_STATE, ATTR_OPERATING_STATE) in device.attributes
        }
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for cookies."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := await self._async_check(user_input[CONF_COOKIES]):
                errors["base"] = error
            else:
                self._abort_if_unique_id_configured()
                if not self._vacuums:
                    return self.async_abort(reason="no_vacuums")
                return await self.async_step_devices()
        return self.async_show_form(
            step_id="user",
            data_schema=COOKIES_SCHEMA,
            errors=errors,
            description_placeholders=DASHBOARD,
        )

    async def async_step_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which vacuums to add."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_DEVICES]:
                return self.async_create_entry(
                    title="SmartThings Web",
                    data={CONF_COOKIES: self._cookies, CONF_DEVICES: user_input[CONF_DEVICES]},
                )
            errors["base"] = "no_selection"
        return self.async_show_form(
            step_id="devices",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_DEVICES,
                        default=[d.id for d in self._vacuums.values() if d.online],
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=device.id,
                                    label=device.name + ("" if device.online else " (offline)"),
                                )
                                for device in self._vacuums.values()
                            ],
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Handle an expired session."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for fresh cookies."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := await self._async_check(user_input[CONF_COOKIES]):
                errors["base"] = error
            else:
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(), data_updates={CONF_COOKIES: self._cookies}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=COOKIES_SCHEMA,
            errors=errors,
            description_placeholders=DASHBOARD,
        )
