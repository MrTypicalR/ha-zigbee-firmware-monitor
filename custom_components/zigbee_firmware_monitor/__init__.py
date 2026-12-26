"""Zigbee Firmware Monitor: the firmware of your ZHA devices, with the reason when there is nothing to update.

It adds a layer on top of ZHA's own update entities and never sends anything to a device itself.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import CARD_FILENAME, DOMAIN, FRONTEND_URL_BASE
from .coordinator import FirmwareConfigEntry, FirmwareCoordinator
from .services import async_setup_services
from .watch import Watch, watch_store

PLATFORMS: list[Platform] = [Platform.BUTTON, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card and register the actions."""
    integration = await async_get_integration(hass, DOMAIN)
    if hass.http is not None:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL_BASE, str(Path(__file__).parent / "frontend"), cache_headers=False)]
        )
    if "frontend" in hass.config.components:
        add_extra_js_url(hass, f"{FRONTEND_URL_BASE}/{CARD_FILENAME}?v={integration.version}")
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FirmwareConfigEntry) -> bool:
    """Set up on top of ZHA."""
    coordinator = FirmwareCoordinator(hass, entry)
    entry.async_on_unload(coordinator.async_shutdown_all)
    await coordinator.async_config_entry_first_refresh()
    coordinator.watch = Watch(hass, coordinator)
    entry.runtime_data = coordinator
    for stop in await coordinator.watch.async_setup():
        entry.async_on_unload(stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FirmwareConfigEntry) -> bool:
    """Unload. An update that runs goes on in ZHA."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget what was remembered."""
    await watch_store(hass, entry.entry_id).async_remove()
    hass.data.get(f"{DOMAIN}_stores", {}).pop(entry.entry_id, None)
