"""A button that asks every device for its firmware now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FirmwareConfigEntry
from .entity import FirmwareEntity

PARALLEL_UPDATES = 1

CHECK = ButtonEntityDescription(key="check", translation_key="check", entity_category=EntityCategory.DIAGNOSTIC)


async def async_setup_entry(
    hass: HomeAssistant, entry: FirmwareConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the button."""
    async_add_entities([CheckButton(entry.runtime_data, CHECK)])


class CheckButton(FirmwareEntity, ButtonEntity):
    """Check now."""

    async def async_press(self) -> None:
        """Ask the devices and read the community list again."""
        await self.coordinator.async_check()
