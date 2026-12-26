"""Tests of the schedule, without Home Assistant: python tests/test_schedule.py. Everything in here is made up."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
import sys
from types import ModuleType
from zoneinfo import ZoneInfo

# The two plain modules, without the rest of the integration (that needs Home Assistant).
package = ModuleType("plain_firmware_monitor")
package.__path__ = [str(Path(__file__).parents[1] / "custom_components" / "zigbee_firmware_monitor")]
sys.modules["plain_firmware_monitor"] = package

from plain_firmware_monitor import models as m, schedule as s  # noqa: E402

UTC = timezone.utc
DAY = 86400
PLAN = s.Plan(enabled=True, software=("update.a",), wait_days=3)
APP = s.Software("update.a", "App", "1.0", "1.1", offered=True)
LAMP = m.Device("d1", "update.lamp", "Lamp", model="LAMP-1", mains=True, installed=0x10, latest=0x20, offered=True)
OFFER = m.Verdict(m.UPDATE_AVAILABLE, target=0x20, can_install=True)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def test_window() -> None:
    night = (time(2), time(6))
    assert s.window(at("2030-01-10 01:59"), *night) == (at("2030-01-10 02:00"), at("2030-01-10 06:00"))
    assert s.window(at("2030-01-10 02:00"), *night)[0] == at("2030-01-10 02:00")
    assert s.window(at("2030-01-10 05:59"), *night)[1] == at("2030-01-10 06:00")
    assert s.window(at("2030-01-10 06:00"), *night)[0] == at("2030-01-11 02:00")
    late = (time(23), time(5))
    for moment in ("2030-01-10 23:30", "2030-01-11 04:59", "2030-01-10 12:00"):
        assert s.window(at(moment), *late) == (at("2030-01-10 23:00"), at("2030-01-11 05:00"))
    assert s.window(at("2030-01-11 05:00"), *late)[0] == at("2030-01-11 23:00")
    assert s.window_length(s.Plan()) == 4 * 3600
    assert s.window_length(s.Plan(start=time(23), end=time(5))) == 6 * 3600


def test_window_when_the_clock_changes() -> None:
    zone = ZoneInfo("Europe/Amsterdam") if sys.platform != "win32" else None
    if zone is None:
        return  # Windows has no time zone data of its own; the tests on GitHub do this one.
    begins, ends = s.window(datetime(2030, 3, 31, 1, 0, tzinfo=zone), time(1), time(6))
    assert ends.timestamp() - begins.timestamp() == 4 * 3600
    begins, ends = s.window(datetime(2030, 10, 27, 1, 0, tzinfo=zone), time(1), time(6))
    assert ends.timestamp() - begins.timestamp() == 6 * 3600


def test_times() -> None:
    assert s.parse_time("02:30:00", time(1)) == time(2, 30)
    assert s.parse_time("23:15", time(1)) == time(23, 15)
    for bad in (None, "", "25:00", "x", 5):
        assert s.parse_time(bad, time(1)) == time(1)


def test_software_waits_some_days() -> None:
    memory = s.Memory()
    assert s.software_state(APP, memory, PLAN, 0) == s.WAITING  # Not seen before.
    assert memory.note_versions([APP], 1000) and not memory.note_versions([APP], 2000)
    assert s.ready_at(APP, memory, PLAN) == 1000 + 3 * DAY
    assert s.software_state(APP, memory, PLAN, 999 + 3 * DAY) == s.WAITING
    assert s.software_state(APP, memory, PLAN, 1000 + 3 * DAY) == s.PLANNED
    # A newer version starts the days again.
    newer = replace(APP, latest="1.2")
    assert memory.note_versions([newer], 5000)
    assert s.software_state(newer, memory, PLAN, 1000 + 3 * DAY) == s.WAITING
    assert s.software_state(newer, memory, replace(PLAN, wait_days=0), 5000) == s.PLANNED
    # An entity that is away keeps what was known.
    assert not memory.note_versions([replace(newer, available=False, latest=None)], 9000)
    assert memory.seen["update.a"] == ["1.2", 5000]


def test_software_that_is_never_done() -> None:
    memory = s.Memory(seen={"update.a": ["1.1", 0]})
    for item, state in (
        (replace(APP, offered=False), s.CURRENT),  # Skipped, or nothing new.
        (replace(APP, installable=False), s.CURRENT),
        (replace(APP, available=False), s.UNAVAILABLE),
    ):
        assert s.software_state(item, memory, PLAN, 9 * DAY) == state
        assert s.next_software([item], memory, PLAN, 9 * DAY, 10 * DAY) is None


def test_software_order_and_room() -> None:
    core = replace(APP, entity_id="update.core", name="A core", last=True)
    other = replace(APP, entity_id="update.b", name="b app")
    memory = s.Memory()
    memory.note_versions([core, APP, other], 0)
    now = 4 * DAY
    order = []
    while (item := s.next_software([core, other, APP], memory, PLAN, now, now + 3600)) is not None:
        order.append(item.entity_id)
        memory.tried[item.entity_id] = item.latest
    assert order == ["update.a", "update.b", "update.core"]
    memory.begin_night("next")
    assert s.next_software([APP], memory, PLAN, now, now + 1200) == APP
    assert s.next_software([APP], memory, PLAN, now, now + 1199) is None


def test_three_nights() -> None:
    memory = s.Memory(seen={"update.a": ["1.1", 0]})
    for night in range(s.MAX_NIGHTS):
        memory.begin_night(str(night))
        assert s.software_state(APP, memory, PLAN, 9 * DAY) == s.PLANNED
        memory.tried["update.a"] = "1.1"
        assert s.software_state(APP, memory, PLAN, 9 * DAY) == s.TRIED
        memory.add_result("update.a", "App", "1.1", False, zigbee=False)
    memory.begin_night("last")
    assert s.software_state(APP, memory, PLAN, 9 * DAY) == s.GAVE_UP
    # The next version gets new chances.
    memory.seen["update.a"] = ["1.2", 0]
    assert s.software_state(replace(APP, latest="1.2"), memory, PLAN, 9 * DAY) == s.PLANNED
    memory.add_result("update.a", "App", "1.2", False, zigbee=False)
    assert memory.failed["update.a"] == ["1.2", 1]
    memory.add_result("update.a", "App", "1.2", True, zigbee=False)
    assert "update.a" not in memory.failed


def test_expected_time() -> None:
    assert s.expected_seconds(LAMP, []) == s.EXPECT_MAINS
    assert s.expected_seconds(replace(LAMP, mains=None), []) == s.EXPECT_BATTERY
    past = [
        {"ok": True, "model": "LAMP-1", "started": 100, "ended": 900},
        {"ok": False, "model": "LAMP-1", "started": 100, "ended": 90000},
        {"ok": True, "model": "OTHER", "started": 100, "ended": 90000},
        {"ok": True, "started": 100, "ended": 90000},
    ]
    assert s.expected_seconds(LAMP, past) == 800 * s.EXPECT_MARGIN
    assert s.expected_seconds(replace(LAMP, model=None), past) == s.EXPECT_MAINS


def zigbee(device: m.Device = LAMP, verdict: m.Verdict = OFFER, plan: s.Plan = PLAN, **memory: object) -> str | None:
    return s.zigbee_state(device, verdict, s.Memory(**memory), plan, [])


def test_zigbee_states() -> None:
    assert zigbee() == s.PLANNED
    for status in set(m.STATUSES) - {m.UPDATE_AVAILABLE}:
        assert zigbee(verdict=m.Verdict(status, target=0x20)) is None  # Blocked, skipped, offline and so on.
    remote = replace(LAMP, mains=False, battery=80)
    assert zigbee(remote) == zigbee(replace(LAMP, mains=None)) == s.SLEEPS
    assert zigbee(remote, plan=replace(PLAN, battery=True)) == s.PLANNED
    low = m.Verdict(m.UPDATE_AVAILABLE, target=0x20, problem=m.BATTERY_LOW)
    assert zigbee(remote, low, replace(PLAN, battery=True)) == m.BATTERY_LOW
    assert zigbee(tried={"d1": str(0x20)}) == s.TRIED
    assert zigbee(tried={"d1": str(0x18)}) == s.PLANNED  # The next step of the same device, in the same night.
    assert zigbee(failed={"d1": [str(0x20), 3]}) == s.GAVE_UP
    assert zigbee(plan=replace(PLAN, end=time(2, 30))) == s.TOO_LONG


def test_next_device() -> None:
    devices = {key: replace(LAMP, device_id=key, name=name) for key, name in (("d1", "b"), ("d2", "A"), ("d3", "c"))}
    verdicts = dict.fromkeys(devices, OFFER) | {"d3": m.Verdict(m.BLOCKED, reason=m.BLOCK_USER, target=0x20)}

    def pick(memory: s.Memory, room: float = 3600) -> str | None:
        device = s.next_device(devices, verdicts, memory, PLAN, [], 0, room)
        return device.device_id if device else None

    assert pick(s.Memory()) == "d2"
    assert pick(s.Memory(failed={"d2": [str(0x20), 1]})) == "d1"  # What failed before goes last.
    assert pick(s.Memory(tried={"d1": str(0x20), "d2": str(0x20)})) is None
    assert pick(s.Memory(), s.EXPECT_MAINS) == "d2" and pick(s.Memory(), s.EXPECT_MAINS - 1) is None


def test_follow_job() -> None:
    job = s.Job("update.a", "App", 0, "1.0", "1.1")
    busy = replace(APP, in_progress=True)
    assert s.follow_job(job, APP, 60) is None
    assert s.follow_job(job, APP, 301) is False
    assert s.follow_job(job, busy, 3600) is None
    assert s.follow_job(job, busy, 7201) is False
    assert s.follow_job(job, replace(APP, installed="1.1", offered=False), 60) is True
    assert s.follow_job(job, replace(APP, installed="1.2"), 60) is True
    assert s.follow_job(job, replace(busy, installed="1.1"), 60) is None
    away = replace(APP, available=False, installed=None)
    assert s.follow_job(job, away, 1200) is s.follow_job(job, None, 1200) is None
    assert s.follow_job(job, away, 2701) is False


def test_memory_store() -> None:
    memory = s.Memory(seen={"update.a": ["1.1", 5.0]}, failed={"d1": ["32", 2]}, job=s.Job("update.a", "App", 1.0, "1.0", "1.1"))
    memory.begin_night("2030-01-10T02:00:00+00:00")
    memory.tried["d1"] = "32"
    memory.restarts = 1
    memory.add_result("d2", "Lamp", "32", True, zigbee=True)
    assert s.Memory.from_dict(memory.to_dict()) == memory
    for bad in (None, [], "x", {}, {"seen": [1], "failed": {"a": 1, "b": ["x", "y"]}, "job": {"name": "x"}, "tried": 5, "done": [1]}):
        assert s.Memory.from_dict(bad) == s.Memory()


def test_message() -> None:
    memory = s.Memory()
    assert s.night_message(memory, True) is None
    memory.add_result("d1", "Lamp", "32", True, zigbee=True)
    memory.add_result("d1", "Lamp", "48", True, zigbee=True)
    assert s.night_message(memory, False) == {"title": "Updates installed", "message": "Installed: Lamp."}
    memory.add_result("update.a", "App", "1.1", False, zigbee=False)
    message = s.night_message(memory, True)
    assert message["title"] == "Some updates did not work"
    assert message["message"] == "Installed: Lamp. Did not work: App. Restart Home Assistant to finish."
    memory.restart_error = True
    assert "check the configuration" in s.night_message(memory, True)["message"]


def test_whole_nights() -> None:
    """Ten lamps that take two steps of fifteen minutes each: never two at once, never past the end."""
    devices = {f"d{i}": replace(LAMP, device_id=f"d{i}", name=f"Lamp {i}") for i in range(10)}
    versions = dict.fromkeys(devices, 0x10)
    history: list[dict[str, object]] = []
    memory = s.Memory()
    now, nights, ends = at("2030-01-10 12:00"), [], None
    while min(versions.values()) < 0x30 and len(nights) < 9:
        begins, closes = s.window(now, PLAN.start, PLAN.end)
        if begins > now:
            now = begins
        if memory.night != begins.isoformat():
            memory.begin_night(begins.isoformat())
            nights.append(0)
        verdicts = {
            key: m.Verdict(m.UPDATE_AVAILABLE, target=0x20 if version == 0x10 else 0x30, can_install=True)
            if version < 0x30
            else m.Verdict(m.UP_TO_DATE)
            for key, version in versions.items()
        }
        device = s.next_device(devices, verdicts, memory, PLAN, history, now.timestamp(), closes.timestamp())
        if device is None:
            now = closes
            continue
        target = verdicts[device.device_id].target
        memory.tried[device.device_id] = str(target)
        ends = now + timedelta(minutes=15)
        assert ends <= closes
        history.append({"ok": True, "model": "LAMP-1", "started": now.timestamp(), "ended": ends.timestamp()})
        memory.add_result(device.device_id, device.name, str(target), True, zigbee=True)
        versions[device.device_id] = target
        nights[-1] += 1
        now = ends + timedelta(minutes=1)
    assert set(versions.values()) == {0x30}
    assert sum(nights) == 20 and len(nights) == 2


if __name__ == "__main__":
    tests = [value for key, value in list(globals().items()) if key.startswith("test_")]
    for test in tests:
        test()
    print(f"{len(tests)} tests passed")
