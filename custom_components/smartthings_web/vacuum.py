"""Robot vacuums."""

from __future__ import annotations

import logging
from typing import Any, override

from homeassistant.components.vacuum import (
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import SmartThingsWebError
from .const import ATTR_OPERATING_STATE, CAP_OPERATING_STATE, CONF_DEVICES, DOMAIN
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator
from .entity import SmartThingsWebEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

ACTIVITIES = {
    "cleaning": VacuumActivity.CLEANING,
    "moving": VacuumActivity.CLEANING,
    # The robot reports these two while it starts a job.
    "processing": VacuumActivity.CLEANING,
    "relocal": VacuumActivity.CLEANING,
    "exploring": VacuumActivity.CLEANING,
    "homing": VacuumActivity.RETURNING,
    "charging": VacuumActivity.DOCKED,
    "charged": VacuumActivity.DOCKED,
    "chargingForRemainingJob": VacuumActivity.DOCKED,
    # Emptying the dustbin into the station.
    "emitDust": VacuumActivity.DOCKED,
    "paused": VacuumActivity.PAUSED,
    "idle": VacuumActivity.IDLE,
    "powerSaving": VacuumActivity.IDLE,
    "error": VacuumActivity.ERROR,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartThingsWebConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the chosen vacuums."""
    async_add_entities(
        SmartThingsWebVacuum(entry.runtime_data, device_id)
        for device_id in entry.data[CONF_DEVICES]
        if device_id in entry.runtime_data.data
    )


class SmartThingsWebVacuum(SmartThingsWebEntity, StateVacuumEntity):
    """A Samsung robot vacuum."""

    _attr_name = None
    _attr_supported_features = (
        VacuumEntityFeature.STATE
        | VacuumEntityFeature.START
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.RETURN_HOME
    )

    def __init__(self, coordinator: SmartThingsWebCoordinator, device_id: str) -> None:
        """Initialize."""
        super().__init__(coordinator, device_id, "vacuum")

    @property
    @override
    def activity(self) -> VacuumActivity | None:
        state = self.attribute((CAP_OPERATING_STATE, ATTR_OPERATING_STATE))
        if state is not None and state not in ACTIVITIES:
            _LOGGER.debug("Unknown operating state: %s", state)
        return ACTIVITIES.get(state)

    async def _send(self, command: str) -> None:
        try:
            await self.coordinator.client.send_command(
                self._device_id, CAP_OPERATING_STATE, command
            )
        except SmartThingsWebError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    @override
    async def async_start(self) -> None:
        await self._send("start")

    @override
    async def async_pause(self) -> None:
        await self._send("pause")

    @override
    async def async_return_to_base(self, **kwargs: Any) -> None:
        await self._send("returnToHome")
