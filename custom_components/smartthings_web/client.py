"""Client for the private Socket.IO API behind my.smartthings.com.

Protocol handling is derived from smartthings-mqtt-bridge
(https://github.com/willyzha/smartthings-mqtt-bridge), MIT License,
Copyright (c) 2026 willyzha.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import json
import logging
import re
from typing import Any
from urllib.parse import urlencode

import aiohttp

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://my.smartthings.com"
COOKIE_HOST = "my.smartthings.com"
SESSION_COOKIE = "cake_session"
SESSION_LENGTH_SECONDS = 30 * 24 * 60 * 60
CALL_TIMEOUT = 15
HANDSHAKE_TIMEOUT = 15
# The server pings about every 25 seconds, so a longer silence means a dead socket.
RECEIVE_TIMEOUT = 90
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
_CSRF_RE = re.compile(r"csrfToken:\s*[\"']([^\"']+)[\"']")

# (capability, attribute). The capability of a component other than main is prefixed
# with the component name, as in "station/samsungce.robotCleanerDustBag".
type AttributeKey = tuple[str, str]
type EventCallback = Callable[[str, AttributeKey, Any], None]


class SmartThingsWebError(Exception):
    """Base error."""


class CannotConnect(SmartThingsWebError):
    """The dashboard could not be reached, or the connection dropped."""


class AuthError(SmartThingsWebError):
    """The session is missing, invalid or expired."""


class InvalidCookies(SmartThingsWebError):
    """The pasted text does not contain a usable session."""


class CommandError(SmartThingsWebError):
    """SmartThings refused a request."""


@dataclass
class Device:
    """A SmartThings device and its state."""

    id: str
    name: str
    online: bool = True
    attributes: dict[AttributeKey, Any] = field(default_factory=dict)


def _attribute_key(component: str | None, capability: str, attribute: str) -> AttributeKey:
    """Return the key for an attribute of a component."""
    if component in (None, "", "main"):
        return capability, attribute
    return f"{component}/{capability}", attribute


def _is_dashboard_cookie(cookie: dict[str, Any]) -> bool:
    """Return True if a browser would send this cookie to the dashboard."""
    domain = str(cookie.get("domain") or "").lower().lstrip(".")
    return not domain or domain == COOKIE_HOST or COOKIE_HOST.endswith(f".{domain}")


def parse_cookies(raw: str) -> dict[str, str]:
    """Parse a cookie export (JSON) or a Cookie header into name/value pairs.

    Cookies for other sites, such as the Samsung account, are dropped.
    """
    raw = raw.strip()
    cookies: dict[str, str] = {}
    if raw.startswith(("{", "[")):
        try:
            parsed = json.loads(raw)
        except ValueError:
            # The JSON error quotes nothing, but keep the input out of the chain.
            raise InvalidCookies("not valid JSON") from None
        items = parsed.get("cookies", [parsed]) if isinstance(parsed, dict) else parsed
        if not isinstance(items, list):
            raise InvalidCookies("unrecognized JSON structure")
        for item in items:
            if (
                isinstance(item, dict)
                and item.get("name")
                and item.get("value") is not None
                and _is_dashboard_cookie(item)
            ):
                cookies[str(item["name"]).strip()] = str(item["value"]).strip()
    else:
        for part in raw.removeprefix("Cookie:").removeprefix("cookie:").split(";"):
            name, separator, value = part.strip().partition("=")
            if separator and name:
                cookies[name.strip()] = value.strip()

    if not cookies.get(SESSION_COOKIE):
        raise InvalidCookies(f"missing {SESSION_COOKIE}")
    if any(ord(char) < 32 for pair in cookies.items() for char in "".join(pair)):
        raise InvalidCookies("control characters in cookies")
    return cookies


def _error_from_payload(err: Any) -> SmartThingsWebError:
    """Convert a service error into an exception."""
    if isinstance(err, dict):
        if err.get("code") == 401 or err.get("name") == "NotAuthenticated":
            return AuthError("session is not authenticated")
        detail = str(err.get("message") or err.get("name") or "unknown error")
        with contextlib.suppress(KeyError, TypeError, AttributeError):
            api_error = err["data"]["data"]["error"]
            messages = [d["message"] for d in api_error.get("details") or []]
            detail = "; ".join(messages) or api_error["message"]
        return CommandError(detail)
    return CommandError(str(err))


class SmartThingsWebClient:
    """One authenticated Socket.IO connection to the dashboard."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        cookies: dict[str, str],
        *,
        on_event: EventCallback | None = None,
        on_disconnect: Callable[[], None] | None = None,
        on_cookies_changed: Callable[[dict[str, str]], None] | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        """Initialize. The session must not have its own cookie jar."""
        self._session = session
        self.cookies = dict(cookies)
        self._on_event = on_event
        self._on_disconnect = on_disconnect
        self._on_cookies_changed = on_cookies_changed
        self._base_url = base_url
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._reader: asyncio.Task[None] | None = None
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._message_id = 0
        self._namespace_ready = asyncio.Event()
        self.user_id: str | None = None

    @property
    def connected(self) -> bool:
        """Return True while the socket is open."""
        return self._ws is not None and not self._ws.closed

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": USER_AGENT,
            "Origin": BASE_URL,
            "Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items()),
        }

    async def connect(self) -> None:
        """Open the socket and authenticate."""
        await self.close()
        token = await self._load_dashboard()
        query = urlencode(
            {
                "csrfToken": token,
                "x-st-client-os": "unknown",
                "x-st-client-appversion": "unknown",
                "x-st-client-devicemodel": "unknown",
                "lang": "en-US",
                "EIO": "4",
                "transport": "websocket",
            }
        )
        self._namespace_ready.clear()
        try:
            self._ws = await self._session.ws_connect(
                f"{self._base_url}/socket.io/?{query}",
                headers=self._headers(),
                timeout=aiohttp.ClientWSTimeout(ws_receive=RECEIVE_TIMEOUT, ws_close=5),
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            # The error text contains the URL, and with it the CSRF token.
            raise CannotConnect(f"socket failed: {type(err).__name__}") from None

        self._reader = asyncio.create_task(self._read(self._ws))
        try:
            await self._send("40")
            async with asyncio.timeout(HANDSHAKE_TIMEOUT):
                await self._namespace_ready.wait()
            result = await self._call("authenticate", {})
        except TimeoutError:
            await self.close()
            raise CannotConnect("handshake timed out") from None
        except CommandError as err:
            await self.close()
            raise CannotConnect(f"authentication failed: {err}") from err
        except BaseException:
            await self.close()
            raise
        user = result.get("user") if isinstance(result, dict) else None
        self.user_id = user.get("uuid") if isinstance(user, dict) else None

    async def close(self) -> None:
        """Close the socket without reporting a disconnect."""
        reader, self._reader = self._reader, None
        ws, self._ws = self._ws, None
        if reader:
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reader
        if ws and not ws.closed:
            await ws.close()

    async def _load_dashboard(self) -> str:
        """Load the dashboard page, keep its cookies, and return the CSRF token."""
        try:
            async with self._session.get(
                f"{self._base_url}/location",
                headers=self._headers(),
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                location = resp.headers.get("Location", "").lower()
                if resp.status == 401 or (
                    300 <= resp.status < 400 and ("login" in location or "signin" in location)
                ):
                    raise AuthError("session expired")
                if resp.status != 200:
                    raise CannotConnect(f"dashboard returned HTTP {resp.status}")
                self._store_cookies(resp)
                text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(f"dashboard failed: {type(err).__name__}") from err
        if not (match := _CSRF_RE.search(text)):
            raise CannotConnect("no CSRF token in the dashboard page")
        return match.group(1)

    def _store_cookies(self, resp: aiohttp.ClientResponse) -> None:
        updated = {
            name: morsel.value
            for name, morsel in resp.cookies.items()
            if morsel.value and morsel["max-age"] != "0"
        }
        if any(self.cookies.get(name) != value for name, value in updated.items()):
            self.cookies.update(updated)
            if self._on_cookies_changed:
                self._on_cookies_changed(dict(self.cookies))

    async def _send(self, frame: str) -> None:
        if self._ws is None or self._ws.closed:
            raise CannotConnect("not connected")
        try:
            await self._ws.send_str(frame)
        except (aiohttp.ClientError, ConnectionError) as err:
            raise CannotConnect("connection lost") from err

    async def _call(self, *args: Any) -> Any:
        """Call a service and wait for its answer."""
        self._message_id += 1
        message_id = self._message_id
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[message_id] = future
        try:
            await self._send(f"42{message_id}{json.dumps(args, separators=(',', ':'))}")
            async with asyncio.timeout(CALL_TIMEOUT):
                return await future
        except TimeoutError:
            raise CannotConnect("no answer from SmartThings") from None
        finally:
            self._pending.pop(message_id, None)

    async def _read(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Process frames until the socket closes."""
        try:
            async for msg in ws:
                if msg.type is aiohttp.WSMsgType.TEXT:
                    if msg.data == "2":
                        await self._send("3")
                    else:
                        self._handle_frame(msg.data)
        except (TimeoutError, aiohttp.ClientError, CannotConnect) as err:
            _LOGGER.debug("Socket reader stopped: %s", type(err).__name__)
        finally:
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(CannotConnect("connection lost"))
        # Only reached when the connection dropped: close() cancels this task.
        if not ws.closed:
            await ws.close()
        if self._ws is ws and self._on_disconnect:
            self._on_disconnect()

    def _handle_frame(self, frame: str) -> None:
        kind = frame[:2]
        if kind == "40":
            self._namespace_ready.set()
            return
        if kind not in ("42", "43") or (start := frame.find("[")) == -1:
            return
        try:
            payload = json.loads(frame[start:])
        except ValueError:
            _LOGGER.debug("Ignoring a malformed frame")
            return
        if kind == "42":
            if len(payload) > 1 and "DEVICE_EVENT" in str(payload[0]):
                self._handle_device_event(payload[1])
            return
        message_id = frame[2:start]
        future = self._pending.get(int(message_id)) if message_id.isdigit() else None
        if future is None or future.done():
            return
        if payload and payload[0]:
            future.set_exception(_error_from_payload(payload[0]))
        else:
            future.set_result(payload[1] if len(payload) > 1 else None)

    def _handle_device_event(self, event: Any) -> None:
        data = event.get("data", event) if isinstance(event, dict) else event
        for item in data if isinstance(data, list) else [data]:
            if not isinstance(item, dict):
                continue
            nested = item.get("deviceEvent")
            change = {**item, **nested} if isinstance(nested, dict) else item
            device_id = change.get("deviceId")
            capability = change.get("capability")
            attribute = change.get("attribute") or change.get("attributeName")
            if device_id and capability and attribute and "value" in change and self._on_event:
                key = _attribute_key(change.get("componentId"), capability, attribute)
                self._on_event(device_id, key, change["value"])

    async def get_devices(self) -> dict[str, Device]:
        """Return all devices in all locations, with their current state."""
        devices: dict[str, Device] = {}
        for location in await self._call("find", "api/location", {}) or []:
            query = {"locationId": location["locationId"]}
            found = await self._call("find", "api/device", {**query, "locale": {"language": "en"}})
            for item in (found.get("data") if isinstance(found, dict) else found) or []:
                if device := _parse_device(item):
                    devices[device.id] = device
            await self._load_state(query, devices)
        return devices

    async def refresh(self, devices: dict[str, Device]) -> None:
        """Update the state of known devices in place."""
        for location in await self._call("find", "api/location", {}) or []:
            await self._load_state({"locationId": location["locationId"]}, devices)

    async def _load_state(self, query: dict[str, Any], devices: dict[str, Device]) -> None:
        statuses = await self._call("find", "api/device/status", {**query, "deviceIds": None})
        for item in statuses or []:
            device = devices.get(item.get("deviceId"))
            if device:
                key = _attribute_key(
                    item.get("componentId"), item["capabilityId"], item["attributeName"]
                )
                device.attributes[key] = item.get("value")
        for item in await self._call("find", "api/device/health", query) or []:
            if device := devices.get(item.get("deviceId")):
                device.online = item.get("state", "ONLINE") == "ONLINE"

    async def subscribe(self) -> None:
        """Ask for live events from every location."""
        for location in await self._call("find", "api/location", {}) or []:
            await self._call(
                "create",
                "api/subscription",
                {"locationId": location["locationId"], "filters": []},
                {},
            )

    async def extend_session(self) -> None:
        """Extend the web session by another 30 days."""
        await self._call(
            "create",
            "api/auth",
            {"extend": True, "stayLoggedIn": True, "sessionLength": SESSION_LENGTH_SECONDS},
            {},
        )
        await self._load_dashboard()

    async def send_command(
        self, device_id: str, capability: str, command: str, *arguments: Any
    ) -> None:
        """Run a command on the main component, raising CommandError if SmartThings refuses it."""
        result = await self._call(
            "patch",
            "api/device",
            device_id,
            {
                "query": {
                    "execute": True,
                    "commands": [
                        {
                            "componentId": "main",
                            "capability": capability,
                            "command": command,
                            "arguments": list(arguments),
                        }
                    ],
                }
            },
            {},
        )
        if not isinstance(result, dict):
            return
        status = result.get("status")
        data = result.get("data")
        results = data.get("results") if isinstance(data, dict) else None
        if (isinstance(status, int) and status >= 400) or any(
            item.get("status") == "FAILED" for item in results or []
        ):
            raise CommandError(f"{command} was rejected")


def _parse_device(item: dict[str, Any]) -> Device | None:
    """Read a device, which may be nested in a wrapper such as complexCloud."""
    details = item
    if not item.get("deviceId"):
        for wrapper in ("complexCloud", "cloud", "basic"):
            if isinstance(item.get(wrapper), dict):
                details = item[wrapper]
                break
    device_id = details.get("deviceId")
    name = (
        item.get("label")
        or details.get("deviceName")
        or details.get("label")
        or details.get("name")
        or item.get("name")
    )
    return Device(device_id, name or "SmartThings device") if device_id else None
