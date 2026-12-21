"""Battery sensors."""

from __future__ import annotations

from typing import override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ATTR_BATTERY, CAP_BATTERY
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator
from .entity import SmartThingsWebEntity, devices_with

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartThingsWebConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a battery sensor for each chosen vacuum."""
    async_add_entities(
        BatterySensor(entry.runtime_data, device_id)
        for device_id in devices_with(entry, (CAP_BATTERY, ATTR_BATTERY))
    )


class BatterySensor(SmartThingsWebEntity, SensorEntity):
    """The battery level of a vacuum."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: SmartThingsWebCoordinator, device_id: str) -> None:
        """Initialize."""
        super().__init__(coordinator, device_id, "battery")

    @property
    @override
    def native_value(self) -> int | None:
        return self.attribute((CAP_BATTERY, ATTR_BATTERY))
