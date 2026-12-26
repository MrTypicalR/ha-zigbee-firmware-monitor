"""Collects the Zigbee devices with firmware and gives each a status.

The devices, versions and progress come from the update entities of ZHA. The community list is read once a day,
only to explain what ZHA leaves open.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import json
import logging
from typing import TYPE_CHECKING, Any

import aiohttp

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    COMMUNITY_URL,
    CONF_BLOCKED,
    CONF_COMMUNITY_LIST,
    CONF_PROTECT_SAFETY,
    DOMAIN,
    LIST_EVERY,
    LIST_RETRY,
    SCAN_INTERVAL,
    ZHA_DOMAIN,
)
from .models import Counts, Device, Index, Verdict, judge, number, parse_index, parse_version
from .zha_details import Details, read_details

if TYPE_CHECKING:
    from .watch import Watch

_LOGGER = logging.getLogger(__name__)

SAFETY_CLASSES = {"smoke", "gas", "carbon_monoxide"}

type FirmwareConfigEntry = ConfigEntry[FirmwareCoordinator]


@dataclass
class FirmwareData:
    """Every device with its status."""

    devices: dict[str, Device] = field(default_factory=dict)
    verdicts: dict[str, Verdict] = field(default_factory=dict)
    details_read: bool = True
    built: float = 0

    @property
    def counts(self) -> Counts:
        """How many devices have which status."""
        return Counts.of(self.verdicts.values())


def _parse_list(content: bytes) -> Index:
    return parse_index(json.loads(content))


def _device_class(entity: er.RegistryEntry) -> str | None:
    return entity.device_class or entity.original_device_class


class FirmwareCoordinator(DataUpdateCoordinator[FirmwareData]):
    """The Zigbee devices of ZHA and their firmware."""

    config_entry: FirmwareConfigEntry

    def __init__(self, hass: HomeAssistant, entry: FirmwareConfigEntry) -> None:
        """Set up; the first refresh reads ZHA."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.watch: Watch | None = None
        self.index: Index | None = None
        self.list_read: datetime | None = None
        self.list_error: str | None = None
        self._list_etag: str | None = None
        self._list_tried: datetime | None = None
        self._list_lock = asyncio.Lock()
        self._tracked: frozenset[str] = frozenset()
        self._untrack: CALLBACK_TYPE | None = None
        self._debouncer = Debouncer(hass, _LOGGER, cooldown=3, immediate=True, function=self.async_rebuild)

    # ------------------------------------------------------------ options

    @property
    def use_list(self) -> bool:
        """Whether the community list is read."""
        return bool(self.config_entry.options.get(CONF_COMMUNITY_LIST, True))

    @property
    def protect_safety(self) -> bool:
        """Whether smoke, gas and CO detectors are never updated."""
        return bool(self.config_entry.options.get(CONF_PROTECT_SAFETY, True))

    @property
    def blocked(self) -> list[str]:
        """The devices you blocked, by device ID."""
        return list(self.config_entry.options.get(CONF_BLOCKED) or [])

    # ------------------------------------------------------------ reading

    async def _async_update_data(self) -> FirmwareData:
        self.async_read_list()
        return self.build()

    @callback
    def async_rebuild(self) -> None:
        """Look again at what Home Assistant knows now."""
        try:
            data = self.build()
        except UpdateFailed as err:
            _LOGGER.debug("Not updated: %s", err)
            return
        self.async_set_updated_data(data)

    @callback
    def async_ensure_fresh(self) -> None:
        """Look again when an update entity changed after the last look, so the card never shows old versions."""
        built = self.data.built if self.data else 0
        states = (self.hass.states.get(entity_id) for entity_id in self._tracked)
        if any(state is not None and state.last_updated.timestamp() > built for state in states):
            self.async_rebuild()

    @callback
    def build(self) -> FirmwareData:
        """Every update entity of ZHA, with the status."""
        entries = [
            entry
            for entry in self.hass.config_entries.async_entries(ZHA_DOMAIN)
            if entry.state is ConfigEntryState.LOADED
        ]
        if not entries:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="zha_not_ready")
        details = read_details(self.hass)
        data = FirmwareData(details_read=bool(details), built=dt_util.utcnow().timestamp())
        entities = er.async_get(self.hass)
        for entry in entries:
            for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
                if entity.domain != "update" or entity.device_id is None or entity.disabled_by is not None:
                    continue
                device = self._device(entity, details or {})
                if device is not None:
                    data.devices[device.device_id] = device
                    data.verdicts[device.device_id] = judge(
                        device, self.index if self.use_list else None, self.protect_safety
                    )
        self._track(frozenset(device.entity_id for device in data.devices.values()))
        return data

    def _device(self, entity: er.RegistryEntry, details: dict[str, Details]) -> Device | None:
        state = self.hass.states.get(entity.entity_id)
        info = dr.async_get(self.hass).async_get(entity.device_id) if entity.device_id else None
        if state is None or info is None:
            return None
        ieee = next((item[1] for item in info.identifiers if item[0] == ZHA_DOMAIN), None)
        detail = details.get(str(ieee), Details())
        attributes = state.attributes
        latest = parse_version(attributes.get("latest_version"))
        battery, safety, light = self._siblings(info.id)
        area = ar.async_get(self.hass).async_get_area(info.area_id) if info.area_id else None
        return Device(
            device_id=info.id,
            entity_id=entity.entity_id,
            name=info.name_by_user or info.name or entity.entity_id,
            area=area.name if area else None,
            maker=info.manufacturer,
            model=info.model,
            mains=detail.mains if detail.mains is not None else (False if battery is not None else None),
            battery=battery,
            available=state.state != STATE_UNAVAILABLE,
            installed=parse_version(attributes.get("installed_version")),
            latest=latest,
            offered=state.state == STATE_ON,
            skipped=latest is not None and parse_version(attributes.get("skipped_version")) == latest,
            in_progress=bool(attributes.get("in_progress")),
            percentage=number(attributes.get("update_percentage")),
            query=detail.query,
            safety=safety,
            blocked_by_user=info.id in self.blocked,
            light=light,
            release_url=attributes.get("release_url"),
            release_summary=attributes.get("release_summary"),
        )

    def _siblings(self, device_id: str) -> tuple[float | None, bool, bool]:
        """The battery level, whether this is a smoke, gas or CO detector, and whether it is a light."""
        battery: float | None = None
        safety = light = False
        for entity in er.async_entries_for_device(er.async_get(self.hass), device_id, include_disabled_entities=True):
            device_class = _device_class(entity)
            if entity.domain == "binary_sensor" and device_class in SAFETY_CLASSES:
                safety = True
            elif entity.domain == "light":
                light = True
            elif entity.domain == "sensor" and device_class == "battery" and battery is None:
                state = self.hass.states.get(entity.entity_id)
                battery = number(state.state) if state else None
        return battery, safety, light

    # ------------------------------------------------------------ following the update entities

    @callback
    def _track(self, entity_ids: frozenset[str]) -> None:
        if entity_ids == self._tracked:
            return
        self.async_stop_tracking()
        self._tracked = entity_ids
        if entity_ids:
            self._untrack = async_track_state_change_event(self.hass, list(entity_ids), self._async_state_changed)

    @callback
    def async_stop_tracking(self) -> None:
        """Stop listening to the update entities."""
        if self._untrack is not None:
            self._untrack()
            self._untrack = None
        self._tracked = frozenset()

    @callback
    def _async_state_changed(self, _event: Event[EventStateChangedData]) -> None:
        self._debouncer.async_schedule_call()

    @callback
    def async_shutdown_all(self) -> None:
        """Stop everything of this entry."""
        self.async_stop_tracking()
        self._debouncer.async_shutdown()

    # ------------------------------------------------------------ the community list

    @callback
    def async_read_list(self, force: bool = False) -> None:
        """Read the list in the background when it is time; nothing waits for it."""
        if not self.use_list:
            return
        now = dt_util.utcnow()
        due = force or self._list_tried is None
        if not due and self._list_tried is not None:
            due = now - self._list_tried >= (LIST_RETRY if self.list_error else LIST_EVERY)
        if due:
            self._list_tried = now
            self.config_entry.async_create_background_task(self.hass, self._async_read_list(), f"{DOMAIN}_list")

    async def _async_read_list(self) -> None:
        async with self._list_lock:
            headers = {"If-None-Match": self._list_etag} if self._list_etag and self.index is not None else {}
            try:
                async with asyncio.timeout(60):
                    response = await async_get_clientsession(self.hass).get(COMMUNITY_URL, headers=headers)
                    if response.status != 304:
                        response.raise_for_status()
                        content = await response.read()
                        self.index = await self.hass.async_add_executor_job(_parse_list, content)
                        self._list_etag = response.headers.get("ETag")
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                if self.list_error is None:
                    _LOGGER.warning("The community firmware list could not be read: %s", err or type(err).__name__)
                self.list_error = type(err).__name__
                return
            self.list_error = None
            self.list_read = dt_util.utcnow()
        self.async_rebuild()

    # ------------------------------------------------------------ actions

    async def async_check(self, read_list: bool = True) -> None:
        """Ask every device for its firmware now. ZHA does this for the whole network when one entity is updated."""
        if read_list:
            self.async_read_list(force=True)
        if self.data and self.data.devices:
            entity_id = next(
                (item.entity_id for item in self.data.devices.values() if item.available),
                next(iter(self.data.devices.values())).entity_id,
            )
            await self.hass.services.async_call(
                "homeassistant", "update_entity", {"entity_id": [entity_id]}, blocking=True
            )
        self.async_rebuild()

    def as_dict(self) -> dict[str, Any]:
        """What the card needs to know about the list."""
        return {
            "used": self.use_list,
            "read": self.list_read.isoformat() if self.list_read else None,
            "error": self.list_error,
        }
