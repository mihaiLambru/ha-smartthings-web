"""Fixtures."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.smartthings_web.client import Device
from custom_components.smartthings_web.const import CONF_COOKIES, CONF_DEVICES, DOMAIN

STATE = ("samsungce.robotCleanerOperatingState", "operatingState")
BATTERY = ("battery", "battery")
TURBO = ("robotCleanerTurboMode", "robotCleanerTurboMode")
DUST_BAG = ("station/samsungce.robotCleanerDustBag", "status")
FILTER = ("samsungce.robotCleanerMotorFilter", "motorFilterStatus")
DO_NOT_DISTURB = ("custom.doNotDisturbMode", "doNotDisturb")
REPEAT = ("samsungce.robotCleanerCleaningMode", "repeatModeEnabled")
VOLUME = ("audioVolume", "volume")
MAPS = ("samsungce.robotCleanerMapList", "maps")


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load this integration in every test."""


@pytest.fixture
def client() -> Generator[MagicMock]:
    """Replace the network client."""
    mock = MagicMock()
    mock.connected = False
    mock.user_id = "user-1"
    mock.cookies = {"cake_session": "s", "_csrf": "fresh"}

    async def connect() -> None:
        mock.connected = True

    mock.connect = AsyncMock(side_effect=connect)
    mock.get_devices = AsyncMock(
        return_value={
            "vac": Device(
                "vac",
                "Robot",
                True,
                {
                    STATE: "charged",
                    BATTERY: 99,
                    TURBO: "off",
                    DUST_BAG: "normal",
                    FILTER: "normal",
                    DO_NOT_DISTURB: "off",
                    REPEAT: False,
                    VOLUME: 60,
                    MAPS: [
                        {
                            "id": "1",
                            "name": "Map1",
                            "areaInfo": [{"id": "1", "name": "Hall"}, {"id": "2", "name": "Bath"}],
                        }
                    ],
                },
            ),
            "old": Device("old", "Old robot", False, {STATE: "powerSaving", BATTERY: 100}),
            "tag": Device("tag", "Bike"),
        }
    )
    for name in ("close", "refresh", "subscribe", "extend_session", "send_command"):
        setattr(mock, name, AsyncMock())

    def create(session, cookies, **callbacks) -> MagicMock:
        mock.callbacks = callbacks
        return mock

    base = "custom_components.smartthings_web"
    with (
        patch(f"{base}.coordinator.SmartThingsWebClient", side_effect=create),
        patch(f"{base}.config_flow.SmartThingsWebClient", side_effect=create),
    ):
        yield mock


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Add a config entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="user-1",
        data={CONF_COOKIES: {"cake_session": "s"}, CONF_DEVICES: ["vac", "old"]},
    )
    entry.add_to_hass(hass)
    return entry
