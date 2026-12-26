"""Tests of the decisions, without Home Assistant: python tests/test_models.py. All devices and versions are made up."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components" / "zigbee_firmware_monitor"))

import models as m  # noqa: E402

MAKER, LAMP = 0x1234, 0x0100
BASE = m.Device(
    device_id="d1",
    entity_id="update.lamp",
    name="Lamp",
    maker="Maker",
    model="LAMP-1",
    mains=True,
    installed=0x10,
    query=m.Query(MAKER, LAMP, 0x10, 3),
)


def item(version: int, **extra: object) -> dict[str, object]:
    return {"manufacturerCode": MAKER, "imageType": LAMP, "fileVersion": version, "fileName": "x.ota", **extra}


def index(*items: dict[str, object]) -> m.Index:
    return m.parse_index(list(items))


def status(device: m.Device, entries: m.Index | None = None, **kwargs: bool) -> str:
    return m.judge(device, entries, **kwargs).status


def test_versions() -> None:
    assert m.parse_version("0x01000064") == 0x01000064
    assert m.parse_version("0X0A") == 10
    assert m.parse_version("16") == 16
    assert m.parse_version(7) == 7
    for bad in (None, True, "", "unknown", "0xzz", "1.2.3"):
        assert m.parse_version(bad) is None
    assert m.version_text(0x01000064) == "0x01000064"
    assert m.version_text(None) is None
    assert m.number("85.5") == 85.5
    for bad in (None, True, "unavailable", "nan", "inf"):
        assert m.number(bad) is None


def test_index_leaves_out_nonsense() -> None:
    entries = m.parse_index([item(5), "x", {"fileVersion": 3}, item(True), {**item(6), "manufacturerCode": "4660"}])
    assert [image.version for image in entries[(MAKER, LAMP)]] == [5]
    assert m.parse_index([]) == {}
    for wrong in ({"a": 1}, None, ["x", {"b": 2}]):
        try:
            m.parse_index(wrong)
        except ValueError:
            continue
        raise AssertionError(wrong)


def test_statuses() -> None:
    entries = index(item(0x20))
    offered = replace(BASE, offered=True, latest=0x20)
    assert status(offered, entries) == m.UPDATE_AVAILABLE
    assert m.judge(offered, entries).can_install
    assert status(offered, None) == m.UPDATE_AVAILABLE
    assert status(replace(BASE, latest=0x10), entries) == m.UP_TO_DATE
    assert m.judge(replace(BASE, latest=0x10), entries).community == 0x20
    assert status(replace(BASE, latest=0x20, skipped=True), entries) == m.SKIPPED
    assert status(BASE, entries) == m.OTHER_LIST
    assert m.judge(BASE, entries).target == 0x20
    assert status(BASE, index(item(0x0F))) == m.NOTHING_NEWER
    assert status(BASE, index({**item(0x20), "imageType": 0x0999})) == m.NOT_LISTED
    assert status(BASE, None) == m.UNKNOWN
    assert status(replace(BASE, query=None), entries) == m.WAITING
    assert status(replace(BASE, available=False), entries) == m.OFFLINE
    assert status(replace(offered, in_progress=True), entries) == m.INSTALLING


def test_an_empty_list_is_not_the_same_as_no_list() -> None:
    # An empty list was read: nothing is listed. No list: we do not know.
    assert status(BASE, {}) == m.NOT_LISTED


def test_only_firmware_that_fits() -> None:
    def newest(*items: dict[str, object]) -> int | None:
        return m.judge(BASE, index(*items)).community

    assert newest(item(0x20), item(0x30)) == 0x30
    assert newest(item(0x20), item(0x30, minFileVersion=0x20)) == 0x20
    assert newest(item(0x20, maxFileVersion=0x0F)) is None
    assert newest(item(0x20, maxFileVersion=0x10)) == 0x20
    assert newest(item(0x20, modelId="OTHER")) is None
    assert newest(item(0x20, modelId="LAMP-1")) == 0x20
    assert newest(item(0x20, manufacturerName=["Maker", "Other"])) == 0x20
    assert newest(item(0x20, manufacturerName=["Other"])) is None
    assert newest(item(0x20, hardwareVersionMin=4)) is None
    assert newest(item(0x20, hardwareVersionMin=1, hardwareVersionMax=3)) == 0x20
    assert newest(item(0x20, hardwareVersionMax=2)) is None


def test_blocks() -> None:
    offered = replace(BASE, offered=True, latest=0x20)
    user = m.judge(replace(offered, blocked_by_user=True), None)
    assert (user.status, user.reason, user.can_install) == (m.BLOCKED, m.BLOCK_USER, False)
    alarm = replace(offered, safety=True)
    assert m.judge(alarm, None).reason == m.BLOCK_SAFETY
    assert status(alarm, None, protect_safety=False) == m.UPDATE_AVAILABLE
    for maker, image_type in m.BRICKS:
        bad = replace(offered, query=m.Query(maker, image_type, 0x10, 1))
        verdict = m.judge(bad, None, protect_safety=False)
        assert (verdict.status, verdict.reason, verdict.can_install) == (m.BLOCKED, m.BLOCK_BRICKS, False)
    # Skipped in Home Assistant, but the version it would get is still shown.
    assert m.judge(replace(BASE, blocked_by_user=True, latest=0x20, skipped=True), None).target == 0x20
    assert m.judge(replace(BASE, blocked_by_user=True, latest=0x10), None).target is None
    # A blocked device that is offline is offline first, and one that is being updated shows that.
    assert status(replace(offered, blocked_by_user=True, available=False)) == m.OFFLINE
    assert status(replace(offered, blocked_by_user=True, in_progress=True)) == m.INSTALLING


def test_low_battery() -> None:
    remote = replace(BASE, mains=False, offered=True, latest=0x20, battery=39)
    assert (m.judge(remote, None).can_install, m.judge(remote, None).problem) == (False, "battery_low")
    assert m.judge(replace(remote, battery=40), None).can_install
    assert m.judge(replace(remote, battery=None), None).can_install
    # A backup battery in something on mains does not matter.
    assert m.judge(replace(remote, mains=True, battery=5), None).can_install


def test_order() -> None:
    devices = [replace(BASE, name="b"), replace(BASE, name="A"), replace(BASE, name="z", offered=True, latest=0x20)]
    order = sorted(devices, key=lambda device: m.sort_key(device, m.judge(device, {})))
    assert [device.name for device in order] == ["z", "A", "b"]
    assert len(set(m.STATUSES)) == len(m.STATUSES) == 11


def walk(steps: list[tuple[float, dict[str, object]]], device: m.Device | None = None) -> m.Install | m.Result:
    """Follow an update that starts at 0 through the states of its entity."""
    device = device or replace(BASE, mains=False, offered=True, latest=0x20)
    install: m.Install | None = m.begin(device, 0)
    for now, change in steps:
        assert install is not None
        install, result = m.follow(install, replace(device, **change), now)
        if result is not None:
            return result
    assert install is not None
    return install


BUSY = {"in_progress": True}


def test_install_that_works() -> None:
    result = walk(
        [
            (5, {}),
            (10, {**BUSY, "percentage": 0.0}),
            (3000, {**BUSY, "percentage": 50.0}),
            (5600, {**BUSY, "percentage": 100.0}),
            (5610, {"percentage": None}),
            (5900, {"available": False}),
            (6000, {"installed": 0x20, "latest": 0x20, "offered": False}),
        ]
    )
    assert isinstance(result, m.Result)
    assert result.ok and result.to_version == 0x20 and result.from_version == 0x10 and result.ended == 6000


def test_version_straight_away() -> None:
    result = walk([(10, {**BUSY, "percentage": 80.0}), (60, {"installed": 0x20, "offered": False})])
    assert isinstance(result, m.Result) and result.ok


def test_install_that_fails() -> None:
    def reason(*steps: tuple[float, dict[str, object]]) -> str | None:
        result = walk(list(steps))
        assert isinstance(result, m.Result) and not result.ok
        assert result.to_version == 0x20
        return result.reason

    assert reason((10, {**BUSY, "percentage": None}), (40, {})) == m.FAIL_NOT_STARTED
    assert reason((10, {**BUSY, "percentage": 0.0}), (40, {})) == m.FAIL_NOT_STARTED
    assert reason((10, {**BUSY, "percentage": 42.0}), (40, {})) == m.FAIL_STOPPED
    assert reason((m.START_SECONDS + 1, {})) == m.FAIL_NOT_STARTED
    sent = ((10, {**BUSY, "percentage": 100.0}), (20, {}))
    assert reason(*sent, (20 + m.VERIFY_SECONDS + 1, {})) == m.FAIL_NOT_CONFIRMED


def test_install_that_waits() -> None:
    assert isinstance(walk([(m.START_SECONDS - 1, {})]), m.Install)
    verifying = walk([(10, {**BUSY, "percentage": 100.0}), (20, {})])
    assert isinstance(verifying, m.Install) and verifying.verifying and verifying.remaining(100) is None
    # Gone for a moment halfway: not failed yet.
    away = walk([(10, {**BUSY, "percentage": 30.0}), (20, {"available": False})])
    assert isinstance(away, m.Install) and not away.verifying
    gone = walk([(10, {**BUSY, "percentage": 30.0}), (m.GIVE_UP_SECONDS + 1, {"available": False})])
    assert isinstance(gone, m.Result) and gone.reason == m.FAIL_STOPPED


def test_remaining_time() -> None:
    install = walk([(100, {**BUSY, "percentage": 0.0}), (130, {**BUSY, "percentage": 5.0})])
    assert isinstance(install, m.Install)
    assert install.remaining(130) is None  # Too early to tell.
    later = walk([(100, {**BUSY, "percentage": 0.0}), (700, {**BUSY, "percentage": 10.0})])
    assert isinstance(later, m.Install)
    assert later.remaining(700) == 5400
    # First seen halfway, for example after the integration was added.
    half = walk([(0, {**BUSY, "percentage": 50.0}), (600, {**BUSY, "percentage": 60.0})])
    assert isinstance(half, m.Install)
    assert half.remaining(600) == 2400


def test_after_a_restart() -> None:
    device = replace(BASE, mains=False, offered=True, latest=0x20)
    install = replace(m.begin(device, 0), running=True, percentage=40.0, first=(10.0, 0.0))
    _left, result = m.after_restart(install, device, 500)
    assert result is not None and result.reason == m.FAIL_RESTART
    _left, result = m.after_restart(install, replace(device, installed=0x20), 500)
    assert result is not None and result.ok
    left, result = m.after_restart(replace(install, sent_at=400.0), device, 500)
    assert left is not None and result is None
    left, result = m.after_restart(install, replace(device, in_progress=True), 500)
    assert left is not None and result is None
    _left, result = m.after_restart(install, None, 500)
    assert result is not None and not result.ok


def test_store() -> None:
    install = replace(m.begin(BASE, 12.5), running=True, percentage=40.0, first=(13.0, 0.0), sent_at=99.0)
    assert m.install_from_dict(m.install_to_dict(install)) == install
    assert m.install_from_dict(m.install_to_dict(m.begin(BASE, 1, auto=True))) == m.begin(BASE, 1, auto=True)
    good = m.install_to_dict(install)
    for bad in ({}, {"entity_id": "x"}, {**good, "first": [1]}, {**good, "started": "x"}):
        assert m.install_from_dict(bad) is None


def test_messages() -> None:
    one = (BASE, m.Verdict(m.UPDATE_AVAILABLE, target=0x20))
    assert m.new_message([one])["message"] == "Lamp: 0x00000010 → 0x00000020."
    many = [(replace(BASE, name=name), one[1]) for name in "edcba"]
    assert m.new_message(many)["message"] == "For 5 devices: a, b, c and 2 more."
    assert m.new_message(many[:2])["message"] == "For 2 devices: d and e."
    ok = m.Result("u", "d", "Lamp", True, 0, 5640, 0x10, 0x20)
    assert m.result_message(ok)["message"] == "Lamp now runs 0x00000020. It took 1 h 34 min."
    assert m.result_message(ok, (0x30, 0x40))["message"].endswith("1 h 34 min. One more step follows: 0x00000030.")
    bad = replace(ok, ok=False, reason=m.FAIL_NOT_STARTED)
    assert "Press a button" in m.result_message(replace(bad, mains=False))["message"]
    assert "Press a button" not in m.result_message(replace(bad, mains=True))["message"]
    assert "42%" in m.result_message(replace(bad, reason=m.FAIL_STOPPED, percentage=42.3))["message"]
    assert "restarted" in m.result_message(replace(bad, reason=m.FAIL_RESTART))["message"]
    assert m.result_message(replace(bad, reason=m.FAIL_NOT_CONFIRMED))["title"] == "Firmware not confirmed"
    assert m.duration_text(5) == "1 min" and m.duration_text(3600) == "1 h"


def test_steps() -> None:
    entries = index(
        item(0x20, minFileVersion=0x08, maxFileVersion=0x1F), item(0x30, minFileVersion=0x20), item(0x40, minFileVersion=0x30)
    )
    assert m.judge(BASE, entries).community == 0x20
    assert m.later_versions(BASE, 0x10, 0x20, entries) == (0x30, 0x40)
    assert m.later_versions(BASE, 0x20, 0x30, entries) == (0x40,)
    assert m.later_versions(BASE, 0x30, 0x40, entries) == ()
    # Newer firmware without a lowest version is not a step: ZHA could have offered it at once.
    assert m.later_versions(BASE, 0x10, 0x20, index(item(0x20), item(0x30))) == ()
    # What ZHA offers is not in the list, so the list says nothing about what comes next.
    assert m.later_versions(BASE, 0x10, 0x21, entries) == ()
    assert m.later_versions(BASE, None, 0x20, entries) == m.later_versions(BASE, 0x10, None, entries) == ()
    assert m.later_versions(BASE, 0x10, 0x20, None) == ()


def test_release_notes() -> None:
    listed = index(item(0x20, releaseNotes="Better colours. https://example.org/a?b=1, and more"))
    assert m.notes_for(BASE, 0x20, listed) == m.Notes("https://example.org/a?b=1", "Better colours. and more")
    assert m.notes_for(BASE, 0x20, index(item(0x20, releaseNotes=5))) == m.Notes()
    assert m.notes_for(BASE, 0x30, listed) == m.notes_for(BASE, None, listed) == m.Notes()
    own = replace(BASE, release_url="https://example.org/own", release_summary="Version: 43.0")
    assert m.notes_for(own, 0x20, listed) == m.Notes("https://example.org/own", "Version: 43.0")
    for bad in ("javascript:alert(1)", "https://x y", "https://x\"onclick=", "", None, 5):
        assert m.notes_for(replace(BASE, release_url=bad), 0x20, None) == m.Notes()
    hue = replace(BASE, query=m.Query(m.HUE, 0x114), light=True)
    assert m.notes_for(hue, 0x20, None) == m.Notes(m.HUE_LAMPS, None, "100b-114")
    assert m.notes_for(replace(hue, light=False), 0x20, None).url == m.HUE_ACCESSORIES
    assert m.notes_for(replace(BASE, query=m.Query(m.IKEA, 1)), 0x20, None) == m.Notes(m.IKEA_NOTES)


def test_counts() -> None:
    counts = m.Counts.of([m.Verdict(m.BLOCKED), m.Verdict(m.BLOCKED), m.Verdict(m.WAITING)])
    assert (counts.total, counts.get(m.BLOCKED), counts.get(*m.NO_INFO), counts.get(m.UP_TO_DATE)) == (3, 2, 1, 0)


if __name__ == "__main__":
    tests = [value for key, value in list(globals().items()) if key.startswith("test_")]
    for test in tests:
        test()
    print(f"{len(tests)} tests passed")
