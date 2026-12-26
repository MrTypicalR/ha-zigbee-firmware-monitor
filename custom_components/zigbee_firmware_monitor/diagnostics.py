"""Diagnostics: the makers, models, versions and statuses. No names, addresses, areas or IDs."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    CONF_AUTO_SOFTWARE,
    CONF_AUTOMATIC,
    CONF_BLOCKED,
    CONF_NOTIFICATIONS,
    CONF_NOTIFY_DEVICES,
    CONF_NOTIFY_PATH,
)
from .coordinator import FirmwareConfigEntry
from .models import version_text

HISTORY_KEYS = ("ok", "reason", "from_version", "to_version", "started", "ended", "percentage", "auto")


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: FirmwareConfigEntry) -> dict[str, Any]:
    """The diagnostics."""
    coordinator = entry.runtime_data
    data = coordinator.data
    watch = coordinator.watch
    options = dict(entry.options)
    options[CONF_BLOCKED] = len(options.get(CONF_BLOCKED) or [])
    notify = dict(options.get(CONF_NOTIFICATIONS) or {})
    notify[CONF_NOTIFY_DEVICES] = len(notify.get(CONF_NOTIFY_DEVICES) or [])
    notify[CONF_NOTIFY_PATH] = bool(notify.get(CONF_NOTIFY_PATH))
    options[CONF_NOTIFICATIONS] = notify
    automatic = dict(options.get(CONF_AUTOMATIC) or {})
    automatic[CONF_AUTO_SOFTWARE] = len(automatic.get(CONF_AUTO_SOFTWARE) or [])
    options[CONF_AUTOMATIC] = automatic
    return {
        "options": options,
        "list": {**coordinator.as_dict(), "image_types": len(coordinator.index or {})},
        "zha_details_read": data.details_read,
        "counts": data.counts.by_status,
        "devices": [
            {
                "maker": device.maker,
                "model": device.model,
                "mains": device.mains,
                "battery": device.battery,
                "installed": version_text(device.installed),
                "latest": version_text(device.latest),
                "manufacturer_code": device.query.manufacturer if device.query else None,
                "image_type": device.query.image_type if device.query else None,
                "status": data.verdicts[key].status,
                "reason": data.verdicts[key].reason,
                "community": version_text(data.verdicts[key].community),
            }
            for key, device in data.devices.items()
        ],
        "automatic": watch.automatic.diagnostics() if watch and watch.automatic else None,
        "history": [
            {key: item.get(key) for key in HISTORY_KEYS}
            for item in (watch.history if watch else [])
        ],
    }
