"""Base entity."""

from __future__ import annotations

from typing import Any, override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import AttributeKey, Device
from .const import DOMAIN
from .coordinator import SmartThingsWebCoordinator


class SmartThingsWebEntity(CoordinatorEntity[SmartThingsWebCoordinator]):
    """An entity that belongs to one SmartThings device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SmartThingsWebCoordinator, device_id: str, key: str) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_unique_id = f"{device_id}_{key}"
        device = coordinator.data[device_id]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=device.name,
            manufacturer="Samsung",
            model=str(device.attributes.get(("ocf", "mnmo")) or "").split("|")[0] or None,
            sw_version=device.attributes.get(("ocf", "mnfv")) or None,
        )

    @property
    def device(self) -> Device | None:
        """Return the device, or None if it left the account."""
        return self.coordinator.data.get(self._device_id)

    def attribute(self, key: AttributeKey) -> Any:
        """Return an attribute of the device."""
        return self.device.attributes.get(key) if self.device else None

    @property
    @override
    def available(self) -> bool:
        return super().available and self.device is not None and self.device.online
