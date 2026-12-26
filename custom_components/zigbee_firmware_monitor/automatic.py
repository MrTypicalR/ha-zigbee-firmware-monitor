"""Installs updates by itself, at the time you chose. What is next is decided in schedule.py; this does it.

It never installs what is blocked or skipped, and starts nothing while another update runs.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.update import UpdateEntityFeature
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    CONF_AUTO_BACKUP,
    CONF_AUTO_BATTERY,
    CONF_AUTO_ENABLED,
    CONF_AUTO_FROM,
    CONF_AUTO_RESTART,
    CONF_AUTO_SOFTWARE,
    CONF_AUTO_UNTIL,
    CONF_AUTO_WAIT_DAYS,
    CONF_AUTOMATIC,
    ZHA_DOMAIN,
)
from .models import Result, web_url
from .schedule import (
    PLANNED,
    WAITING,
    Job,
    Memory,
    Plan,
    Software,
    follow_job,
    next_device,
    next_software,
    night_message,
    parse_time,
    ready_at,
    software_state,
    window,
    zigbee_state,
)

if TYPE_CHECKING:
    from .watch import Watch

_LOGGER = logging.getLogger(__name__)

EVERY = timedelta(minutes=1)
# After a start, ZHA first has to find its devices again.
SETTLE_SECONDS = 180
MAX_RESTARTS = 2
# Home Assistant itself and its operating system: they restart everything, so they are done last.
LAST = {"home_assistant_core_version_latest", "home_assistant_os_version_latest"}


def plan_from_options(options: dict[str, Any]) -> Plan:
    """What you chose."""
    chosen = options.get(CONF_AUTOMATIC)
    chosen = chosen if isinstance(chosen, dict) else {}
    try:
        days = max(0, int(chosen.get(CONF_AUTO_WAIT_DAYS, 3)))
    except (TypeError, ValueError):
        days = 3
    return Plan(
        enabled=bool(chosen.get(CONF_AUTO_ENABLED, False)),
        start=parse_time(chosen.get(CONF_AUTO_FROM), time(2)),
        end=parse_time(chosen.get(CONF_AUTO_UNTIL), time(6)),
        battery=bool(chosen.get(CONF_AUTO_BATTERY, False)),
        software=tuple(str(item) for item in chosen.get(CONF_AUTO_SOFTWARE) or []),
        wait_days=days,
        restart=bool(chosen.get(CONF_AUTO_RESTART, False)),
        backup=bool(chosen.get(CONF_AUTO_BACKUP, True)),
    )


def can_install(state: State | None) -> bool:
    """Whether an update entity can install at all; some only tell that there is a new version."""
    features = state.attributes.get("supported_features") if state else None
    return isinstance(features, int) and bool(features & UpdateEntityFeature.INSTALL)


def not_selectable(hass: HomeAssistant) -> list[str]:
    """Update entities the schedule cannot do: Zigbee firmware has its own rules, others cannot install."""
    registry = er.async_get(hass)
    result = []
    for state in hass.states.async_all("update"):
        entry = registry.async_get(state.entity_id)
        if (entry is not None and entry.platform == ZHA_DOMAIN) or (
            state.state != STATE_UNAVAILABLE and not can_install(state)
        ):
            result.append(state.entity_id)
    return sorted(result)


def restart_needed(hass: HomeAssistant) -> bool:
    """Whether something waits for a restart of Home Assistant."""
    try:
        from homeassistant.helpers import system_state  # noqa: PLC0415 - since Home Assistant 2026.12
    except ImportError:
        pass
    else:
        if system_state.async_get(hass).home_assistant_restart_required:
            return True
    # The Marketplace and HACS ask for it with a repair.
    return any(
        issue.active and issue.translation_key == "restart_required" for issue in ir.async_get(hass).issues.values()
    )


def backup_runs(hass: HomeAssistant) -> bool:
    """Whether Home Assistant makes or restores a backup now. A restart would spoil it."""
    entity_id = er.async_get(hass).async_get_entity_id("sensor", "backup", "backup_manager_state")
    state = hass.states.get(entity_id) if entity_id else None
    return state is not None and state.state not in ("idle", STATE_UNKNOWN, STATE_UNAVAILABLE)


def update_runs(hass: HomeAssistant) -> bool:
    """Whether any update is being installed, also one you started yourself."""
    return any(state.attributes.get("in_progress") not in (None, False) for state in hass.states.async_all("update"))


class Automatic:
    """The schedule."""

    def __init__(self, hass: HomeAssistant, watch: Watch, stored: Any) -> None:
        """Read the options and what was remembered."""
        self.hass = hass
        self.watch = watch
        self.coordinator = watch.coordinator
        self.plan = plan_from_options(dict(watch.entry.options))
        self.memory = Memory.from_dict(stored)
        self._not_before = 0.0 if hass.is_running else dt_util.utcnow().timestamp() + SETTLE_SECONDS
        self._busy = False

    @callback
    def async_start(self) -> list[CALLBACK_TYPE]:
        """Look every minute whether there is something to do."""
        if not self.plan.enabled:
            self.memory.job = self.memory.night = None
            return []
        if self.memory.note_versions(self.software(), dt_util.utcnow().timestamp()):
            self.watch.async_save()
        return [async_track_time_interval(self.hass, self.async_tick, EVERY)]

    # ------------------------------------------------------------ the other updates

    def software(self) -> list[Software]:
        """The updates you chose besides Zigbee firmware, as they are now."""
        return list(self._software())

    def _software(self) -> Iterator[Software]:
        registry = er.async_get(self.hass)
        for entity_id in self.plan.software:
            entry = registry.async_get(entity_id)
            if entry is not None and entry.platform == ZHA_DOMAIN:
                continue
            state = self.hass.states.get(entity_id)
            if state is None:
                yield Software(entity_id=entity_id, name=entity_id, available=False)
                continue
            attributes = state.attributes
            features = attributes.get("supported_features")
            features = features if isinstance(features, int) else 0
            yield Software(
                entity_id=entity_id,
                name=str(attributes.get("title") or state.name),
                installed=attributes.get("installed_version"),
                latest=attributes.get("latest_version"),
                offered=state.state == STATE_ON,
                available=state.state != STATE_UNAVAILABLE,
                installable=can_install(state),
                in_progress=attributes.get("in_progress") not in (None, False),
                backup=bool(features & UpdateEntityFeature.BACKUP),
                last=entry is not None and entry.platform == "hassio" and entry.unique_id in LAST,
                url=web_url(attributes.get("release_url")),
            )

    # ------------------------------------------------------------ every minute

    async def async_tick(self, _now: datetime | None = None) -> None:
        """One look, and at most one thing done."""
        if self._busy or not self.hass.is_running:
            return
        self._busy = True
        try:
            await self._async_tick()
        finally:
            self._busy = False

    async def _async_tick(self) -> None:
        now = dt_util.utcnow().timestamp()
        items = self.software()
        if self.memory.note_versions(items, now):
            self.watch.async_save()
        if self.memory.job is not None and not self._follow(self.memory.job, items, now):
            return
        if self.watch.installs or any(item.in_progress for item in items):
            return
        begins, ends = window(dt_util.now(), self.plan.start, self.plan.end)
        is_open, night = begins.timestamp() <= now, begins.isoformat()
        if self.memory.night is not None and (not is_open or self.memory.night != night):
            self._end_night()
        if not is_open or now < self._not_before or not self.coordinator.last_update_success:
            return
        if self.memory.night is None:
            self.memory.begin_night(night)
            self.watch.async_save()
        await self._async_next(items, now, ends.timestamp())

    def _follow(self, job: Job, items: list[Software], now: float) -> bool:
        """Follow the update of an integration or app. Returns whether it ended."""
        item = next((item for item in items if item.entity_id == job.entity_id), None)
        ended = follow_job(job, item, now)
        if ended is None:
            return False
        self.memory.job = None
        self.memory.add_result(job.entity_id, job.name, job.target, ended, zigbee=False)
        if not ended:
            _LOGGER.warning("The update of %s to %s did not work", job.name, job.target)
        self.watch.async_save()
        return True

    async def _async_next(self, items: list[Software], now: float, ends: float) -> None:
        memory, plan = self.memory, self.plan
        may_restart = plan.restart and memory.restarts < MAX_RESTARTS and not memory.restart_error
        restart = may_restart and self._restart_for_us()
        item = next_software(items, memory, plan, now, ends)
        if item is not None or restart:
            # Zigbee firmware waits too: a restart after this would stop it halfway.
            if backup_runs(self.hass) or update_runs(self.hass):
                return
            if item is not None:
                await self._async_install_software(item, now)
            else:
                await self._async_restart()
            return
        data = self.coordinator.data
        device = next_device(data.devices, data.verdicts, memory, plan, self.watch.history, now, ends)
        if device is None:
            return
        target = data.verdicts[device.device_id].target
        memory.tried[device.device_id] = str(target)
        try:
            await self.watch.async_install(device.device_id, auto=True)
        except HomeAssistantError as err:
            _LOGGER.debug("Not started for %s: %s", device.name, err)

    async def _async_install_software(self, item: Software, now: float) -> None:
        self.memory.tried[item.entity_id] = str(item.latest)
        self.memory.job = Job(item.entity_id, item.name, now, item.installed, item.latest)
        # Home Assistant itself can restart from this, so write it down first.
        await self.watch.async_save_now()
        data: dict[str, Any] = {"entity_id": item.entity_id}
        if self.plan.backup and item.backup:
            data["backup"] = True
        # Not waited for: how it ends is read from the update entity, also after a restart.
        await self.hass.services.async_call("update", "install", data, blocking=False)

    def _restart_for_us(self) -> bool:
        """Only restart for what the schedule installed, not for something you are still working on."""
        return any(item.get("ok") and not item.get("zigbee") for item in self.memory.done) and restart_needed(self.hass)

    async def _async_restart(self) -> None:
        self.memory.restarts += 1
        await self.watch.async_save_now()
        try:
            # This checks the configuration first, and refuses when it has an error.
            await self.hass.services.async_call("homeassistant", "restart", {}, blocking=True)
        except HomeAssistantError as err:
            _LOGGER.warning("Home Assistant could not restart after the updates: %s", err)
            self.memory.restart_error = True
            self.watch.async_save()

    @callback
    def async_zigbee_ended(self, result: Result) -> None:
        """A device the schedule started is ready."""
        version = None if result.to_version is None else str(result.to_version)
        self.memory.add_result(result.device_id, result.name, version, result.ok, zigbee=True)

    def is_open(self) -> bool:
        """Whether it is time for automatic updates now."""
        if not self.plan.enabled:
            return False
        return window(dt_util.now(), self.plan.start, self.plan.end)[0] <= dt_util.now()

    def _end_night(self) -> None:
        message = night_message(self.memory, self._restart_for_us())
        self.memory.night = None
        self.watch.async_save()
        if message is not None and self.watch.push_result and self.watch.device_ids:
            self.watch.async_send(message, "night", silent=True)

    # ------------------------------------------------------------ for the card

    def device_state(self, device_id: str) -> str | None:
        """Whether the schedule does this device, or why not."""
        data = self.coordinator.data
        if not self.plan.enabled or data is None or device_id not in data.devices:
            return None
        return zigbee_state(
            data.devices[device_id], data.verdicts[device_id], self.memory, self.plan, self.watch.history
        )

    def as_dict(self) -> dict[str, Any]:
        """What the card shows about the schedule."""
        plan, memory = self.plan, self.memory
        if not plan.enabled:
            return {"enabled": False}
        now = dt_util.utcnow().timestamp()
        begins, ends = window(dt_util.now(), plan.start, plan.end)
        software = []
        for item in self.software():
            state = software_state(item, memory, plan, now)
            ready = ready_at(item, memory, plan) if state == WAITING else None
            software.append(
                {
                    "entity_id": item.entity_id,
                    "name": item.name,
                    "installed": item.installed,
                    "latest": item.latest,
                    "url": item.url,
                    "state": state,
                    "ready": None if ready is None else dt_util.utc_from_timestamp(ready).isoformat(),
                }
            )
        devices = self.coordinator.data.devices if self.coordinator.data else {}
        return {
            "enabled": True,
            "from": plan.start.strftime("%H:%M"),
            "until": plan.end.strftime("%H:%M"),
            "begins": begins.isoformat(),
            "ends": ends.isoformat(),
            "open": begins.timestamp() <= now,
            "devices": sorted(
                (device.name for key, device in devices.items() if self.device_state(key) == PLANNED), key=str.casefold
            ),
            "software": software,
            "running": memory.job.name if memory.job else None,
            "restart": plan.restart,
            "restart_needed": restart_needed(self.hass),
        }

    def diagnostics(self) -> dict[str, Any]:
        """Without names."""
        return {
            "tried": len(self.memory.tried),
            "failed": [item[1] for item in self.memory.failed.values()],
            "done": [{"ok": item.get("ok"), "zigbee": item.get("zigbee")} for item in self.memory.done],
            "restarts": self.memory.restarts,
            "job": self.memory.job is not None,
        }
