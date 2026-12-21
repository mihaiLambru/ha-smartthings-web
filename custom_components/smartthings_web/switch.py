"""Settings that are on or off."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client import AttributeKey
from .const import CAP_CLEANING_MODE, CAP_DO_NOT_DISTURB
from .coordinator import SmartThingsWebConfigEntry, SmartThingsWebCoordinator
from .entity import SmartThingsWebEntity, devices_with

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SettingDescription(SwitchEntityDescription):
    """A setting with separate commands for on and off."""

    source: AttributeKey
    on_value: Any
    on_command: str
    off_command: str


DESCRIPTIONS = (
    SettingDescription(
        key="do_not_disturb",
        translation_key="do_not_disturb",
        source=(CAP_DO_NOT_DISTURB, "doNotDisturb"),
        on_value="on",
        on_command="doNotDisturbOn",
        off_command="doNotDisturbOff",
    ),
    SettingDescription(
        key="repeat",
        translation_key="repeat",
        source=(CAP_CLEANING_MODE, "repeatModeEnabled"),
        on_value=True,
        on_command="enableRepeatMode",
        off_command="disableRepeatMode",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SmartThingsWebConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up settings."""
    async_add_entities(
        SettingSwitch(entry.runtime_data, device_id, description)
        for description in DESCRIPTIONS
        for device_id in devices_with(entry, description.source)
    )


class SettingSwitch(SmartThingsWebEntity, SwitchEntity):
    """A setting of the vacuum."""

    entity_description: SettingDescription
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: SmartThingsWebCoordinator,
        device_id: str,
        description: SettingDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, device_id, description.key)
        self.entity_description = description

    @property
    @override
    def is_on(self) -> bool | None:
        value = self.attribute(self.entity_description.source)
        return None if value is None else value == self.entity_description.on_value

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        description = self.entity_description
        await self.async_run(description.source[0], description.on_command)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        description = self.entity_description
        await self.async_run(description.source[0], description.off_command)
