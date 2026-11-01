"""Scheduled jobs: schedule parsing, runner (no overlap, errors, settings, shutdown), loader."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime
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
