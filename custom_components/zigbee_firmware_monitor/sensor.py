"""Sensors: how many devices have which status, and the update that runs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import FirmwareConfigEntry, FirmwareCoordinator
from .entity import FirmwareEntity
from .models import BLOCKED, NO_INFO, UPDATE_AVAILABLE, Install

PARALLEL_UPDATES = 0


def _install(coordinator: FirmwareCoordinator) -> Install | None:
    installs = coordinator.watch.installs if coordinator.watch else {}
    return next(iter(installs.values()), None)


def _names(*statuses: str) -> Callable[[FirmwareCoordinator], dict[str, Any]]:
    def names(coordinator: FirmwareCoordinator) -> dict[str, Any]:
        data = coordinator.data
        return {
            "devices": sorted(
                (data.devices[key].name for key, verdict in data.verdicts.items() if verdict.status in statuses),
                key=str.casefold,
            )[:30]
        }

    return names


def _progress(coordinator: FirmwareCoordinator) -> int | None:
    install = _install(coordinator)
    return None if install is None else round(install.percentage or 0)


def _progress_attrs(coordinator: FirmwareCoordinator) -> dict[str, Any]:
    install = _install(coordinator)
    return {"device": install.name if install else None}


def _ready_at(coordinator: FirmwareCoordinator) -> datetime | None:
    """The expected end, in steps of five minutes so it does not change all the time."""
    install = _install(coordinator)
    now = dt_util.utcnow()
    remaining = install.remaining(now.timestamp()) if install else None
    if remaining is None:
        return None
    step = 300
    end = (now + timedelta(seconds=remaining)).timestamp()
    return dt_util.utc_from_timestamp(-(-end // step) * step)


@dataclass(frozen=True, kw_only=True)
class FirmwareSensorDescription(SensorEntityDescription):
    """A sensor with how to get its value."""

    value: Callable[[FirmwareCoordinator], Any]
    attributes: Callable[[FirmwareCoordinator], dict[str, Any]] | None = None


SENSORS: tuple[FirmwareSensorDescription, ...] = (
    FirmwareSensorDescription(
        key="updates_available",
        translation_key="updates_available",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda coordinator: coordinator.data.counts.get(UPDATE_AVAILABLE),
        attributes=_names(UPDATE_AVAILABLE),
    ),
    FirmwareSensorDescription(
        key="blocked",
        translation_key="blocked",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda coordinator: coordinator.data.counts.get(BLOCKED),
        attributes=_names(BLOCKED),
    ),
    FirmwareSensorDescription(
        key="no_info",
        translation_key="no_info",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda coordinator: coordinator.data.counts.get(*NO_INFO),
        attributes=_names(*NO_INFO),
    ),
    FirmwareSensorDescription(
        key="progress",
        translation_key="progress",
        native_unit_of_measurement=PERCENTAGE,
        value=_progress,
        attributes=_progress_attrs,
    ),
    FirmwareSensorDescription(
        key="ready_at",
        translation_key="ready_at",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=_ready_at,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FirmwareConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors."""
    async_add_entities(FirmwareSensor(entry.runtime_data, description) for description in SENSORS)


class FirmwareSensor(FirmwareEntity, SensorEntity):
    """One sensor."""

    entity_description: FirmwareSensorDescription

    @property
    def native_value(self) -> Any:
        """The value."""
        return self.entity_description.value(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The devices behind the number."""
        attributes = self.entity_description.attributes
        return attributes(self.coordinator) if attributes else None
