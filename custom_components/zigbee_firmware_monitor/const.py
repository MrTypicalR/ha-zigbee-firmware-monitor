"""Constants for Zigbee Firmware Monitor."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "zigbee_firmware_monitor"
ZHA_DOMAIN: Final = "zha"

CARD_FILENAME: Final = "zigbee-firmware-monitor-card.js"
FRONTEND_URL_BASE: Final = f"/{DOMAIN}_static"

# The firmware list of the Zigbee2MQTT project. Only read, to explain what ZHA leaves open; nothing is installed from it.
COMMUNITY_URL: Final = "https://raw.githubusercontent.com/Koenkk/zigbee-OTA/master/index.json"

SCAN_INTERVAL: Final = timedelta(minutes=10)
LIST_EVERY: Final = timedelta(hours=24)
LIST_RETRY: Final = timedelta(hours=1)

CONF_COMMUNITY_LIST: Final = "community_list"
CONF_PROTECT_SAFETY: Final = "protect_safety"
CONF_HIDE_BLOCKED: Final = "hide_blocked"
CONF_BLOCKED: Final = "blocked_devices"
CONF_NOTIFICATIONS: Final = "notifications"
CONF_NOTIFY_DEVICES: Final = "notify_devices"
CONF_NOTIFY_NEW: Final = "notify_new"
CONF_NOTIFY_RESULT: Final = "notify_result"
CONF_NOTIFY_PATH: Final = "notify_path"

EVENT_AVAILABLE: Final = f"{DOMAIN}_update_available"
EVENT_INSTALLED: Final = f"{DOMAIN}_installed"
EVENT_FAILED: Final = f"{DOMAIN}_failed"

KEEP_HISTORY: Final = 20
