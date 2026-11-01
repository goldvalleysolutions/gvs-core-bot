"""Run bot jobs on their schedule and on demand, inside the app's event loop."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Iterable
from datetime import datetime, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.sdk.jobs import SETTING_PREFIX, Job, JobContext, next_run, parse_schedule, set_runner

log = logging.getLogger("gvs.jobs")
TICK_S = 20.0
STOP_GRACE_S = 10.0


def as_jobs(items: Iterable[Any]) -> list[Job]:
    """Normalize a module's ``jobs`` list: plain callables become on-demand jobs."""
    out = []
    for item in items:
        out.append(item if isinstance(item, Job) else Job(item.__name__, item))
    return out


class JobRunner:
    def __init__(
        self,
        store: Any,
        jobs: Iterable[Job],
        now: Callable[[tzinfo], datetime] | None = None,
    ) -> None:
        self.store = store
        self.jobs: dict[str, Job] = {}
        for job in jobs:
            if job.name in self.jobs:
                raise ValueError(f"duplicate job name {job.name!r}")
            self.jobs[job.name] = job
        self._now = now or (lambda tz: datetime.now(tz))
        self._next: dict[str, tuple[str | None, datetime | None]] = {}
        self._running: dict[str, asyncio.Task[None]] = {}
        self._loop_task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tz_key: str | None = None

    # settings ---------------------------------------------------------------
    def timezone(self) -> tzinfo:
        name = (self.store.get_setting("timezone") or "").strip()
        if name:
            try:
                return ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError):
                log.warning("unknown timezone setting %r; using local time", name)
        return datetime.now().astimezone().tzinfo or ZoneInfo("UTC")

    def schedule(self, name: str) -> str | None:
        override = self.store.get_setting(f"{SETTING_PREFIX}{name}.schedule")
        if override is not None:
            try:
                parse_schedule(override)
                return override
            except ValueError as exc:
                log.warning("job %s: ignoring bad schedule setting: %s", name, exc)
        return self.jobs[name].schedule

    def set_schedule(self, name: str, spec: str) -> None:
        """Validate and save a new schedule (``off`` for on demand only)."""
        if name not in self.jobs:
            raise KeyError(name)
        parse_schedule(spec)
        self.store.set_setting(f"{SETTING_PREFIX}{name}.schedule", spec)

    def status(self) -> list[dict[str, Any]]:
        tz = self.timezone()
        rows = []
        for name in self.jobs:
            spec = self.schedule(name)
            nxt = next_run(spec, self._now(tz))
            rows.append(
                {
                    "name": name,
                    "schedule": spec or "off",
                    "next_run": nxt.isoformat() if nxt else None,
                    "running": self.is_running(name),
                    "last_run": self.store.get_setting(f"{SETTING_PREFIX}{name}.last_run"),
                    "last_status": self.store.get_setting(f"{SETTING_PREFIX}{name}.last_status"),
                }
            )
        return rows

    # running ----------------------------------------------------------------
    def is_running(self, name: str) -> bool:
        task = self._running.get(name)
        return task is not None and not task.done()

    def run_now(self, name: str, trigger: str = "manual") -> bool:
        """Start ``name`` now (thread-safe). False if unknown or already running."""
        if name not in self.jobs or self._loop is None or self.is_running(name):
            return False
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            return self._start(name, trigger)
        fut = asyncio.run_coroutine_threadsafe(self._start_async(name, trigger), self._loop)
        return fut.result(timeout=5)

    async def _start_async(self, name: str, trigger: str) -> bool:
        return self._start(name, trigger)

    def _start(self, name: str, trigger: str) -> bool:
        if self.is_running(name):
            log.info("job %s still running; skipped %s run", name, trigger)
            return False
        self._running[name] = asyncio.get_running_loop().create_task(self._run(name, trigger))
        return True

    async def _run(self, name: str, trigger: str) -> None:
        job = self.jobs[name]
        ctx = JobContext(store=self.store, name=name, trigger=trigger)
        takes_ctx = bool(inspect.signature(job.func).parameters)
        started = datetime.now(self.timezone())
        log.info("job %s started (%s)", name, trigger)
        status = "ok"
        try:
            if inspect.iscoroutinefunction(job.func):
                await (job.func(ctx) if takes_ctx else job.func())
            else:
                await asyncio.to_thread(self._run_in_thread, job, name, trigger, takes_ctx)
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Exception as exc:  # a job never takes the app down
            status = f"error: {type(exc).__name__}"
            log.exception("job %s failed", name)
        finally:
            log.info("job %s finished: %s", name, status)
            try:
                self.store.set_setting(f"{SETTING_PREFIX}{name}.last_run", started.isoformat())
                self.store.set_setting(f"{SETTING_PREFIX}{name}.last_status", status)
            except Exception:
                log.exception("job %s: could not record status", name)

    def _thread_store(self) -> Any:
        """A private store for one thread job run.

        The app's store is one SQLite connection shared by the event loop; each write
        is ``execute`` + ``commit`` with no lock, so a worker thread using that same
        connection could have its half-done transaction committed (or rolled back) by
        an app write. A thread job therefore gets its own connection to the same
        ``bot.db``: SQLite's file locking keeps the two transactions apart. Stores that
        cannot be reopened (test fakes without ``data_dir``) are shared as before.
        """
        data_dir = getattr(self.store, "data_dir", None)
        return self.store if data_dir is None else type(self.store)(data_dir)

    def _run_in_thread(self, job: Job, name: str, trigger: str, takes_ctx: bool) -> None:
        store = self._thread_store()
        try:
            if takes_ctx:
                job.func(JobContext(store=store, name=name, trigger=trigger))
            else:
                job.func()
        finally:
            if store is not self.store:
                store.close()

    def tick(self) -> list[str]:
        """Start every job whose next run time has passed. Returns the names started."""
        tz = self.timezone()
        if str(tz) != self._tz_key:  # timezone setting changed: re-plan every job
            self._tz_key = str(tz)
            self._next.clear()
        now = self._now(tz)
        started = []
        for name in self.jobs:
            spec = self.schedule(name)
            prev_spec, due = self._next.get(name, (None, None))
            if name not in self._next or spec != prev_spec:
                self._next[name] = (spec, next_run(spec, now))
                continue
            if due is not None and now >= due:
                self._next[name] = (spec, next_run(spec, now))
                if self._start(name, "schedule"):
                    started.append(name)
        return started

    async def _loop_forever(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("job scheduler tick failed")
            await asyncio.sleep(TICK_S)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        set_runner(self)
        if self.jobs:
            self._loop_task = self._loop.create_task(self._loop_forever())
            log.info("job runner started: %s", ", ".join(self.jobs))

    async def stop(self, grace_s: float = STOP_GRACE_S) -> None:
        set_runner(None)
        if self._loop_task is not None:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
            self._loop_task = None
        pending = [t for t in self._running.values() if not t.done()]
        if pending:
            _, still = await asyncio.wait(pending, timeout=grace_s)
            for task in still:
                task.cancel()
            await asyncio.gather(*still, return_exceptions=True)
        self._loop = None
