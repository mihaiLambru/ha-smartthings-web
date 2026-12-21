"""Robot vacuums."""

from __future__ import annotations

import logging
from typing import Any, override

from homeassistant.components.vacuum import (
    Segment,
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    ATTR_OPERATING_STATE,
    CAP_CLEANING_MODE,
    CAP_MAP_LIST,
    CAP_OPERATING_STATE,
    CAP_TURBO_MODE,
    CONF_DEVICES,
    DOMAIN,
)
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator
from .entity import SmartThingsWebEntity, supports

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

TURBO_MODE = (CAP_TURBO_MODE, "robotCleanerTurboMode")
# The API also defines extraSilence, but the POWERbot ignores it.
FAN_SPEEDS = {"silence": "quiet", "off": "smart", "on": "max"}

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

    def __init__(self, coordinator: SmartThingsWebCoordinator, device_id: str) -> None:
        """Initialize."""
        super().__init__(coordinator, device_id, "vacuum")
        self._attr_fan_speed_list = list(FAN_SPEEDS.values())

    @property
    @override
    def activity(self) -> VacuumActivity | None:
        state = self.attribute((CAP_OPERATING_STATE, ATTR_OPERATING_STATE))
        if state is not None and state not in ACTIVITIES:
            _LOGGER.debug("Unknown operating state: %s", state)
        return ACTIVITIES.get(state)

    @property
    @override
    def supported_features(self) -> VacuumEntityFeature:
        features = (
            VacuumEntityFeature.STATE
            | VacuumEntityFeature.START
            | VacuumEntityFeature.PAUSE
            | VacuumEntityFeature.RETURN_HOME
        )
        if self.device and supports(self.device, TURBO_MODE):
            features |= VacuumEntityFeature.FAN_SPEED
        if self._segments():
            features |= VacuumEntityFeature.CLEAN_AREA
        return features

    @property
    @override
    def fan_speed(self) -> str | None:
        return FAN_SPEEDS.get(self.attribute(TURBO_MODE))

    @override
    async def async_start(self) -> None:
        await self.async_run(CAP_OPERATING_STATE, "start")

    @override
    async def async_pause(self) -> None:
        await self.async_run(CAP_OPERATING_STATE, "pause")

    @override
    async def async_return_to_base(self, **kwargs: Any) -> None:
        await self.async_run(CAP_OPERATING_STATE, "returnToHome")

    @override
    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        for mode, name in FAN_SPEEDS.items():
            if name == fan_speed:
                await self.async_run(CAP_TURBO_MODE, "setRobotCleanerTurboMode", mode)
                return
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_fan_speed",
            translation_placeholders={"speeds": ", ".join(FAN_SPEEDS.values())},
        )

    def _segments(self) -> list[Segment]:
        """Return the rooms on the robot's maps. IDs look like "<map>:<room>"."""
        maps = self.attribute((CAP_MAP_LIST, "maps")) or []
        return [
            Segment(
                id=f"{item['id']}:{area['id']}",
                name=area.get("name") or area["id"],
                group=item.get("name") if len(maps) > 1 else None,
            )
            for item in maps
            for area in item.get("areaInfo") or []
        ]

    @override
    async def async_get_segments(self) -> list[Segment]:
        return self._segments()

    @override
    async def async_clean_segments(self, segment_ids: list[str], **kwargs: Any) -> None:
        known = {segment.id for segment in self._segments()}
        if missing := [item for item in segment_ids if item not in known]:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_rooms",
                translation_placeholders={"rooms": ", ".join(missing)},
            )
        rooms = [item.split(":", 1) for item in segment_ids]
        if len({map_id for map_id, _ in rooms}) != 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="different_maps"
            )
        await self.async_run(
            CAP_CLEANING_MODE,
            "setCleaningMode",
            "area",
            {"mapId": rooms[0][0], "areaIds": [area_id for _, area_id in rooms]},
        )

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Ask the user to map rooms again if the robot's rooms have changed."""
        super()._handle_coordinator_update()
        if (
            self.registry_entry
            and (seen := self.last_seen_segments) is not None
            and (current := self._segments())
            and {(s.id, s.name) for s in seen} != {(s.id, s.name) for s in current}
        ):
            self.async_create_segments_issue()
