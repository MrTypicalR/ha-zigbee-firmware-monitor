"""What Zigbee Firmware Monitor remembers, does and sends.

- New firmware: the event zigbee_firmware_monitor_update_available and, when chosen, one push per version. What is
  already there when you add the integration gives no push.
- Running updates, started here or in Home Assistant itself: how far, how long still, and how it ended. That gives
  the event zigbee_firmware_monitor_installed or _failed and, when chosen, a push. What the schedule installs gives one
  message for the whole night instead.
- Blocked devices: when ZHA offers them firmware anyway, that version is skipped in Home Assistant, so "Update all"
  leaves them alone. When you unblock the device, the skip is taken away again.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify

from .automatic import Automatic
from .const import (
    CONF_HIDE_BLOCKED,
    CONF_NOTIFICATIONS,
    CONF_NOTIFY_DEVICES,
    CONF_NOTIFY_NEW,
    CONF_NOTIFY_PATH,
    CONF_NOTIFY_RESULT,
    DOMAIN,
    EVENT_AVAILABLE,
    EVENT_FAILED,
    EVENT_INSTALLED,
    KEEP_HISTORY,
)
from .coordinator import FirmwareCoordinator, FirmwareData
from .models import (
    BLOCKED,
    GIVE_UP_SECONDS,
    OFFLINE,
    UPDATE_AVAILABLE,
    Device,
    Install,
    Result,
    Verdict,
    after_restart,
    begin,
    follow,
    install_from_dict,
    install_to_dict,
    later_versions,
    new_message,
    result_message,
    version_text,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# After an update every device is asked again, so a next version shows up right away.
CHECK_AFTER_SECONDS = 30
# New firmware this soon after an update is the next step of the same update.
FOLLOW_UP_SECONDS = 24 * 3600


def watch_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """The store. One object per entry, so a reload right after a change reads what is not on disk yet."""
    stores: dict[str, Store[dict[str, Any]]] = hass.data.setdefault(f"{DOMAIN}_stores", {})
    if entry_id not in stores:
        stores[entry_id] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")
    return stores[entry_id]


def notification_options(options: dict[str, Any]) -> dict[str, Any]:
    """The notification options; they live in a folded section of the options form."""
    section = options.get(CONF_NOTIFICATIONS)
    return dict(section) if isinstance(section, dict) else {}


def notify_services(hass: HomeAssistant, device_ids: Iterable[str]) -> list[str]:
    """The notify services (mobile_app_...) of the chosen phones."""
    registry = dr.async_get(hass)
    services: list[str] = []
    for device_id in device_ids:
        device = registry.async_get(device_id)
        if device is None:
            continue
        # Since Home Assistant 2026.12 a device has one config entry; older versions only know the set.
        entry_ids = [device.config_entry_id] if getattr(device, "config_entry_id", None) else device.config_entries
        for entry_id in entry_ids:
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry is None or entry.domain != "mobile_app":
                continue
            service = f"mobile_app_{slugify(str(entry.data.get('device_name') or device.name or ''))}"
            if not hass.services.has_service("notify", service):
                _LOGGER.warning("The phone %s has no notify service %s", device.name, service)
            elif service not in services:
                services.append(service)
    return services


class Watch:
    """New firmware, running updates and blocked devices."""

    def __init__(self, hass: HomeAssistant, coordinator: FirmwareCoordinator) -> None:
        """Read the options."""
        self.hass = hass
        self.coordinator = coordinator
        self.entry = coordinator.config_entry
        notify = notification_options(dict(self.entry.options))
        self.device_ids: list[str] = list(notify.get(CONF_NOTIFY_DEVICES) or [])
        self.push_new = bool(notify.get(CONF_NOTIFY_NEW, True))
        self.push_result = bool(notify.get(CONF_NOTIFY_RESULT, True))
        self.open_path = str(notify.get(CONF_NOTIFY_PATH) or "").strip()
        self.hide_blocked = bool(self.entry.options.get(CONF_HIDE_BLOCKED, True))
        self._store = watch_store(hass, self.entry.entry_id)
        self.baseline = False
        self.told: dict[str, int] = {}
        self.hidden: dict[str, int] = {}
        self.installs: dict[str, Install] = {}
        self.history: list[dict[str, Any]] = []
        self.automatic: Automatic | None = None
        self._resumed = False
        self._cancel_check: CALLBACK_TYPE | None = None

    # ------------------------------------------------------------ setup and storage

    async def async_setup(self) -> list[CALLBACK_TYPE]:
        """Load what was remembered and start; returns what stops it."""
        # A copy: the store hands out the data it is about to write.
        stored = dict(await self._store.async_load() or {})
        self.baseline = bool(stored.get("baseline"))
        self.told = {str(key): int(value) for key, value in (stored.get("told") or {}).items()}
        self.hidden = {str(key): int(value) for key, value in (stored.get("hidden") or {}).items()}
        self.history = [item for item in stored.get("history") or [] if isinstance(item, dict)][-KEEP_HISTORY:]
        for item in stored.get("installs") or []:
            if (install := install_from_dict(item)) is not None:
                self.installs[install.device_id] = install
        self._resumed = bool(self.installs)
        self.automatic = Automatic(self.hass, self, stored.get("automatic"))
        stop = [self.coordinator.async_add_listener(self._async_updated), self._stop_check]
        stop += self.automatic.async_start()
        self._async_updated()
        return stop

    def async_save(self) -> None:
        """Write soon."""
        self._store.async_delay_save(self._to_store, 5)

    async def async_save_now(self) -> None:
        """Write now, right before something that can restart Home Assistant."""
        await self._store.async_save(self._to_store())

    def _to_store(self) -> dict[str, Any]:
        return {
            "baseline": self.baseline,
            "told": dict(self.told),
            "hidden": dict(self.hidden),
            "installs": [install_to_dict(install) for install in self.installs.values()],
            "history": self.history[-KEEP_HISTORY:],
            "automatic": self.automatic.memory.to_dict() if self.automatic else {},
        }

    # ------------------------------------------------------------ watching

    @callback
    def _async_updated(self) -> None:
        data = self.coordinator.data
        if data is None or not self.coordinator.last_update_success:
            return
        now = dt_util.utcnow().timestamp()
        changed = self._check_installs(data, now)
        changed = self._check_new(data) or changed
        changed = self._check_blocked(data) or changed
        if changed:
            self.async_save()

    def _check_installs(self, data: FirmwareData, now: float) -> bool:
        changed = False
        resumed, self._resumed = self._resumed, False
        for device_id, install in list(self.installs.items()):
            device = data.devices.get(device_id)
            if resumed:
                away = device is None or data.verdicts[device_id].status == OFFLINE
                if away and now - install.started < GIVE_UP_SECONDS:
                    # ZHA is still starting: decide later.
                    self._resumed = True
                    continue
                following, result = after_restart(install, device, now)
            elif device is None:
                # Removed from ZHA, or ZHA is loading.
                following, result = (None, None) if now - install.started > GIVE_UP_SECONDS else (install, None)
            else:
                following, result = follow(install, device, now)
            if result is not None:
                del self.installs[device_id]
                self._ended(result)
                changed = True
            elif following is None:
                del self.installs[device_id]
                changed = True
            elif following != install:
                self.installs[device_id] = following
                # Not every percent has to go to the SD card; the start and the end do.
                changed = changed or following.running != install.running or following.verifying != install.verifying
        for device_id, device in data.devices.items():
            if device.in_progress and device_id not in self.installs:
                following, _result = follow(begin(device, now), device, now)
                if following is not None:
                    self.installs[device_id] = following
                    changed = True
        return changed

    def _ended(self, result: Result) -> None:
        self.history = [*self.history, asdict(result)][-KEEP_HISTORY:]
        self.hass.bus.async_fire(
            EVENT_INSTALLED if result.ok else EVENT_FAILED,
            {
                "device_id": result.device_id,
                "entity_id": result.entity_id,
                "name": result.name,
                "from_version": version_text(result.from_version),
                "to_version": version_text(result.to_version),
                "reason": result.reason,
                "seconds": round(result.ended - result.started),
            },
        )
        if result.auto and self.automatic is not None:
            self.automatic.async_zigbee_ended(result)
        elif self.push_result and self.device_ids:
            device = self.coordinator.data.devices.get(result.device_id)
            later: tuple[int, ...] = ()
            if device is not None and result.ok:
                later = later_versions(device, result.from_version, result.to_version, self.coordinator.index)
            self.async_send(result_message(result, later), f"result_{result.device_id}")
        if result.ok:
            self._stop_check()
            self._cancel_check = async_call_later(self.hass, CHECK_AFTER_SECONDS, self._async_check_again)

    @callback
    def _stop_check(self) -> None:
        if self._cancel_check is not None:
            self._cancel_check()
            self._cancel_check = None

    async def _async_check_again(self, _now: datetime) -> None:
        """Ask for the next version, unless another update runs: that needs the network for itself."""
        self._cancel_check = None
        if not self.installs:
            await self.coordinator.async_check(read_list=False)

    def follow_up(self, device: Device) -> dict[str, Any] | None:
        """The update that just brought this device to the version it runs, if there was one."""
        now = dt_util.utcnow().timestamp()
        for item in reversed(self.history):
            if item.get("device_id") == device.device_id:
                recent = now - float(item.get("ended") or 0) < FOLLOW_UP_SECONDS
                return item if item.get("ok") and recent and item.get("to_version") == device.installed else None
        return None

    def _check_new(self, data: FirmwareData) -> bool:
        changed = False
        found: list[tuple[Device, Verdict]] = []
        for device_id, verdict in data.verdicts.items():
            if verdict.status not in (UPDATE_AVAILABLE, BLOCKED) or verdict.target is None:
                continue
            if self.told.get(device_id) == verdict.target:
                continue
            self.told[device_id] = verdict.target
            changed = True
            # A blocked device gives no message; it is remembered, so unblocking it later gives none either.
            # Nor does the next step of an update that just ended: the message about that said so.
            step = self.follow_up(data.devices[device_id]) is not None
            if self.baseline and verdict.status == UPDATE_AVAILABLE and not step:
                found.append((data.devices[device_id], verdict))
        if not self.baseline:
            self.baseline = True
            changed = True
        for device, verdict in found:
            self.hass.bus.async_fire(
                EVENT_AVAILABLE,
                {
                    "device_id": device.device_id,
                    "entity_id": device.entity_id,
                    "name": device.name,
                    "from_version": version_text(device.installed),
                    "to_version": version_text(verdict.target),
                },
            )
        if found and self.push_new and self.device_ids:
            # Automatic updates ask every device again, so this can be found in the middle of the night.
            self.async_send(new_message(found), "new", silent=self.automatic is not None and self.automatic.is_open())
        return changed

    def _check_blocked(self, data: FirmwareData) -> bool:
        """Skip what ZHA offers for a blocked device, and take that back when it is no longer blocked."""
        changed = False
        for device_id, device in data.devices.items():
            blocked = data.verdicts[device_id].status == BLOCKED
            if blocked and self.hide_blocked and device.offered and device.latest is not None:
                if self.hidden.get(device_id) != device.latest:
                    self.hidden[device_id] = device.latest
                    changed = True
                    self._call_update("skip", device.entity_id)
            elif device_id in self.hidden and device.available and (not blocked or not self.hide_blocked):
                hidden = self.hidden.pop(device_id)
                changed = True
                if device.skipped and device.latest == hidden:
                    self._call_update("clear_skipped", device.entity_id)
        return changed

    def _call_update(self, service: str, entity_id: str) -> None:
        async def call() -> None:
            try:
                await self.hass.services.async_call("update", service, {"entity_id": entity_id}, blocking=True)
            except HomeAssistantError as err:
                _LOGGER.warning("update.%s did not work for %s: %s", service, entity_id, err)

        self.entry.async_create_task(self.hass, call(), f"{DOMAIN}_{service}")

    # ------------------------------------------------------------ installing

    async def async_install(self, device_id: str, auto: bool = False) -> None:
        """Start an update, after a last look at whether it is wise."""
        self.coordinator.async_rebuild()
        data = self.coordinator.data
        device = data.devices.get(device_id) if data else None
        if data is None or device is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="device_not_found")
        verdict = data.verdicts[device_id]
        names = {"name": device.name}
        if verdict.status == BLOCKED:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="blocked", translation_placeholders=names
            )
        if self.installs:
            other = next(iter(self.installs.values()))
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="busy", translation_placeholders={"name": other.name}
            )
        if verdict.status != UPDATE_AVAILABLE:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_update", translation_placeholders=names
            )
        if not verdict.can_install:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="battery_low",
                translation_placeholders={**names, "battery": str(round(device.battery or 0))},
            )
        self.installs[device_id] = begin(device, dt_util.utcnow().timestamp(), auto)
        self.async_save()
        # Not waited for, and not tied to this integration: a reload must never stop an update halfway.
        # How it ends is read from the update entity.
        await self.hass.services.async_call("update", "install", {"entity_id": device.entity_id}, blocking=False)
        self.coordinator.async_update_listeners()

    # ------------------------------------------------------------ push

    def _push_data(self, tag: str) -> dict[str, Any]:
        data: dict[str, Any] = {"tag": tag, "group": DOMAIN}
        if self.open_path:
            data["url"] = self.open_path
            data["clickAction"] = self.open_path
        return data

    def async_send(self, message: dict[str, str], tag: str, silent: bool = False) -> None:
        """Send a message to the chosen phones."""
        data = self._push_data(f"{DOMAIN}_{tag}")
        if silent:
            # No sound and no lit screen: it is there when you wake up.
            data["push"] = {"interruption-level": "passive"}
            data["importance"] = "low"
            data["channel"] = "Zigbee Firmware Monitor"
        self.entry.async_create_task(self.hass, self._async_send({**message, "data": data}), f"{DOMAIN}_push")

    async def _async_send(self, message: dict[str, Any]) -> None:
        for service in notify_services(self.hass, self.device_ids):
            try:
                await self.hass.services.async_call("notify", service, message, blocking=True)
            except HomeAssistantError as err:
                _LOGGER.warning("Could not send the message with notify.%s: %s", service, err)
