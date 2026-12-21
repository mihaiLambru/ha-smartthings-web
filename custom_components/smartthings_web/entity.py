"""Base entity."""

from __future__ import annotations

from typing import Any, override

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import AttributeKey, Device, SmartThingsWebError
from .const import CONF_DEVICES, DOMAIN
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator


def supports(device: Device, key: AttributeKey) -> bool:
    """Return True if the device reports an attribute and has not disabled it."""
    disabled = device.attributes.get(("custom.disabledCapabilities", "disabledCapabilities"))
    return device.attributes.get(key) is not None and key[0] not in (disabled or [])


def devices_with(entry: SmartThingsWebConfigEntry, key: AttributeKey) -> list[str]:
    """Return the IDs of the chosen vacuums that support an attribute."""
    devices = entry.runtime_data.data
    return [
        device_id
        for device_id in entry.data[CONF_DEVICES]
        if device_id in devices and supports(devices[device_id], key)
    ]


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

    async def async_run(self, capability: str, command: str, *arguments: Any) -> None:
        """Run a command, and show the user if it fails."""
        try:
            await self.coordinator.client.send_command(
                self._device_id, capability, command, *arguments
            )
        except SmartThingsWebError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    @property
    @override
    def available(self) -> bool:
        return super().available and self.device is not None and self.device.online
