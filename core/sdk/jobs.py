"""Scheduled jobs contract: background work a bot runs on a schedule or on demand.

A module in ``/bot/services/`` may expose ``jobs``: a list of :class:`Job` (or plain
callables, which become on-demand-only jobs named after the function)::

    from core.sdk.jobs import Job

    def build_brief(ctx):            # ctx: JobContext (store, name, trigger)
        ...

    jobs = [Job("daily_brief", build_brief, schedule="daily 07:00")]

Schedules run in the bot's local timezone (setting ``timezone``, an IANA name such as
``America/New_York``; default the container's local time). Two forms:

* ``daily HH:MM`` (24 h), for example ``daily 07:00``
* five-field cron ``min hour day month weekday`` with ``*``, ``a,b``, ``a-b`` and ``*/n``
  (weekday 0-7, 0 and 7 = Sunday), for example ``30 6 * * 1-5``

``off`` (or empty) means on demand only. The admin can change a schedule at run time with
the setting ``jobs.<name>.schedule``; the runner picks it up within a minute. Run one now
with :func:`run_now` (for example from a tool, "brief me"). The same job never overlaps
itself; an error is logged and the app keeps running.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

JOBS_KEY = "jobs"
SETTING_PREFIX = "jobs."
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
_DAILY = re.compile(r"^daily\s+([01]?\d|2[0-3]):([0-5]\d)$")
_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))  # weekday 7 = Sunday, as in cron


@dataclass(frozen=True)
class Job:
    name: str
    func: Callable[..., Any]
    schedule: str | None = None
    description: str = ""

    def __post_init__(self) -> None:
        if not _NAME.match(self.name):
            raise ValueError(f"job name {self.name!r} must match {_NAME.pattern}")
        if self.schedule:
            parse_schedule(self.schedule)


@dataclass
class JobContext:
    store: Any
    name: str
    trigger: str  # "schedule" or "manual"
    extra: dict[str, Any] = field(default_factory=dict)


def _num(text: str) -> int:
    if not text.isdigit():
        raise ValueError(f"{text!r} is not a number")
    return int(text)


def _field(text: str, lo: int, hi: int) -> frozenset[int]:
    out: set[int] = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = _num(s)
            if step < 1:
                raise ValueError("step must be >= 1")
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (_num(x) for x in part.split("-", 1))
        else:
            a = b = _num(part)
        if not (lo <= a <= b <= hi):
            raise ValueError(f"{part!r} out of range {lo}-{hi}")
        out.update(range(a, b + 1, step))
    return frozenset(out)


def parse_schedule(spec: str | None) -> tuple[frozenset[int], ...] | None:
    """Return (minutes, hours, days, months, weekdays) or None for on demand only."""
    text = " ".join((spec or "").strip().lower().split())
    if text in ("", "off", "none", "manual"):
        return None
    m = _DAILY.match(text)
    if m:
        text = f"{int(m.group(2))} {int(m.group(1))} * * *"
    parts = text.split(" ")
    if len(parts) != 5:
        raise ValueError(f"bad schedule {spec!r}: use 'daily HH:MM' or 5-field cron")
    try:
        fields = [_field(p, lo, hi) for p, (lo, hi) in zip(parts, _RANGES, strict=True)]
    except ValueError as exc:
        raise ValueError(f"bad schedule {spec!r}: {exc}") from None
    if 7 in fields[4]:
        fields[4] = frozenset((fields[4] - {7}) | {0})
    return tuple(fields)


def next_run(spec: str | None, after: datetime) -> datetime | None:
    """First minute strictly after ``after`` (same tzinfo) that matches ``spec``.

    Matching is on wall-clock time. Day of month and weekday both restricted means
    both must match (AND, not cron's OR). DST: a wall time skipped by spring-forward
    (02:30 on a spring-forward day) runs at the same instant shifted forward (03:30);
    a wall time that occurs twice at fall-back runs only on its first occurrence.
    """
    parsed = parse_schedule(spec)
    if parsed is None:
        return None
    mins, hours, days, months, wdays = parsed
    t = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = t + timedelta(days=366 * 5)
    while t < limit:
        if t.month not in months or t.day not in days or (t.isoweekday() % 7) not in wdays:
            t = (t + timedelta(days=1)).replace(hour=0, minute=0)
        elif t.hour not in hours:
            t = (t + timedelta(hours=1)).replace(minute=0)
        elif t.minute not in mins:
            t += timedelta(minutes=1)
        else:
            # Compare real instants (same-tzinfo datetimes compare by wall time only).
            # fold=0 is the first of a repeated wall time; a later match on the second
            # pass is not after ``after`` and is skipped. UTC round-trip moves a skipped
            # wall time to the real instant after the gap.
            cand = t.replace(fold=0).astimezone(UTC)
            if cand > after.astimezone(UTC):
                return cand.astimezone(after.tzinfo)
            t += timedelta(minutes=1)
    return None


_RUNNER: Any = None


def set_runner(runner: Any) -> None:
    global _RUNNER
    _RUNNER = runner


def run_now(name: str) -> bool:
    """Start job ``name`` now. False if unknown, already running, or no runner."""
    return bool(_RUNNER is not None and _RUNNER.run_now(name))
