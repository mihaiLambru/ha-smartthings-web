"""Tests for the dashboard client, run against a local fake dashboard."""

import asyncio
from collections.abc import AsyncGenerator
import json
from typing import Any

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

from custom_components.smartthings_web.client import (
    AuthError,
    CannotConnect,
    CommandError,
    InvalidCookies,
    SmartThingsWebClient,
    parse_cookies,
)

OPERATING_STATE = ("samsungce.robotCleanerOperatingState", "operatingState")


class FakeDashboard:
    """Speaks just enough of the dashboard protocol."""

    def __init__(self) -> None:
        self.calls: list[list[Any]] = []
        self.cookie_headers: list[str] = []
        self.answers: dict[tuple[str, str], list[Any]] = {
            ("find", "api/location"): [None, [{"locationId": "home"}]],
            ("find", "api/device"): [
                None,
                {
                    "data": [
                        {"complexCloud": {"deviceId": "vac", "deviceName": "Robot"}},
                        {"deviceId": "tag", "label": "Bike"},
                    ]
                },
            ],
            ("find", "api/device/status"): [
                None,
                [
                    {
                        "deviceId": "vac",
                        "componentId": "main",
                        "capabilityId": OPERATING_STATE[0],
                        "attributeName": OPERATING_STATE[1],
                        "value": "charged",
                    },
                    {
                        "deviceId": "vac",
                        "componentId": "station",
                        "capabilityId": "samsungce.robotCleanerDustBag",
                        "attributeName": "status",
                        "value": "full",
                    },
                ],
            ],
            ("find", "api/device/health"): [None, [{"deviceId": "tag", "state": "OFFLINE"}]],
        }
        self.authenticate: list[Any] = [None, {"user": {"uuid": "user-1"}}]
        self.redirect: str | None = None
        self.socket: web.WebSocketResponse | None = None
        self.pongs = 0

    async def page(self, request: web.Request) -> web.Response:
        self.cookie_headers.append(request.headers["Cookie"])
        if self.redirect:
            return web.Response(status=302, headers={"Location": self.redirect})
        resp = web.Response(text="<script>window._app = {csrfToken: 'to&ken'}</script>")
        resp.set_cookie("_csrf", "fresh")
        return resp

    async def ws(self, request: web.Request) -> web.WebSocketResponse:
        assert request.query["csrfToken"] == "to&ken"
        self.cookie_headers.append(request.headers["Cookie"])
        self.socket = ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_str('0{"sid":"x"}')
        async for msg in ws:
            if msg.data == "40":
                await ws.send_str('40{"sid":"y"}')
            elif msg.data == "3":
                self.pongs += 1
            else:
                start = msg.data.index("[")
                call = json.loads(msg.data[start:])
                self.calls.append(call)
                answer = (
                    self.authenticate
                    if call[0] == "authenticate"
                    else self.answers.get((call[0], call[1]), [None, {}])
                )
                await ws.send_str(f"43{msg.data[2:start]}{json.dumps(answer)}")
        return ws


@pytest.fixture
async def dashboard(socket_enabled: None) -> AsyncGenerator[tuple[FakeDashboard, str]]:
    """Run the fake dashboard."""
    fake = FakeDashboard()
    app = web.Application()
    app.router.add_get("/location", fake.page)
    app.router.add_get("/socket.io/", fake.ws)
    async with TestServer(app, host="127.0.0.1") as server:
        yield fake, str(server.make_url("")).rstrip("/")


@pytest.fixture
async def session() -> AsyncGenerator[aiohttp.ClientSession]:
    """Create a session without a cookie jar."""
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as value:
        yield value


async def _wait_for(condition) -> None:
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(0.01)


def test_parse_cookies_drops_other_sites() -> None:
    """Samsung account cookies must not be stored."""
    raw = json.dumps(
        {
            "cookies": [
                {"name": "cake_session", "value": "s", "domain": "my.smartthings.com"},
                {"name": "_JTKN", "value": "t", "domain": ".smartthings.com"},
                {"name": "sa_id", "value": "x", "domain": ".samsung.com"},
                {"name": "JSESSIONID", "value": "x", "domain": "account.smartthings.com"},
                {"name": "evil", "value": "x", "domain": "notsmartthings.com"},
            ]
        }
    )
    assert parse_cookies(raw) == {"cake_session": "s", "_JTKN": "t"}


def test_parse_cookies_other_formats() -> None:
    """Cookie-Editor lists and Cookie headers work too."""
    assert parse_cookies('[{"name":"cake_session","value":"a=b"}]') == {"cake_session": "a=b"}
    assert parse_cookies("Cookie: cake_session=a=b; x=1") == {"cake_session": "a=b", "x": "1"}


@pytest.mark.parametrize(
    "raw", ["", "{", "[1]", "3", '{"cookies": 5}', "x=1", '[{"name":"cake_session","value":""}]']
)
def test_parse_cookies_invalid(raw: str) -> None:
    """Unusable input is refused."""
    with pytest.raises(InvalidCookies):
        parse_cookies(raw)


async def test_connect_and_read(dashboard, session) -> None:
    """Connecting authenticates and devices include their state."""
    fake, url = dashboard
    saved: list[dict[str, str]] = []
    client = SmartThingsWebClient(
        session, {"cake_session": "s"}, on_cookies_changed=saved.append, base_url=url
    )
    await client.connect()
    assert client.connected
    assert client.user_id == "user-1"
    # Cookies set by the page are saved and already used by the socket.
    assert saved == [{"cake_session": "s", "_csrf": "fresh"}]
    assert fake.cookie_headers == ["cake_session=s", "cake_session=s; _csrf=fresh"]

    devices = await client.get_devices()
    assert devices["vac"].name == "Robot"
    assert devices["vac"].online
    assert devices["vac"].attributes == {
        OPERATING_STATE: "charged",
        ("station/samsungce.robotCleanerDustBag", "status"): "full",
    }
    assert not devices["tag"].online
    await client.close()
    assert not client.connected


async def test_expired_session(dashboard, session) -> None:
    """A redirect to the login page, or a 401 on the socket, is an auth error."""
    fake, url = dashboard
    client = SmartThingsWebClient(session, {"cake_session": "s"}, base_url=url)
    fake.redirect = "/login"
    with pytest.raises(AuthError):
        await client.connect()
    fake.redirect = None
    fake.authenticate = [{"name": "NotAuthenticated", "code": 401}]
    with pytest.raises(AuthError):
        await client.connect()
    assert not client.connected


async def test_unreachable(session, socket_enabled) -> None:
    """Network errors are reported as such."""
    client = SmartThingsWebClient(session, {"cake_session": "s"}, base_url="http://127.0.0.1:1")
    with pytest.raises(CannotConnect):
        await client.connect()


async def test_send_command(dashboard, session) -> None:
    """Commands use patch on api/device, and refusals raise."""
    fake, url = dashboard
    client = SmartThingsWebClient(session, {"cake_session": "s"}, base_url=url)
    await client.connect()
    fake.answers["patch", "api/device"] = [
        None,
        {"status": 200, "data": {"results": [{"status": "COMPLETED"}]}},
    ]
    await client.send_command("vac", OPERATING_STATE[0], "start")
    assert fake.calls[-1] == [
        "patch",
        "api/device",
        "vac",
        {
            "query": {
                "execute": True,
                "commands": [
                    {
                        "componentId": "main",
                        "capability": OPERATING_STATE[0],
                        "command": "start",
                        "arguments": [],
                    }
                ],
            }
        },
        {},
    ]
    await client.send_command("vac", "audioVolume", "setVolume", 40)
    assert fake.calls[-1][3]["query"]["commands"][0]["arguments"] == [40]
    fake.answers["patch", "api/device"] = [
        None,
        {"status": 200, "data": {"results": [{"status": "FAILED"}]}},
    ]
    with pytest.raises(CommandError):
        await client.send_command("vac", OPERATING_STATE[0], "start")
    fake.answers["patch", "api/device"] = [
        {
            "name": "GeneralError",
            "message": "Rejected HTTP Response",
            "code": 500,
            "data": {"data": {"error": {"message": "bad", "details": [{"message": "no such"}]}}},
        }
    ]
    with pytest.raises(CommandError, match="no such"):
        await client.send_command("vac", OPERATING_STATE[0], "start")
    await client.close()


async def test_events_ping_and_disconnect(dashboard, session) -> None:
    """Pushes are delivered, pings answered, and a dropped socket reported once."""
    fake, url = dashboard
    events: list[Any] = []
    drops: list[bool] = []
    client = SmartThingsWebClient(
        session,
        {"cake_session": "s"},
        on_event=lambda *args: events.append(args),
        on_disconnect=lambda: drops.append(True),
        base_url=url,
    )
    await client.connect()
    await client.subscribe()
    event = {
        "deviceId": "vac",
        "componentId": "main",
        "capability": OPERATING_STATE[0],
        "attribute": OPERATING_STATE[1],
        "value": "cleaning",
    }
    push = ["api/subscription DEVICE_EVENT", {"data": {"deviceEvent": event}}]
    await fake.socket.send_str("42" + json.dumps(push))
    await fake.socket.send_str("42not json[")
    await fake.socket.send_str("2")
    await _wait_for(lambda: events and fake.pongs)
    assert events == [("vac", OPERATING_STATE, "cleaning")]

    await fake.socket.close()
    await _wait_for(lambda: drops)
    assert drops == [True]
    assert not client.connected
    with pytest.raises(CannotConnect):
        await client.send_command("vac", OPERATING_STATE[0], "start")

    await client.connect()
    await client.close()
    assert drops == [True]
