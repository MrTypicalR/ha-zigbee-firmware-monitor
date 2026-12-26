"""The few things ZHA only knows inside: which firmware a device asked for, and whether it has a battery.

Everything else comes from Home Assistant's own states and registries. This part uses ZHA's internals, so a Home
Assistant update can change them. Then it returns None or less, and the card says that the reasons are missing;
ZHA itself is never touched.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.core import HomeAssistant

from .models import Query

_LOGGER = logging.getLogger(__name__)

OTA_CLUSTER = 0x0019


@dataclass(frozen=True)
class Details:
    """What ZHA knows about one device."""

    mains: bool | None = None
    query: Query | None = None


def _query(zigpy_device: Any) -> Query | None:
    """The last firmware question of a device; it is kept over a restart."""
    for number, endpoint in zigpy_device.endpoints.items():
        if number == 0:
            continue
        for clusters in (endpoint.out_clusters, endpoint.in_clusters):
            command = getattr(clusters.get(OTA_CLUSTER), "last_query_cmd", None)
            if command is None:
                continue
            hardware = getattr(command, "hardware_version", None)
            return Query(
                manufacturer=int(command.manufacturer_code),
                image_type=int(command.image_type),
                version=int(command.current_file_version),
                hardware=None if hardware is None else int(hardware),
            )
    return None


def read_details(hass: HomeAssistant) -> dict[str, Details] | None:
    """By IEEE address, or None when ZHA cannot be read."""
    try:
        from homeassistant.components.zha.helpers import get_zha_gateway_proxy  # noqa: PLC0415

        proxies = dict(get_zha_gateway_proxy(hass).device_proxies)
    except Exception as err:  # noqa: BLE001 - the internals of another integration
        _LOGGER.debug("ZHA's details cannot be read: %r", err)
        return None
    result: dict[str, Details] = {}
    for ieee, proxy in proxies.items():
        try:
            device = proxy.device
            mains = device.is_mains_powered
            result[str(ieee)] = Details(mains=None if mains is None else bool(mains), query=_query(device.device))
        except Exception as err:  # noqa: BLE001 - the internals of another integration
            _LOGGER.debug("ZHA's details of a device cannot be read: %r", err)
    return result
