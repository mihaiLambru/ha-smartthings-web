"""Maintenance sensors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import AttributeKey
from .const import CAP_DUST_BAG, CAP_MOTOR_FILTER
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator
from .entity import SmartThingsWebEntity, devices_with

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ProblemDescription(BinarySensorEntityDescription):
    """A status that is a problem unless it is normal."""

    source: AttributeKey


DESCRIPTIONS = (
    ProblemDescription(key="dust_bag", translation_key="dust_bag", source=(CAP_DUST_BAG, "status")),
    ProblemDescription(
        key="motor_filter",
        translation_key="motor_filter",
        source=(CAP_MOTOR_FILTER, "motorFilterStatus"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartThingsWebConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up maintenance sensors."""
    async_add_entities(
        ProblemSensor(entry.runtime_data, device_id, description)
        for description in DESCRIPTIONS
        for device_id in devices_with(entry, description.source)
    )


class ProblemSensor(SmartThingsWebEntity, BinarySensorEntity):
    """Turns on when a part needs attention."""

    entity_description: ProblemDescription
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: SmartThingsWebCoordinator,
        device_id: str,
        description: ProblemDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, device_id, description.key)
        self.entity_description = description

    @property
    @override
    def is_on(self) -> bool | None:
        value = self.attribute(self.entity_description.source)
        return None if value is None else value != "normal"
