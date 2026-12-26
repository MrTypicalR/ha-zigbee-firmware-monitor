"""What Zigbee Firmware Monitor knows and decides. No Home Assistant in here, so it can be tested on its own.

ZHA shows "unknown" for a device when it finds no firmware it accepts, and does not say why. `judge` gives every
device one status with the reason:

- installing        an update is running
- offline           the device cannot be reached
- blocked           never update this one (you chose so, a safety device, or firmware known to break the device)
- update_available  ZHA offers new firmware
- skipped           ZHA offers new firmware, but you skipped this version in Home Assistant
- up_to_date        ZHA knows the newest firmware and the device runs it
- other_list        newer firmware exists in the community list, but ZHA does not use that list for this brand
- nothing_newer     the community list knows this device, but has nothing newer for it
- not_listed        no public list has firmware for this device
- waiting           the device has not told yet which firmware it needs
- unknown           ZHA has nothing and the community list could not be read, or is switched off
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
import re
from typing import Any

INSTALLING = "installing"
OFFLINE = "offline"
BLOCKED = "blocked"
UPDATE_AVAILABLE = "update_available"
SKIPPED = "skipped"
UP_TO_DATE = "up_to_date"
OTHER_LIST = "other_list"
NOTHING_NEWER = "nothing_newer"
NOT_LISTED = "not_listed"
WAITING = "waiting"
UNKNOWN = "unknown"

STATUSES = (
    INSTALLING,
    UPDATE_AVAILABLE,
    OTHER_LIST,
    SKIPPED,
    BLOCKED,
    OFFLINE,
    WAITING,
    UNKNOWN,
    NOT_LISTED,
    NOTHING_NEWER,
    UP_TO_DATE,
)
# What counts as "no firmware information".
NO_INFO = frozenset({OFFLINE, WAITING, UNKNOWN, NOT_LISTED})

BLOCK_USER = "user"
BLOCK_SAFETY = "safety"
BLOCK_BRICKS = "bricks"

# Firmware that is known to break devices: (manufacturer code, image type). ZHA leaves these out of the lists of
# IKEA itself, but other lists still offer them. https://github.com/zigpy/zigpy/issues/1428
BRICKS = frozenset({(0x117C, 0x2200), (0x117C, 0x2206)})

BATTERY_LOW = "battery_low"
MIN_BATTERY = 40
# How long a device gets to report its new version after the last part was sent.
VERIFY_SECONDS = 45 * 60
START_SECONDS = 5 * 60
# A device that went away during an update; no update takes this long.
GIVE_UP_SECONDS = 12 * 3600
# An estimate only after this much progress; before that it jumps around.
ETA_AFTER_PERCENT = 0.5
ETA_AFTER_SECONDS = 60


# ---------------------------------------------------------------- versions and the community list


def parse_version(value: Any) -> int | None:
    """The version as a number; ZHA writes 0x01000064."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    try:
        return int(text, 16) if text.startswith("0x") else int(text)
    except ValueError:
        return None


def version_text(value: int | None) -> str | None:
    """The version the way ZHA writes it."""
    return None if value is None else f"0x{value:08x}"


def number(value: Any) -> float | None:
    """A finite number, or None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


@dataclass(frozen=True)
class Query:
    """What a device said when it asked for firmware."""

    manufacturer: int
    image_type: int
    version: int | None = None
    hardware: int | None = None


@dataclass(frozen=True)
class Image:
    """One firmware file in the community list."""

    manufacturer: int
    image_type: int
    version: int
    min_current: int | None = None
    max_current: int | None = None
    min_hardware: int | None = None
    max_hardware: int | None = None
    models: tuple[str, ...] = ()
    makers: tuple[str, ...] = ()
    notes: str | None = None


type Index = dict[tuple[int, int], tuple[Image, ...]]


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _texts(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value) if isinstance(value, list) else ()


def parse_index(raw: Any) -> Index:
    """The community list by maker and image type. Entries that make no sense are left out."""
    if not isinstance(raw, list):
        raise ValueError("The firmware list is not a list")
    result: dict[tuple[int, int], list[Image]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        maker, image_type, version = (_int(item.get(key)) for key in ("manufacturerCode", "imageType", "fileVersion"))
        if maker is None or image_type is None or version is None:
            continue
        result.setdefault((maker, image_type), []).append(
            Image(
                manufacturer=maker,
                image_type=image_type,
                version=version,
                min_current=_int(item.get("minFileVersion")),
                max_current=_int(item.get("maxFileVersion")),
                min_hardware=_int(item.get("hardwareVersionMin")),
                max_hardware=_int(item.get("hardwareVersionMax")),
                models=_texts(item.get("modelId")),
                makers=_texts(item.get("manufacturerName")),
                notes=item["releaseNotes"] if isinstance(item.get("releaseNotes"), str) else None,
            )
        )
    if raw and not result:
        raise ValueError("The firmware list has another format than expected")
    return {key: tuple(images) for key, images in result.items()}


# ---------------------------------------------------------------- devices


@dataclass(frozen=True)
class Device:
    """A Zigbee device with firmware, as ZHA and the registries know it."""

    device_id: str
    entity_id: str
    name: str
    area: str | None = None
    maker: str | None = None
    model: str | None = None
    mains: bool | None = None
    battery: float | None = None
    available: bool = True
    installed: int | None = None
    latest: int | None = None
    offered: bool = False
    skipped: bool = False
    in_progress: bool = False
    percentage: float | None = None
    query: Query | None = None
    safety: bool = False
    blocked_by_user: bool = False
    light: bool = False
    release_url: str | None = None
    release_summary: str | None = None


@dataclass(frozen=True)
class Verdict:
    """The status of a device and why."""

    status: str
    reason: str | None = None
    target: int | None = None
    # Newest version in the community list that fits, also when ZHA does not offer it.
    community: int | None = None
    can_install: bool = False
    problem: str | None = None


def matching_images(device: Device, index: Index) -> tuple[Image, ...]:
    """The firmware in the list that is made for this device."""
    query = device.query
    if query is None:
        return ()
    result = []
    for image in index.get((query.manufacturer, query.image_type), ()):
        if image.models and device.model not in image.models:
            continue
        if image.makers and device.maker not in image.makers:
            continue
        if image.min_hardware is not None and (query.hardware is None or query.hardware < image.min_hardware):
            continue
        if image.max_hardware is not None and (query.hardware is None or query.hardware > image.max_hardware):
            continue
        result.append(image)
    return tuple(result)


def next_version(images: Iterable[Image], installed: int | None) -> int | None:
    """The newest version that can be installed from the version the device runs now."""
    if installed is None:
        return None
    fitting = [
        image.version
        for image in images
        if image.version > installed
        and (image.min_current is None or installed >= image.min_current)
        and (image.max_current is None or installed <= image.max_current)
    ]
    return max(fitting, default=None)


def later_versions(device: Device, current: int | None, target: int | None, index: Index | None) -> tuple[int, ...]:
    """Newer firmware that a device with version `current` can only get after `target`: some makers work in steps."""
    images = matching_images(device, index) if index else ()
    if current is None or target is None or target not in {image.version for image in images}:
        return ()
    steps: list[int] = []
    version = target
    while len(steps) < 10:
        newer = next_version(images, version)
        needs = max((image.min_current or 0 for image in images if image.version == newer), default=0)
        # Without a lowest version it could have been installed at once, so it is not a step.
        if newer is None or needs <= current:
            break
        steps.append(newer)
        version = newer
    return tuple(steps)


# ---------------------------------------------------------------- release notes

HUE = 0x100B
IKEA = 0x117C
# Pages of the makers with what changed; checked on 26 December 2026.
HUE_LAMPS = "https://www.philips-hue.com/en-us/support/release-notes/lamps"
HUE_ACCESSORIES = "https://www.philips-hue.com/en-us/support/release-notes/accessories"
IKEA_NOTES = "https://ww8.ikea.com/ikeahomesmart/releasenotes/releasenotes.html"

_URL = re.compile(r"https?://[^\s<>\"')]+")


@dataclass(frozen=True)
class Notes:
    """What is known about what new firmware changes."""

    url: str | None = None
    text: str | None = None
    # What to look for on the page of the maker.
    find: str | None = None


def web_url(value: Any) -> str | None:
    """A web address, or None. Nothing else may end up behind a link."""
    text = value.strip() if isinstance(value, str) else ""
    return text if _URL.fullmatch(text) else None


def notes_for(device: Device, target: int | None, index: Index | None) -> Notes:
    """The release notes: from ZHA, from the community list, or the page of the maker."""
    if target is None:
        return Notes()
    url = web_url(device.release_url)
    text = device.release_summary or ""
    images = matching_images(device, index) if index else ()
    listed = next((image.notes for image in images if image.version == target and image.notes), "")
    if url is None and (found := _URL.search(listed)):
        url = found.group().rstrip(".,;")
    text = " ".join(_URL.sub("", text or listed).split())[:300]
    find = None
    maker = device.query.manufacturer if device.query else None
    if url is None and maker == HUE:
        url = HUE_LAMPS if device.light else HUE_ACCESSORIES
        find = f"100b-{device.query.image_type:x}" if device.query else None
    elif url is None and maker == IKEA:
        url = IKEA_NOTES
    return Notes(url, text or None, find)


def block_reason(device: Device, protect_safety: bool = True) -> str | None:
    """Why this device is never updated, or None."""
    if device.query and (device.query.manufacturer, device.query.image_type) in BRICKS:
        return BLOCK_BRICKS
    if protect_safety and device.safety:
        return BLOCK_SAFETY
    if device.blocked_by_user:
        return BLOCK_USER
    return None


def judge(device: Device, index: Index | None, protect_safety: bool = True) -> Verdict:
    """The status of a device, with the reason."""
    images = matching_images(device, index) if index else ()
    community = next_version(images, device.installed)
    reason = block_reason(device, protect_safety)
    if device.in_progress:
        return Verdict(INSTALLING, target=device.latest, community=community)
    if not device.available:
        return Verdict(OFFLINE, reason=reason, community=community)
    if reason:
        newer = device.latest is not None and (device.installed is None or device.latest > device.installed)
        return Verdict(BLOCKED, reason=reason, target=device.latest if newer else community, community=community)
    if device.offered:
        low = device.battery is not None and device.mains is not True and device.battery < MIN_BATTERY
        return Verdict(
            UPDATE_AVAILABLE,
            target=device.latest,
            community=community,
            can_install=not low,
            problem=BATTERY_LOW if low else None,
        )
    if device.latest is not None:
        return Verdict(SKIPPED if device.skipped else UP_TO_DATE, target=device.latest, community=community)
    if device.query is None:
        return Verdict(WAITING)
    if index is None:
        return Verdict(UNKNOWN)
    if community is not None:
        return Verdict(OTHER_LIST, target=community, community=community)
    return Verdict(NOTHING_NEWER if images else NOT_LISTED)


def sort_key(device: Device, verdict: Verdict) -> tuple[int, str]:
    """What needs you first."""
    return STATUSES.index(verdict.status), device.name.casefold()


# ---------------------------------------------------------------- running installs


@dataclass(frozen=True)
class Install:
    """An update that runs, started here or in Home Assistant itself."""

    entity_id: str
    device_id: str
    name: str
    started: float
    from_version: int | None = None
    target: int | None = None
    mains: bool | None = None
    model: str | None = None
    # Started by the schedule, not by you.
    auto: bool = False
    percentage: float | None = None
    first: tuple[float, float] | None = None
    running: bool = False
    sent_at: float | None = None

    def remaining(self, now: float) -> float | None:
        """Seconds to go, from the speed so far."""
        if self.sent_at is not None or self.first is None or self.percentage is None:
            return None
        since, begin = self.first
        done, seconds = self.percentage - begin, now - since
        if done < ETA_AFTER_PERCENT or seconds < ETA_AFTER_SECONDS:
            return None
        return max(0.0, (100 - self.percentage) * seconds / done)

    @property
    def verifying(self) -> bool:
        """Everything was sent; the device restarts and still has to report its new version."""
        return self.sent_at is not None


@dataclass(frozen=True)
class Result:
    """How an update ended."""

    entity_id: str
    device_id: str
    name: str
    ok: bool
    started: float
    ended: float
    from_version: int | None = None
    to_version: int | None = None
    reason: str | None = None
    percentage: float | None = None
    mains: bool | None = None
    model: str | None = None
    auto: bool = False


# Why an update did not succeed.
FAIL_NOT_STARTED = "not_started"
FAIL_STOPPED = "stopped"
FAIL_NOT_CONFIRMED = "not_confirmed"
FAIL_RESTART = "restart"


def begin(device: Device, now: float, auto: bool = False) -> Install:
    """An update that starts now."""
    return Install(
        entity_id=device.entity_id,
        device_id=device.device_id,
        name=device.name,
        started=now,
        from_version=device.installed,
        target=device.latest,
        mains=device.mains,
        model=device.model,
        auto=auto,
    )


def _result(install: Install, now: float, ok: bool, version: int | None, reason: str | None = None) -> Result:
    return Result(
        entity_id=install.entity_id,
        device_id=install.device_id,
        name=install.name,
        ok=ok,
        started=install.started,
        ended=now,
        from_version=install.from_version,
        to_version=version if ok else install.target,
        reason=reason,
        percentage=install.percentage,
        mains=install.mains,
        model=install.model,
        auto=install.auto,
    )


def _succeeded(install: Install, installed: int | None) -> bool:
    if installed is None:
        return False
    if install.target is not None and installed == install.target:
        return True
    return install.from_version is not None and installed > install.from_version


def follow(install: Install, device: Device, now: float) -> tuple[Install | None, Result | None]:
    """Follow a running update one step. Returns the update while it runs, or how it ended."""
    if device.in_progress:
        percentage = device.percentage if device.percentage is not None else install.percentage
        first = install.first
        if first is None and percentage is not None:
            first = (now, percentage)
        return replace(install, running=True, percentage=percentage, first=first, sent_at=None), None
    if _succeeded(install, device.installed):
        return None, _result(install, now, True, device.installed)
    if install.sent_at is not None:
        if now - install.sent_at > VERIFY_SECONDS:
            return None, _result(install, now, False, None, FAIL_NOT_CONFIRMED)
        return install, None
    if not install.running:
        # Asked for, but ZHA did not begin yet.
        if now - install.started > START_SECONDS:
            return None, _result(install, now, False, None, FAIL_NOT_STARTED)
        return install, None
    if install.percentage is not None and install.percentage >= 99.9:
        return replace(install, sent_at=now), None
    if not device.available and install.percentage and now - install.started < GIVE_UP_SECONDS:
        # The device or ZHA is gone for a moment; the state after that tells how it ended.
        return install, None
    reason = FAIL_STOPPED if install.percentage else FAIL_NOT_STARTED
    return None, _result(install, now, False, None, reason)


def after_restart(install: Install, device: Device | None, now: float) -> tuple[Install | None, Result | None]:
    """Home Assistant restarted while an update ran: ZHA forgot it, so look at the version."""
    if device is not None and device.in_progress:
        return install, None
    if device is not None and _succeeded(install, device.installed):
        return None, _result(install, now, True, device.installed)
    if install.sent_at is not None and now - install.sent_at <= VERIFY_SECONDS:
        return install, None
    return None, _result(install, now, False, None, FAIL_RESTART)


def install_to_dict(install: Install) -> dict[str, Any]:
    """For the store."""
    data = asdict(install)
    data["first"] = list(install.first) if install.first else None
    return data


def install_from_dict(data: Mapping[str, Any]) -> Install | None:
    """From the store."""
    try:
        first = data.get("first")
        return Install(
            entity_id=str(data["entity_id"]),
            device_id=str(data["device_id"]),
            name=str(data["name"]),
            started=float(data["started"]),
            from_version=_int(data.get("from_version")),
            target=_int(data.get("target")),
            mains=data.get("mains"),
            model=data.get("model"),
            auto=bool(data.get("auto")),
            percentage=number(data.get("percentage")),
            first=(float(first[0]), float(first[1])) if first else None,
            running=bool(data.get("running")),
            sent_at=number(data.get("sent_at")),
        )
    except (KeyError, TypeError, ValueError, IndexError):
        return None


# ---------------------------------------------------------------- push messages


def duration_text(seconds: float) -> str:
    """1 h 34 min."""
    minutes = max(1, round(seconds / 60))
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def names_text(names: list[str], most: int = 4) -> str:
    """A, B and 3 more."""
    if len(names) > most:
        return f"{', '.join(names[:most - 1])} and {len(names) - most + 1} more"
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def new_message(found: list[tuple[Device, Verdict]]) -> dict[str, str]:
    """New firmware for one or more devices."""
    if len(found) == 1:
        device, verdict = found[0]
        versions = f"{version_text(device.installed) or '?'} → {version_text(verdict.target) or '?'}"
        return {"title": "New Zigbee firmware", "message": f"{device.name}: {versions}."}
    names = names_text(sorted((device.name for device, _verdict in found), key=str.casefold))
    return {"title": "New Zigbee firmware", "message": f"For {len(found)} devices: {names}."}


def result_message(result: Result, later: tuple[int, ...] = ()) -> dict[str, str]:
    """How an update ended."""
    if result.ok:
        took = duration_text(result.ended - result.started)
        more = f" One more step follows: {version_text(later[0])}." if later else ""
        return {
            "title": "Firmware installed",
            "message": f"{result.name} now runs {version_text(result.to_version)}. It took {took}.{more}",
        }
    if result.reason == FAIL_NOT_CONFIRMED:
        return {
            "title": "Firmware not confirmed",
            "message": f"{result.name} got the new firmware, but has not reported its new version yet.",
        }
    if result.reason == FAIL_RESTART:
        text = "Home Assistant restarted during the update. Start it again."
    elif result.reason == FAIL_STOPPED:
        text = f"the update stopped at {round(result.percentage or 0)}%. Start it again."
    elif result.mains:
        text = "the device did not respond."
    else:
        text = "the device did not respond. Press a button on it right before you start."
    return {"title": "Firmware update failed", "message": f"{result.name}: {text}"}


@dataclass
class Counts:
    """How many devices have which status."""

    total: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    @classmethod
    def of(cls, verdicts: Iterable[Verdict]) -> Counts:
        """Count them."""
        counts = cls()
        for verdict in verdicts:
            counts.total += 1
            counts.by_status[verdict.status] = counts.by_status.get(verdict.status, 0) + 1
        return counts

    def get(self, *statuses: str) -> int:
        """The number of devices with one of these statuses."""
        return sum(self.by_status.get(status, 0) for status in statuses)
