"""Scheduled jobs: schedule parsing, runner (no overlap, errors, settings, shutdown), loader."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from core.config import ManifestError
from core.jobs import JobRunner, as_jobs
from core.plugins import load_bot
from core.sdk import jobs as sdk_jobs
from core.sdk.jobs import Job, next_run, parse_schedule
from tests.conftest import SAMPLE_BOT

NY = ZoneInfo("America/New_York")


class FakeStore:
    def __init__(self, **settings: str) -> None:
        self.settings = dict(settings)

    def get_setting(self, key: str) -> str | None:
        return self.settings.get(key)

    def set_setting(self, key: str, value: str) -> None:
        self.settings[key] = value


def test_parse_and_next_run() -> None:
    assert parse_schedule("off") is None and parse_schedule(None) is None
    t = datetime(2026, 11, 2, 6, 59, 30, tzinfo=NY)
    assert next_run("daily 07:00", t) == datetime(2026, 11, 2, 7, 0, tzinfo=NY)
    assert next_run("daily 7:00", t.replace(hour=7)) == datetime(2026, 11, 3, 7, 0, tzinfo=NY)
    # Weekdays only: Sat 11/7 -> Mon 11/9.
    sat = datetime(2026, 11, 7, 8, 0, tzinfo=NY)
    assert next_run("30 6 * * 1-5", sat) == datetime(2026, 11, 9, 6, 30, tzinfo=NY)
    assert next_run("*/15 * * * *", t) == datetime(2026, 11, 2, 7, 0, tzinfo=NY)
    for bad in ("daily 25:00", "61 * * * *", "* * *", "*/0 * * * *", "nope"):
        with pytest.raises(ValueError):
            parse_schedule(bad)
    with pytest.raises(ValueError):
        Job("Bad-Name", lambda: None)
    assert as_jobs([test_parse_and_next_run])[0].schedule is None


def _runner(store: FakeStore, jobs: list[Job], clock: list[datetime]) -> JobRunner:
    return JobRunner(store, jobs, now=lambda tz: clock[0].astimezone(tz))


def test_schedule_fires_once_and_setting_override() -> None:
    calls: list[str] = []
    clock = [datetime(2026, 11, 2, 6, 58, tzinfo=NY)]
    store = FakeStore(timezone="America/New_York")
    runner = _runner(
        store, [Job("brief", lambda ctx: calls.append(ctx.trigger), "daily 07:00")], clock
    )

    async def go() -> None:
        await runner.start()
        assert runner.tick() == []  # first tick only plans
        clock[0] = datetime(2026, 11, 2, 7, 0, 5, tzinfo=NY)
        assert runner.tick() == ["brief"]
        await asyncio.sleep(0.05)
        assert runner.tick() == []  # not again the same day
        runner.set_schedule("brief", "daily 07:30")
        assert runner.tick() == []  # re-planned
        clock[0] = datetime(2026, 11, 2, 7, 30, tzinfo=NY)
        assert runner.tick() == ["brief"]
        await asyncio.sleep(0.05)
        with pytest.raises(ValueError):
            runner.set_schedule("brief", "bogus")
        await runner.stop()

    asyncio.run(go())
    assert calls == ["schedule", "schedule"]
    assert store.settings["jobs.brief.last_status"] == "ok"
    assert runner.status()[0]["schedule"] == "daily 07:30"


def test_run_now_no_overlap_errors_logged(caplog: pytest.LogCaptureFixture) -> None:
    gate = threading.Event()
    runs: list[int] = []

    def slow() -> None:
        runs.append(1)
        gate.wait(2)

    def boom(ctx: object) -> None:
        raise RuntimeError("bad")

    store = FakeStore()
    runner = JobRunner(store, [Job("slow", slow), Job("boom", boom, "* * * * *")])

    async def go() -> None:
        assert sdk_jobs.run_now("slow") is False  # no runner yet
        await runner.start()
        assert sdk_jobs.run_now("slow") is True
        assert runner.run_now("slow") is False  # still running: no overlap
        assert runner.run_now("missing") is False
        assert runner.run_now("boom") is True
        await asyncio.sleep(0.1)
        gate.set()
        await asyncio.sleep(0.1)
        assert runner.run_now("slow") is True  # finished, may run again
        await asyncio.sleep(0.1)
        await runner.stop()
        assert sdk_jobs.run_now("slow") is False

    with caplog.at_level(logging.INFO, logger="gvs.jobs"):
        asyncio.run(go())
    assert len(runs) == 2
    assert store.settings["jobs.boom.last_status"] == "error: RuntimeError"
    assert "job boom failed" in caplog.text


def test_run_now_from_thread_and_clean_shutdown() -> None:
    started = asyncio.Event()

    async def forever(ctx: object) -> None:
        started.set()
        await asyncio.sleep(3600)

    store = FakeStore(timezone="Not/AZone")
    runner = JobRunner(store, [Job("forever", forever)])

    async def go() -> None:
        await runner.start()
        ok = await asyncio.to_thread(runner.run_now, "forever")
        assert ok is True
        await asyncio.wait_for(started.wait(), 1)
        await runner.stop(grace_s=0.05)
        assert not runner.is_running("forever")

    asyncio.run(go())
    assert store.settings["jobs.forever.last_status"] == "cancelled"
    assert runner.timezone() is not None  # bad tz falls back to local


def _bot_with_services(tmp_path: Path, body: str) -> Path:
    import shutil

    bot = tmp_path / "bot"
    shutil.copytree(SAMPLE_BOT, bot)
    (bot / "bot.yaml").write_text((bot / "bot.yaml").read_text() + "services: services/\n")
    (bot / "services").mkdir()
    (bot / "services" / "brief.py").write_text(body)
    return bot


def test_loader_collects_jobs(tmp_path: Path) -> None:
    from core.config import load_settings

    version = load_settings().version
    bot = _bot_with_services(
        tmp_path,
        "from core.sdk.jobs import Job\n"
        "def build(ctx):\n    pass\n"
        "def adhoc():\n    pass\n"
        "jobs = [Job('daily_brief', build, schedule='daily 07:00'), adhoc]\n",
    )
    loaded = load_bot(bot, version)
    assert [(j.name, j.schedule) for j in loaded["jobs"]] == [
        ("daily_brief", "daily 07:00"),
        ("adhoc", None),
    ]
    bad = _bot_with_services(
        tmp_path / "b",
        "from core.sdk.jobs import Job\njobs = [Job('x', print, schedule='daily 99:00')]\n",
    )
    with pytest.raises((ManifestError, ValueError)):
        load_bot(bad, version)


def test_app_runs_jobs_in_lifespan(tmp_path: Path) -> None:
    from tests.conftest import app_client

    bot = _bot_with_services(
        tmp_path,
        "from core.sdk.jobs import Job\n"
        "def hit(ctx):\n    ctx.store.set_setting('hit', ctx.trigger)\n"
        "jobs = [Job('hit', hit)]\n",
    )
    client = app_client(bot, tmp_path / "data")
    with client:
        assert sdk_jobs.run_now("hit") is True
        for _ in range(50):
            if client.app.state.store.get_setting("hit"):
                break
            threading.Event().wait(0.02)
    assert client.app.state.store.get_setting("hit") == "manual"
    assert sdk_jobs.run_now("hit") is False  # runner stopped with the app


def test_thread_job_transaction_isolated_from_app_writes(tmp_path: Path) -> None:
    """A thread job's open transaction is never committed by a concurrent app write."""
    from core.store import BotStore

    store = BotStore(tmp_path)
    inserted = threading.Event()

    def job(ctx: sdk_jobs.JobContext) -> None:
        cx = ctx.store.cx
        cx.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('job_half', '1')")
        inserted.set()
        threading.Event().wait(0.4)  # app writes now, while this transaction is open
        cx.rollback()  # the job abandons its transaction

    runner = JobRunner(store, [Job("txn", job)])

    async def go() -> None:
        await runner.start()
        assert runner.run_now("txn")
        assert await asyncio.to_thread(inserted.wait, 3)
        await asyncio.to_thread(store.set_setting, "app_write", "1")
        await asyncio.sleep(0.6)
        await runner.stop()

    asyncio.run(go())
    assert store.get_setting("app_write") == "1"
    assert store.get_setting("job_half") is None  # not committed by the app's write
    assert store.get_setting("jobs.txn.last_status") == "ok"
    store.close()


def _fires(spec: str, start: datetime, end: datetime) -> list[datetime]:
    """Drive next_run like JobRunner.tick, with a real clock stepping 20 s in UTC."""
    utc = ZoneInfo("UTC")
    now = start.astimezone(utc)
    due = next_run(spec, now.astimezone(NY))
    out = []
    while now < end.astimezone(utc):
        local = now.astimezone(NY)
        if due is not None and local >= due:
            out.append(local)
            due = next_run(spec, local)
        now += timedelta(seconds=20)
    return out


def test_dst_spring_forward_missing_time_fires_once() -> None:
    start = datetime(2027, 3, 13, 12, 0, tzinfo=NY)
    end = datetime(2027, 3, 15, 0, 0, tzinfo=NY)
    fires = [f for f in _fires("daily 02:30", start, end) if f.day == 14]
    assert len(fires) == 1
    assert (fires[0].hour, fires[0].minute) == (3, 30)  # just after the 02:00-03:00 gap
    assert next_run("daily 02:30", datetime(2027, 3, 14, 1, 0, tzinfo=NY)) == datetime(
        2027, 3, 14, 3, 30, tzinfo=NY
    )


def test_dst_fall_back_repeated_time_fires_once() -> None:
    start = datetime(2026, 10, 31, 12, 0, tzinfo=NY)
    end = datetime(2026, 11, 2, 0, 0, tzinfo=NY)
    fires = [f for f in _fires("daily 01:30", start, end) if f.day == 1]
    assert len(fires) == 1
    offset = fires[0].utcoffset()
    assert offset is not None and offset.total_seconds() == -4 * 3600  # first (EDT) 01:30
    # Started during the second 01:00 hour (EST): the first 01:30 has passed, so tomorrow.
    second = datetime(2026, 11, 1, 1, 10, fold=1, tzinfo=NY)
    assert next_run("daily 01:30", second) == datetime(2026, 11, 2, 1, 30, tzinfo=NY)


def test_bad_schedule_setting_logged_and_default_used(caplog: pytest.LogCaptureFixture) -> None:
    store = FakeStore(**{"jobs.brief.schedule": "99 * * * *"})
    runner = JobRunner(store, [Job("brief", lambda: None, "daily 07:00")])
    with caplog.at_level(logging.WARNING, logger="gvs.jobs"):
        assert runner.schedule("brief") == "daily 07:00"
        assert runner.status()[0]["schedule"] == "daily 07:00"
    assert "ignoring bad schedule setting" in caplog.text


def test_timezone_change_replans() -> None:
    utc = ZoneInfo("UTC")
    clock = [datetime(2026, 11, 2, 11, 0, tzinfo=utc)]  # 06:00 NY, 03:00 LA
    store = FakeStore(timezone="America/New_York")
    runner = _runner(store, [Job("brief", lambda: None, "daily 07:00")], clock)
    runner.tick()
    assert runner._next["brief"][1] == datetime(2026, 11, 2, 7, 0, tzinfo=NY)
    store.settings["timezone"] = "America/Los_Angeles"
    clock[0] = datetime(2026, 11, 2, 12, 0, 30, tzinfo=utc)  # 07:00 NY
    assert runner.tick() == []  # would have fired at 07:00 NY; now re-planned for LA
    la = ZoneInfo("America/Los_Angeles")
    assert runner._next["brief"][1] == datetime(2026, 11, 2, 7, 0, tzinfo=la)


def test_cron_field_errors_weekday_seven_and_dom_and_weekday() -> None:
    with pytest.raises(ValueError, match="'a' is not a number"):
        parse_schedule("a * * * *")
    with pytest.raises(ValueError, match="'x' is not a number"):
        parse_schedule("*/x * * * *")
    parsed = parse_schedule("0 9 * * 7")
    assert parsed is not None and parsed[4] == frozenset({0})
    sat = datetime(2026, 11, 7, 8, 0, tzinfo=NY)
    assert next_run("0 9 * * 7", sat) == datetime(2026, 11, 8, 9, 0, tzinfo=NY)
    # Day of month AND weekday: the 13th that is a Friday (2026-11-13).
    assert next_run("0 9 13 * 5", sat) == datetime(2026, 11, 13, 9, 0, tzinfo=NY)
    assert next_run("0 9 13 * 1", sat) == datetime(2027, 9, 13, 9, 0, tzinfo=NY)
