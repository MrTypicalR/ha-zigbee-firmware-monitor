"""Actions: the overview for the card, install, block, and ask for new firmware now."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util

from .const import CONF_BLOCKED, DOMAIN
from .coordinator import FirmwareCoordinator
from .models import (
    BLOCKED,
    INSTALLING,
    MIN_BATTERY,
    NO_INFO,
    NOTHING_NEWER,
    UP_TO_DATE,
    UPDATE_AVAILABLE,
    Device,
    Install,
    Verdict,
    later_versions,
    notes_for,
    sort_key,
    version_text,
)

ATTR_DEVICE_ID = "device_id"
ATTR_BLOCKED = "blocked"

DEVICE_SCHEMA = vol.Schema({vol.Required(ATTR_DEVICE_ID): cv.string})
BLOCK_SCHEMA = DEVICE_SCHEMA.extend({vol.Optional(ATTR_BLOCKED, default=True): cv.boolean})
EMPTY_SCHEMA = vol.Schema({})


def _coordinator(hass: HomeAssistant) -> FirmwareCoordinator:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")


def device_row(coordinator: FirmwareCoordinator, device: Device, verdict: Verdict) -> dict[str, Any]:
    """One device for the card."""
    watch = coordinator.watch
    index = coordinator.index if coordinator.use_list else None
    offered = verdict.status in (UPDATE_AVAILABLE, INSTALLING)
    later = later_versions(device, device.installed, verdict.target, index) if offered else ()
    notes = notes_for(device, verdict.target, index)
    step = watch.follow_up(device) if watch and offered else None
    return {
        "device_id": device.device_id,
        "entity_id": device.entity_id,
        "name": device.name,
        "area": device.area,
        "maker": device.maker,
        "model": device.model,
        "mains": device.mains,
        "battery": device.battery,
        "status": verdict.status,
        "reason": verdict.reason,
        "installed": version_text(device.installed),
        "target": version_text(verdict.target),
        "community": version_text(verdict.community),
        "can_install": verdict.can_install,
        "problem": verdict.problem,
        "blocked_by_user": device.blocked_by_user,
        # The versions that can only be installed after this one, and the update this one follows on.
        "later": [version_text(version) for version in later],
        "follows": dt_util.utc_from_timestamp(float(step["ended"])).isoformat() if step else None,
        "previous": version_text(step.get("from_version")) if step else None,
        "notes": {"url": notes.url, "text": notes.text, "find": notes.find},
        "automatic": watch.automatic.device_state(device.device_id) if watch and watch.automatic else None,
    }


def install_row(install: Install, now: float) -> dict[str, Any]:
    """A running update for the card."""
    remaining = install.remaining(now)
    return {
        "device_id": install.device_id,
        "name": install.name,
        "from": version_text(install.from_version),
        "to": version_text(install.target),
        "mains": install.mains,
        "started": dt_util.utc_from_timestamp(install.started).isoformat(),
        "percentage": None if install.percentage is None else round(install.percentage, 1),
        "remaining": None if remaining is None else round(remaining),
        "phase": "verifying" if install.verifying else "running" if install.percentage else "starting",
    }


def overview(coordinator: FirmwareCoordinator) -> dict[str, Any]:
    """Everything the card shows."""
    coordinator.async_ensure_fresh()
    data = coordinator.data
    watch = coordinator.watch
    if data is None or watch is None:
        return {"ready": False}
    now = dt_util.utcnow().timestamp()
    order = sorted(data.devices.values(), key=lambda device: sort_key(device, data.verdicts[device.device_id]))
    counts = data.counts
    history = [
        {
            "name": item.get("name"),
            "ok": bool(item.get("ok")),
            "from": version_text(item.get("from_version")),
            "to": version_text(item.get("to_version")),
            "reason": item.get("reason"),
            "percentage": item.get("percentage"),
            "mains": item.get("mains"),
            "auto": bool(item.get("auto")),
            "ended": dt_util.utc_from_timestamp(float(item.get("ended") or 0)).isoformat(),
            "seconds": round(float(item.get("ended") or 0) - float(item.get("started") or 0)),
        }
        for item in reversed(watch.history)
    ]
    return {
        "ready": True,
        "devices": [device_row(coordinator, device, data.verdicts[device.device_id]) for device in order],
        "installs": [install_row(install, now) for install in watch.installs.values()],
        "history": history,
        "counts": {
            "total": counts.total,
            "updates": counts.get(UPDATE_AVAILABLE),
            "blocked": counts.get(BLOCKED),
            "no_info": counts.get(*NO_INFO),
            "good": counts.get(UP_TO_DATE, NOTHING_NEWER),
        },
        "list": coordinator.as_dict(),
        "details_read": data.details_read,
        "min_battery": MIN_BATTERY,
        "automatic": watch.automatic.as_dict() if watch.automatic else {"enabled": False},
    }


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions. Only administrators can install, block and check."""

    async def get_overview(call: ServiceCall) -> ServiceResponse:
        return overview(_coordinator(hass))

    async def install(call: ServiceCall) -> None:
        watch = _coordinator(hass).watch
        if watch is not None:
            await watch.async_install(call.data[ATTR_DEVICE_ID])

    async def set_blocked(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        device_id = call.data[ATTR_DEVICE_ID]
        if coordinator.data is None or device_id not in coordinator.data.devices:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="device_not_found")
        blocked = [item for item in coordinator.blocked if item != device_id]
        if call.data[ATTR_BLOCKED]:
            blocked.append(device_id)
        entry = coordinator.config_entry
        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_BLOCKED: blocked})
        coordinator.async_rebuild()

    async def check(call: ServiceCall) -> None:
        await _coordinator(hass).async_check()

    hass.services.async_register(
        DOMAIN, "get_overview", get_overview, schema=EMPTY_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    async_register_admin_service(hass, DOMAIN, "install", install, schema=DEVICE_SCHEMA)
    async_register_admin_service(hass, DOMAIN, "set_blocked", set_blocked, schema=BLOCK_SCHEMA)
    async_register_admin_service(hass, DOMAIN, "check", check, schema=EMPTY_SCHEMA)
