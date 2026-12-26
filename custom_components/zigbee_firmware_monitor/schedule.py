"""When updates are installed by themselves, and which one is next. No Home Assistant in here.

Off by default. Inside the chosen window, one thing at a time:

1. the other updates you chose (integrations, apps, other firmware), once a version is a few days old;
2. a restart of Home Assistant, when you allow it and one of those updates needs it;
3. new firmware for Zigbee devices, as long as it is expected to be ready before the window ends.

That order is on purpose: a restart would stop Zigbee firmware halfway. What fails is tried once a night, and no
longer after three nights.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

from .models import BATTERY_LOW, UPDATE_AVAILABLE, Device, Verdict, names_text

MAX_NIGHTS = 3
# How long an update is expected to take when this model was never updated before.
EXPECT_MAINS = 45 * 60
EXPECT_BATTERY = 150 * 60
# Room for a slower night than the last time.
EXPECT_MARGIN = 1.25
# An update of an integration or app, with the restart after it.
SOFTWARE_ROOM = 20 * 60
# An update that shows no progress for this long after the start did not work.
SOFTWARE_START = 5 * 60
SOFTWARE_AWAY = 45 * 60
SOFTWARE_GIVE_UP = 2 * 3600

PLANNED = "planned"
WAITING = "waiting"
TRIED = "tried"
GAVE_UP = "gave_up"
SLEEPS = "sleeps"
TOO_LONG = "too_long"
CURRENT = "current"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Plan:
    """What you chose in the options."""

    enabled: bool = False
    start: time = time(2)
    end: time = time(6)
    battery: bool = False
    software: tuple[str, ...] = ()
    wait_days: int = 3
    restart: bool = False
    backup: bool = True


def parse_time(value: Any, default: time) -> time:
    """02:00:00, the way Home Assistant keeps a time."""
    try:
        return time.fromisoformat(str(value)).replace(microsecond=0, tzinfo=None)
    except ValueError:
        return default


def window(now: datetime, start: time, end: time) -> tuple[datetime, datetime]:
    """The window that is open now, or else the next one. It can go past midnight."""
    for days in (-1, 0, 1):
        day = now.date() + timedelta(days=days)
        begins = datetime.combine(day, start, now.tzinfo)
        ends = datetime.combine(day + timedelta(days=end <= start), end, now.tzinfo)
        if now < ends:
            return begins, ends
    raise ValueError("No window")  # Cannot happen: tomorrow's window always ends later than now.


def window_length(plan: Plan) -> float:
    """The length of the window in seconds, on a normal day."""
    day = datetime(2000, 1, 2)
    begins = datetime.combine(day, plan.start)
    ends = datetime.combine(day + timedelta(days=plan.end <= plan.start), plan.end)
    return (ends - begins).total_seconds()


# ---------------------------------------------------------------- what is remembered


@dataclass(frozen=True)
class Software:
    """An update entity you chose, other than Zigbee firmware."""

    entity_id: str
    name: str
    installed: str | None = None
    latest: str | None = None
    offered: bool = False
    available: bool = True
    installable: bool = True
    in_progress: bool = False
    backup: bool = False
    # Home Assistant itself and its operating system restart everything, so they go last.
    last: bool = False
    url: str | None = None


@dataclass(frozen=True)
class Job:
    """An update of an integration or app that runs. It is kept over a restart."""

    entity_id: str
    name: str
    started: float
    from_version: str | None = None
    target: str | None = None


@dataclass
class Memory:
    """What happened, kept over a restart."""

    # The window something was installed in, by when it began.
    night: str | None = None
    tried: dict[str, str] = field(default_factory=dict)
    done: list[dict[str, Any]] = field(default_factory=list)
    restarts: int = 0
    restart_error: bool = False
    # Over the nights: [version, how many nights it failed], and [version, since when it is known].
    failed: dict[str, list[Any]] = field(default_factory=dict)
    seen: dict[str, list[Any]] = field(default_factory=dict)
    job: Job | None = None

    def begin_night(self, night: str) -> None:
        """A new window: everything may be tried once again."""
        self.night = night
        self.tried = {}
        self.done = []
        self.restarts = 0
        self.restart_error = False

    def add_result(self, key: str, name: str, version: str | None, ok: bool, zigbee: bool) -> None:
        """How one of the updates ended."""
        self.done.append({"name": name, "ok": ok, "zigbee": zigbee, "version": version})
        if ok:
            self.failed.pop(key, None)
            return
        before = self.failed.get(key)
        nights = before[1] + 1 if before and before[0] == version else 1
        self.failed[key] = [version, nights]

    def gave_up(self, key: str, version: str | None) -> bool:
        """Whether this version failed too often."""
        item = self.failed.get(key)
        return item is not None and item[0] == version and item[1] >= MAX_NIGHTS

    def note_versions(self, items: Iterable[Software], now: float) -> bool:
        """Remember since when each version is known. Returns whether anything is new."""
        changed = False
        for item in items:
            if item.latest is None or not item.available:
                continue
            known = self.seen.get(item.entity_id)
            if known is None or known[0] != item.latest:
                self.seen[item.entity_id] = [item.latest, now]
                changed = True
        return changed

    def to_dict(self) -> dict[str, Any]:
        """For the store."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> Memory:
        """From the store; what makes no sense is left out."""
        if not isinstance(data, Mapping):
            return cls()

        def pairs(key: str) -> dict[str, list[Any]]:
            items = data.get(key)
            if not isinstance(items, Mapping):
                return {}
            return {
                str(name): [item[0], item[1]]
                for name, item in items.items()
                if isinstance(item, list) and len(item) == 2 and isinstance(item[1], (int, float))
            }

        memory = cls(failed=pairs("failed"), seen=pairs("seen"))
        memory.night = str(data["night"]) if data.get("night") else None
        tried = data.get("tried")
        memory.tried = {str(key): str(value) for key, value in tried.items()} if isinstance(tried, Mapping) else {}
        memory.done = [dict(item) for item in data.get("done") or [] if isinstance(item, Mapping) and item.get("name")]
        memory.restarts = int(data.get("restarts") or 0)
        memory.restart_error = bool(data.get("restart_error"))
        job = data.get("job")
        if isinstance(job, Mapping):
            try:
                memory.job = Job(
                    entity_id=str(job["entity_id"]),
                    name=str(job["name"]),
                    started=float(job["started"]),
                    from_version=job.get("from_version"),
                    target=job.get("target"),
                )
            except (KeyError, TypeError, ValueError):
                memory.job = None
        return memory


# ---------------------------------------------------------------- what may be installed


def known_since(item: Software, memory: Memory) -> float | None:
    """Since when this version is known."""
    known = memory.seen.get(item.entity_id)
    return float(known[1]) if known is not None and known[0] == item.latest else None


def ready_at(item: Software, memory: Memory, plan: Plan) -> float | None:
    """When a version is old enough."""
    since = known_since(item, memory)
    return None if since is None else since + plan.wait_days * 86400


def software_state(item: Software, memory: Memory, plan: Plan, now: float) -> str:
    """Whether this update is planned, or why not."""
    if not item.available:
        return UNAVAILABLE
    if not item.offered or not item.installable or item.latest is None:
        return CURRENT
    if memory.gave_up(item.entity_id, item.latest):
        return GAVE_UP
    if memory.tried.get(item.entity_id) == item.latest:
        return TRIED
    ready = ready_at(item, memory, plan)
    return PLANNED if ready is not None and now >= ready else WAITING


def expected_seconds(device: Device, history: Iterable[Mapping[str, Any]]) -> float:
    """How long an update of this device takes, from the last times the same model was updated."""
    times = [
        float(item["ended"]) - float(item["started"])
        for item in history
        if item.get("ok") and item.get("model") == device.model and item.get("ended") and item.get("started")
    ]
    if times and device.model is not None:
        return max(times[-3:]) * EXPECT_MARGIN
    return EXPECT_MAINS if device.mains is True else EXPECT_BATTERY


def zigbee_state(
    device: Device, verdict: Verdict, memory: Memory, plan: Plan, history: Iterable[Mapping[str, Any]]
) -> str | None:
    """Whether the new firmware of a device is planned, or why not. None: there is no new firmware."""
    if verdict.status != UPDATE_AVAILABLE:
        return None
    if verdict.problem == BATTERY_LOW:
        return BATTERY_LOW
    if device.mains is not True and not plan.battery:
        return SLEEPS
    version = str(verdict.target)
    if memory.gave_up(device.device_id, version):
        return GAVE_UP
    if memory.tried.get(device.device_id) == version:
        return TRIED
    if expected_seconds(device, history) > window_length(plan):
        return TOO_LONG
    return PLANNED


def next_software(items: Iterable[Software], memory: Memory, plan: Plan, now: float, ends: float) -> Software | None:
    """The next integration, app or other update."""
    if ends - now < SOFTWARE_ROOM:
        return None
    due = [item for item in items if software_state(item, memory, plan, now) == PLANNED]
    return min(due, key=lambda item: (item.last, item.name.casefold()), default=None)


def next_device(
    devices: Mapping[str, Device],
    verdicts: Mapping[str, Verdict],
    memory: Memory,
    plan: Plan,
    history: list[dict[str, Any]],
    now: float,
    ends: float,
) -> Device | None:
    """The next Zigbee device whose update is ready before the window ends."""
    due = [
        device
        for key, device in devices.items()
        if zigbee_state(device, verdicts[key], memory, plan, history) == PLANNED
        and now + expected_seconds(device, history) <= ends
    ]
    return min(due, key=lambda device: (device.device_id in memory.failed, device.name.casefold()), default=None)


# ---------------------------------------------------------------- following


def follow_job(job: Job, item: Software | None, now: float) -> bool | None:
    """True: installed. False: it did not work. None: it still runs."""
    elapsed = now - job.started
    if item is not None and item.available:
        if not item.in_progress and item.installed is not None:
            if item.installed == job.target or item.installed != job.from_version:
                return True
        if item.in_progress:
            return False if elapsed > SOFTWARE_GIVE_UP else None
        return False if elapsed > SOFTWARE_START else None
    # Home Assistant or the integration is starting again.
    return False if elapsed > SOFTWARE_AWAY else None


def night_message(memory: Memory, restart_needed: bool) -> dict[str, str] | None:
    """One message for the whole night."""
    # A device that took two steps counts once, with how the last step ended.
    last: dict[str, bool] = {}
    for item in memory.done:
        last[str(item["name"])] = bool(item.get("ok"))
    if not last:
        return None
    good = [name for name, ok in last.items() if ok]
    bad = [name for name, ok in last.items() if not ok]
    parts = []
    if good:
        parts.append(f"Installed: {names_text(good, 6)}.")
    if bad:
        parts.append(f"Did not work: {names_text(bad, 6)}.")
    if memory.restart_error:
        parts.append("Home Assistant could not restart: check the configuration.")
    elif restart_needed:
        parts.append("Restart Home Assistant to finish.")
    title = "Updates installed" if good and not bad else "Some updates did not work" if good else "Updates did not work"
    return {"title": title, "message": " ".join(parts)}
