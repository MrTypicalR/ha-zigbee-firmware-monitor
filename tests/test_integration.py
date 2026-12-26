"""Tests in a real Home Assistant, with pytest-homeassistant-custom-component. They run on Linux (GitHub Actions).

ZHA itself is not started: a made-up ZHA entry with devices, update entities and states stands in for it.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
import sys
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    async_capture_events,
    async_mock_service,
    mock_integration,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.zigbee_firmware_monitor.const import COMMUNITY_URL, DOMAIN
from custom_components.zigbee_firmware_monitor.diagnostics import async_get_config_entry_diagnostics
from custom_components.zigbee_firmware_monitor.models import Query
from custom_components.zigbee_firmware_monitor.zha_details import Details, read_details

DETAILS = "custom_components.zigbee_firmware_monitor.coordinator.read_details"
MAKER = 0x1234
OLD, NEW, NEWER = "0x00000010", "0x00000020", "0x00000030"


class FakeZha:
    """A made-up ZHA: change the state of a device between updates."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        mock_integration(hass, MockModule("zha", async_unload_entry=AsyncMock(return_value=True)))
        self.entry = MockConfigEntry(domain="zha", title="Zigbee")
        self.entry.add_to_hass(hass)
        self.entry.mock_state(hass, ConfigEntryState.LOADED)
        self.details: dict[str, Details] = {}
        self.devices: dict[str, str] = {}
        self.entities: dict[str, str] = {}

    def add(
        self, key: str, image_type: int = 1, mains: bool = True, battery: int | None = None, alarm: bool = False,
        maker: int = MAKER, **state: Any,
    ) -> str:
        """Add a device with an update entity; returns the device ID."""
        ieee = f"00:00:00:00:00:00:00:{len(self.devices) + 1:02x}"
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.entry.entry_id, identifiers={("zha", ieee)}, name=key, manufacturer="Maker", model=f"M-{key}"
        )
        self.details[ieee] = Details(mains=mains, query=Query(maker, image_type, 0x10, 1))
        self.devices[key] = device.id
        self.entities[key] = self._entity(device.id, "update", f"{ieee}-firmware", key)
        if battery is not None:
            sensor = self._entity(device.id, "sensor", f"{ieee}-battery", f"{key}_battery", "battery")
            self.hass.states.async_set(sensor, str(battery))
        if alarm:
            self._entity(device.id, "binary_sensor", f"{ieee}-smoke", f"{key}_smoke", "smoke")
        self.set(key, **state)
        return device.id

    def _entity(self, device_id: str, domain: str, unique_id: str, name: str, device_class: str | None = None) -> str:
        return (
            er.async_get(self.hass)
            .async_get_or_create(
                domain, "zha", unique_id, config_entry=self.entry, device_id=device_id, suggested_object_id=name,
                original_device_class=device_class,
            )
            .entity_id
        )

    def set(
        self, key: str, installed: str | None = OLD, latest: str | None = None, state: str | None = None,
        in_progress: bool = False, percentage: float | None = None, skipped: str | None = None,
    ) -> None:
        """The state of an update entity, the way Home Assistant writes it."""
        if state is None:
            state = "unknown" if latest is None else "off" if latest in (installed, skipped) else "on"
        self.hass.states.async_set(
            self.entities[key],
            state,
            {
                "installed_version": installed,
                "latest_version": latest,
                "in_progress": in_progress,
                "update_percentage": percentage,
                "skipped_version": skipped,
            },
        )


@pytest.fixture
def zha(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> Iterator[FakeZha]:
    """The made-up ZHA and community list."""
    aioclient_mock.get(
        COMMUNITY_URL,
        json=[
            {"manufacturerCode": MAKER, "imageType": 1, "fileVersion": 0x20},
            {"manufacturerCode": MAKER, "imageType": 2, "fileVersion": 0x10},
        ],
    )
    fake = FakeZha(hass)
    with patch(DETAILS, side_effect=lambda _hass: fake.details):
        yield fake


async def setup(hass: HomeAssistant, **options: Any) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Zigbee Firmware Monitor", options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


async def overview(hass: HomeAssistant) -> dict[str, Any]:
    return await hass.services.async_call(DOMAIN, "get_overview", {}, blocking=True, return_response=True)


async def statuses(hass: HomeAssistant) -> dict[str, tuple[str, str | None]]:
    return {row["name"]: (row["status"], row["reason"]) for row in (await overview(hass))["devices"]}


async def act(hass: HomeAssistant, action: str, device_id: str, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, action, {"device_id": device_id, **data}, blocking=True)
    await hass.async_block_till_done()


def phone(hass: HomeAssistant) -> str:
    """A phone with the app; returns its device ID."""
    entry = MockConfigEntry(domain="mobile_app", title="Test Phone", data={"device_name": "Test Phone"})
    entry.add_to_hass(hass)
    return (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=entry.entry_id, identifiers={("mobile_app", "test")}, name="Test Phone")
        .id
    )


# ------------------------------------------------------------------ config and options


async def test_flow(hass: HomeAssistant, zha: FakeZha) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["protect_safety"] is True
    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "single_instance_allowed")


async def test_flow_without_zha(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "no_zha")


async def test_options(hass: HomeAssistant, zha: FakeZha) -> None:
    lamp = zha.add("lamp", latest=NEW)
    entry = await setup(hass)
    assert (await statuses(hass))["lamp"] == ("update_available", None)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "blocked_devices": [lamp],
            "protect_safety": True,
            "hide_blocked": False,
            "community_list": False,
            "notifications": {"notify_devices": [], "notify_path": " /lovelace/x "},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["notifications"]["notify_path"] == "/lovelace/x"
    assert (await statuses(hass))["lamp"] == ("blocked", "user")


# ------------------------------------------------------------------ statuses


async def test_statuses_and_entities(hass: HomeAssistant, zha: FakeZha) -> None:
    async_mock_service(hass, "update", "skip")
    zha.add("offered", latest=NEW)
    zha.add("current", latest=OLD)
    zha.add("listed_elsewhere")
    zha.add("nothing_newer", image_type=2)
    zha.add("not_listed", image_type=3)
    zha.add("bricks", image_type=0x2200, maker=0x117C)
    zha.add("alarm", latest=NEW, battery=90, mains=False, alarm=True)
    zha.add("away", state="unavailable")
    entry = await setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert await statuses(hass) == {
        "offered": ("update_available", None),
        "current": ("up_to_date", None),
        "listed_elsewhere": ("other_list", None),
        "nothing_newer": ("nothing_newer", None),
        "not_listed": ("not_listed", None),
        "bricks": ("blocked", "bricks"),
        "alarm": ("blocked", "safety"),
        "away": ("offline", None),
    }
    registry = er.async_get(hass)
    values = {
        item.unique_id.removeprefix(f"{entry.entry_id}_"): hass.states.get(item.entity_id)
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert set(values) == {"updates_available", "blocked", "no_info", "progress", "ready_at", "check"}
    assert (values["updates_available"].state, values["updates_available"].attributes["devices"]) == ("1", ["offered"])
    assert (values["blocked"].state, values["no_info"].state) == ("2", "2")
    assert values["progress"].state == values["ready_at"].state == "unknown"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_without_the_details_of_zha(hass: HomeAssistant, zha: FakeZha) -> None:
    zha.add("lamp", latest=NEW)
    zha.add("other")
    with patch(DETAILS, return_value=None):
        await setup(hass)
        data = await overview(hass)
        assert data["details_read"] is False
        assert await statuses(hass) == {"lamp": ("update_available", None), "other": ("waiting", None)}


async def test_reading_zha(hass: HomeAssistant) -> None:
    """The shape of ZHA's internals in Home Assistant 2026.12."""

    def proxy(mains: bool, **clusters: Any) -> SimpleNamespace:
        endpoint = SimpleNamespace(out_clusters=clusters.get("out", {}), in_clusters=clusters.get("into", {}))
        zigpy_device = SimpleNamespace(endpoints={0: object(), 1: endpoint})
        return SimpleNamespace(device=SimpleNamespace(is_mains_powered=mains, device=zigpy_device))

    def ota(command: Any) -> dict[int, SimpleNamespace]:
        return {0x0019: SimpleNamespace(last_query_cmd=command)}

    command = SimpleNamespace(manufacturer_code=MAKER, image_type=1, current_file_version=0x10, hardware_version=None)
    proxies = {
        "00:01": proxy(False, out=ota(command)),
        "00:02": proxy(True, into=ota(command)),
        "00:03": proxy(True, out=ota(None)),
        "00:04": proxy(True),
        "00:05": SimpleNamespace(device=None),
    }
    helpers = ModuleType("homeassistant.components.zha.helpers")
    helpers.get_zha_gateway_proxy = lambda _hass: SimpleNamespace(device_proxies=proxies)
    package = ModuleType("homeassistant.components.zha")
    package.helpers = helpers
    modules = {"homeassistant.components.zha": package, "homeassistant.components.zha.helpers": helpers}
    with patch.dict(sys.modules, modules):
        assert read_details(hass) == {
            "00:01": Details(mains=False, query=Query(MAKER, 1, 0x10, None)),
            "00:02": Details(mains=True, query=Query(MAKER, 1, 0x10, None)),
            "00:03": Details(mains=True),
            "00:04": Details(mains=True),
        }
        del helpers.get_zha_gateway_proxy
        assert read_details(hass) is None


async def test_without_the_community_list(
    hass: HomeAssistant, zha: FakeZha, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    zha.add("lamp")
    aioclient_mock.clear_requests()
    aioclient_mock.get(COMMUNITY_URL, status=500)
    entry = await setup(hass)
    assert (await statuses(hass))["lamp"] == ("unknown", None)
    assert (await overview(hass))["list"]["error"]
    # It tries again after an hour, not at every update.
    await refresh(hass, entry)
    assert aioclient_mock.call_count == 1
    aioclient_mock.clear_requests()
    aioclient_mock.get(COMMUNITY_URL, json=[{"manufacturerCode": MAKER, "imageType": 1, "fileVersion": 0x20}])
    freezer.tick(timedelta(minutes=61))
    await refresh(hass, entry)
    assert (await statuses(hass))["lamp"] == ("other_list", None)
    assert (await overview(hass))["list"]["error"] is None


async def test_zha_not_ready(hass: HomeAssistant, zha: FakeZha) -> None:
    zha.entry.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


# ------------------------------------------------------------------ messages and blocks


async def test_new_firmware(hass: HomeAssistant, zha: FakeZha) -> None:
    push = async_mock_service(hass, "notify", "mobile_app_test_phone")
    zha.add("known", latest=NEW)
    zha.add("lamp")
    entry = await setup(hass, notifications={"notify_devices": [phone(hass)], "notify_path": "/lovelace/x"})
    events = async_capture_events(hass, f"{DOMAIN}_update_available")
    assert not push  # What was there already gives no message.
    zha.set("lamp", latest=NEW)
    await refresh(hass, entry)
    await refresh(hass, entry)
    assert [event.data["name"] for event in events] == ["lamp"]
    assert len(push) == 1
    assert push[0].data["message"] == f"lamp: {OLD} → {NEW}."
    assert push[0].data["data"]["url"] == "/lovelace/x"
    # Again after a reload: still the same version, so no message.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(push) == 1
    zha.set("lamp", latest=NEWER)
    await refresh(hass, entry)
    assert len(push) == 2


async def test_blocked_is_skipped_and_silent(hass: HomeAssistant, zha: FakeZha) -> None:
    push = async_mock_service(hass, "notify", "mobile_app_test_phone")
    skip = async_mock_service(hass, "update", "skip")
    clear = async_mock_service(hass, "update", "clear_skipped")
    lamp = zha.add("lamp")
    entry = await setup(hass, notifications={"notify_devices": [phone(hass)]})
    await act(hass, "set_blocked", lamp)
    assert entry.options["blocked_devices"] == [lamp]
    zha.set("lamp", latest=NEW)
    await refresh(hass, entry)
    await refresh(hass, entry)
    assert len(skip) == 1 and skip[0].data["entity_id"] in (zha.entities["lamp"], [zha.entities["lamp"]])
    zha.set("lamp", latest=NEW, skipped=NEW)
    await refresh(hass, entry)
    assert (await statuses(hass))["lamp"] == ("blocked", "user")
    await act(hass, "set_blocked", lamp, blocked=False)
    assert len(clear) == 1
    zha.set("lamp", latest=NEW)
    await refresh(hass, entry)
    assert (await statuses(hass))["lamp"] == ("update_available", None)
    assert len(skip) == 1
    assert not push


async def test_blocked_is_left_alone_when_chosen(hass: HomeAssistant, zha: FakeZha) -> None:
    skip = async_mock_service(hass, "update", "skip")
    zha.add("alarm", latest=NEW, alarm=True)
    await setup(hass, hide_blocked=False)
    assert (await statuses(hass))["alarm"] == ("blocked", "safety")
    assert not skip


# ------------------------------------------------------------------ installing


async def test_install_is_refused(hass: HomeAssistant, zha: FakeZha) -> None:
    async_mock_service(hass, "update", "skip")
    install = async_mock_service(hass, "update", "install")
    refused = {
        "blocked": zha.add("alarm", latest=NEW, alarm=True),
        "no_update": zha.add("current", latest=OLD),
        "battery_low": zha.add("remote", latest=NEW, mains=False, battery=20),
        "device_not_found": "nothing",
    }
    await setup(hass)
    for key, device_id in refused.items():
        with pytest.raises(ServiceValidationError) as error:
            await act(hass, "install", device_id)
        assert error.value.translation_key == key
    assert not install


async def test_install(hass: HomeAssistant, zha: FakeZha, freezer) -> None:
    push = async_mock_service(hass, "notify", "mobile_app_test_phone")
    install = async_mock_service(hass, "update", "install")
    lamp = zha.add("lamp", latest=NEW)
    other = zha.add("other", latest=NEW)
    entry = await setup(hass, notifications={"notify_devices": [phone(hass)]})
    events = async_capture_events(hass, f"{DOMAIN}_installed")
    await act(hass, "install", lamp)
    assert len(install) == 1
    assert (await overview(hass))["installs"][0]["phase"] == "starting"
    with pytest.raises(ServiceValidationError) as error:
        await act(hass, "install", other)
    assert error.value.translation_key == "busy"

    zha.set("lamp", latest=NEW, in_progress=True, percentage=0.0)
    await refresh(hass, entry)
    freezer.tick(timedelta(minutes=30))
    zha.set("lamp", latest=NEW, in_progress=True, percentage=50.0)
    await refresh(hass, entry)
    run = (await overview(hass))["installs"][0]
    assert (run["phase"], run["percentage"], run["remaining"]) == ("running", 50.0, 1800)
    assert (await statuses(hass))["lamp"] == ("installing", None)
    progress = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_progress")
    assert hass.states.get(progress).state == "50"

    zha.set("lamp", latest=NEW, in_progress=True, percentage=100.0)
    await refresh(hass, entry)
    zha.set("lamp", latest=NEW)
    await refresh(hass, entry)
    assert (await overview(hass))["installs"][0]["phase"] == "verifying"
    zha.set("lamp", installed=NEW, latest=NEW)
    await refresh(hass, entry)
    data = await overview(hass)
    assert not data["installs"]
    assert (data["history"][0]["ok"], data["history"][0]["to"]) == (True, NEW)
    assert events[0].data["to_version"] == NEW
    assert [call.data["title"] for call in push] == ["Firmware installed"]


async def test_install_that_does_not_start(hass: HomeAssistant, zha: FakeZha) -> None:
    async_mock_service(hass, "update", "install")
    remote = zha.add("remote", latest=NEW, mains=False, battery=80)
    entry = await setup(hass)
    events = async_capture_events(hass, f"{DOMAIN}_failed")
    await act(hass, "install", remote)
    zha.set("remote", latest=NEW, in_progress=True)
    await refresh(hass, entry)
    zha.set("remote", latest=NEW)
    await refresh(hass, entry)
    assert events[0].data["reason"] == "not_started"
    assert (await overview(hass))["history"][0]["ok"] is False


async def test_restart_during_an_update(hass: HomeAssistant, zha: FakeZha, hass_storage: dict[str, Any], freezer) -> None:
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    lamp = zha.add("lamp", latest=NEW)
    entry = MockConfigEntry(domain=DOMAIN)
    key = f"{DOMAIN}.{entry.entry_id}"
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {
            "baseline": True,
            "told": {lamp: 0x20},
            "installs": [
                {
                    "entity_id": zha.entities["lamp"], "device_id": lamp, "name": "lamp", "running": True, "percentage": 40.0,
                    "started": dt_util.utcnow().timestamp() - 600, "from_version": 0x10, "target": 0x20,
                }
            ],
        },
    }
    zha.set("lamp", state="unavailable")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len((await overview(hass))["installs"]) == 1  # ZHA is still starting.
    zha.set("lamp", latest=NEW)
    await refresh(hass, entry)
    data = await overview(hass)
    assert not data["installs"]
    assert data["history"][0]["reason"] == "restart"


async def test_check_now(hass: HomeAssistant, zha: FakeZha, aioclient_mock: AiohttpClientMocker) -> None:
    update = async_mock_service(hass, "homeassistant", "update_entity")
    zha.add("lamp")
    await setup(hass)
    await hass.services.async_call(DOMAIN, "check", {}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert update[0].data["entity_id"] == [zha.entities["lamp"]]
    assert aioclient_mock.call_count == 2


async def test_diagnostics_have_no_names(hass: HomeAssistant, zha: FakeZha) -> None:
    lamp = zha.add("secret_room_lamp", latest=NEW)
    entry = await setup(hass, blocked_devices=[lamp], hide_blocked=False)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["devices"][0]["status"] == "blocked"
    text = repr({**result, "devices": [{**row, "model": None} for row in result["devices"]]})
    assert "secret_room" not in text and lamp not in text and "00:00:00" not in text


async def test_remove(hass: HomeAssistant, zha: FakeZha, hass_storage: dict[str, Any]) -> None:
    zha.add("lamp", latest=NEW)
    entry = await setup(hass)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
