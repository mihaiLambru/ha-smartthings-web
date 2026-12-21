"""Keeps the connection open and the device state current."""

from __future__ import annotations

import logging
from typing import Any, override

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import (
    AttributeKey,
    AuthError,
    CommandError,
    Device,
    SmartThingsWebClient,
    SmartThingsWebError,
)
from .const import CONF_COOKIES, DOMAIN, EXTEND_INTERVAL_SECONDS, POLL_INTERVAL

_LOGGER = logging.getLogger(__name__)

type SmartThingsWebConfigEntry = ConfigEntry[SmartThingsWebCoordinator]


class SmartThingsWebCoordinator(DataUpdateCoordinator[dict[str, Device]]):
    """Owns the client. Every poll reconnects first if the socket is gone."""

    config_entry: SmartThingsWebConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SmartThingsWebConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=POLL_INTERVAL
        )
        self.client = SmartThingsWebClient(
            async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar()),
            entry.data[CONF_COOKIES],
            on_event=self._handle_event,
            on_disconnect=self._handle_disconnect,
            on_cookies_changed=self._save_cookies,
        )
        self._next_extend = 0.0

    @override
    async def _async_update_data(self) -> dict[str, Device]:
        try:
            if not self.client.connected:
                await self.client.connect()
                devices = await self.client.get_devices()
                await self.client.subscribe()
            else:
                devices = self.data
                await self.client.refresh(devices)
            await self._extend_session()
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SmartThingsWebError as err:
            # The socket may look open and still be dead, so start over next time.
            await self.client.close()
            raise UpdateFailed(str(err)) from err
        return devices

    async def _extend_session(self) -> None:
        now = self.hass.loop.time()
        if now < self._next_extend:
            return
        self._next_extend = now + EXTEND_INTERVAL_SECONDS
        try:
            await self.client.extend_session()
        except CommandError as err:
            _LOGGER.warning("Could not extend the SmartThings session: %s", err)

    @callback
    def _handle_event(self, device_id: str, key: AttributeKey, value: Any) -> None:
        # Listeners are updated without async_set_updated_data, which would postpone the poll.
        if self.data and (device := self.data.get(device_id)):
            device.attributes[key] = value
            self.async_update_listeners()

    @callback
    def _handle_disconnect(self) -> None:
        _LOGGER.debug("Connection dropped, reconnecting")
        self.config_entry.async_create_background_task(
            self.hass, self.async_request_refresh(), f"{DOMAIN} reconnect"
        )

    @callback
    def _save_cookies(self, cookies: dict[str, str]) -> None:
        self.hass.config_entries.async_update_entry(
            self.config_entry, data={**self.config_entry.data, CONF_COOKIES: cookies}
        )
