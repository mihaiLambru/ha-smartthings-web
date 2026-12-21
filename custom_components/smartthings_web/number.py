"""Sound volume."""

from __future__ import annotations

from typing import override

from homeassistant.components.number import NumberEntity
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CAP_VOLUME
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator
from .entity import SmartThingsWebEntity, devices_with

PARALLEL_UPDATES = 1

VOLUME = (CAP_VOLUME, "volume")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartThingsWebConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the volume of each vacuum."""
    async_add_entities(
        Volume(entry.runtime_data, device_id) for device_id in devices_with(entry, VOLUME)
    )


class Volume(SmartThingsWebEntity, NumberEntity):
    """The volume of the robot's voice."""

    _attr_translation_key = "volume"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    # The POWERbot ignores values between these steps.
    _attr_native_step = 20

    def __init__(self, coordinator: SmartThingsWebCoordinator, device_id: str) -> None:
        """Initialize."""
        super().__init__(coordinator, device_id, "volume")

    @property
    @override
    def native_value(self) -> int | None:
        return self.attribute(VOLUME)

    @override
    async def async_set_native_value(self, value: float) -> None:
        await self.async_run(CAP_VOLUME, "setVolume", int(value))
