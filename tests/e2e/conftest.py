"""Playwright e2e: a real uvicorn server on a temp /data, the stub model by default.

Projects: every test runs as ``[desktop]`` (1280x800) and ``[mobile]`` (iPhone 13 profile
in Chromium). On failure, a screenshot and a Playwright trace land in
``tests/e2e/artifacts/`` (gitignored). Provider HTTP is faked in-process
(``fake_providers``); only ``@pytest.mark.live`` tests (opt-in) touch the network.

Extending (Approvals, access policy): use ``server`` (fresh, not set up) or ``ready``
(set up, stub model, admin ``admin``/``ADMIN_PW``), ``page`` (one browser page per
project) and the helpers in ``tests/e2e/helpers.py``.
"""

from __future__ import annotations

import contextlib
import os
import re
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import SAMPLE_BOT
from tests.e2e import fake_providers

ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
ADMIN_PW = "e2e-pass-123"  # throwaway admin on a temp store
PROJECTS = ("desktop", "mobile")

try:
    from playwright.sync_api import Browser, Page, sync_playwright
except ImportError:  # pragma: no cover - reported as a skip, not a pass
    sync_playwright = None  # type: ignore[assignment]

SKIP_HELP = (
    "E2E SKIPPED: Playwright/Chromium unavailable ({why}). Install with "
    "`pip install -r requirements-dev.txt && python -m playwright install chromium`."
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Mark e2e tests and run them last: Playwright's sync API keeps an event loop on the
    main thread for the session, which would break later ``asyncio.run`` unit tests."""
    e2e = [i for i in items if "tests/e2e" in str(i.fspath)]
    for item in e2e:
        item.add_marker(pytest.mark.e2e)
    items[:] = [i for i in items if i not in e2e] + e2e


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: Any) -> Any:
    report = yield
    if report.when == "call":
        item.e2e_failed = report.failed  # type: ignore[attr-defined]
    return report


def _unavailable(why: str) -> None:
    """Skip clearly, or fail when ``GVS_E2E_REQUIRED=1`` (a box that must run the suite)."""
    message = SKIP_HELP.format(why=why)
    if os.environ.get("GVS_E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.fixture(scope="session")
def playwright_session() -> Iterator[Any]:
    if sync_playwright is None:
        _unavailable("playwright not installed")
    pw = sync_playwright().start()
    yield pw
    pw.stop()


@pytest.fixture(scope="session")
def browser(playwright_session: Any) -> Iterator[Browser]:
    try:
        chromium = playwright_session.chromium.launch()
    except Exception as exc:  # browsers not installed / no system deps
        _unavailable(str(exc).splitlines()[0][:120])
    yield chromium
    chromium.close()


def mobile_profile(playwright_session: Any) -> dict[str, Any]:
    profile = dict(playwright_session.devices["iPhone 13"])
    profile.pop("default_browser_type", None)  # same Chromium, iPhone viewport + touch
    return profile


@pytest.fixture(params=PROJECTS)
def project(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture
def context(
    browser: Browser, playwright_session: Any, project: str, request: pytest.FixtureRequest
) -> Iterator[Any]:
    if project == "mobile":
        ctx = browser.new_context(**mobile_profile(playwright_session))
    else:
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    ctx.set_default_timeout(10_000)
    ctx.tracing.start(screenshots=True, snapshots=True)
    yield ctx
    failed = getattr(request.node, "e2e_failed", False)
    if failed:
        ARTIFACTS.mkdir(exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid)[-150:]
        for i, pg in enumerate(ctx.pages):
            with contextlib.suppress(Exception):  # best effort on a broken page
                pg.screenshot(path=str(ARTIFACTS / f"{stem}-{i}.png"), full_page=True)
        ctx.tracing.stop(path=str(ARTIFACTS / f"{stem}-trace.zip"))
    else:
        ctx.tracing.stop()
    ctx.close()


@pytest.fixture
def page(context: Any) -> Page:
    return context.new_page()


@pytest.fixture
def fake(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Faked provider HTTP for every test except ``@pytest.mark.live`` ones."""
    from core.llm import models

    models.clear_cache()
    if request.node.get_closest_marker("live"):
        return None
    return fake_providers.install(monkeypatch)


@dataclass
class Server:
    url: str
    app: Any

    @property
    def store(self) -> Any:
        return self.app.state.store


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _serve(bot_dir: Path, data_dir: Path) -> Iterator[Server]:
    import uvicorn

    from core.app import create_app
    from core.config import Settings

    app = create_app(
        Settings(version="0.3.0", image_tag="e2e:1", bot_dir=bot_dir, data_dir=data_dir)
    )
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not srv.started:
        if time.time() > deadline:
            raise RuntimeError("e2e server did not start")
        time.sleep(0.02)
    yield Server(f"http://127.0.0.1:{port}", app)
    srv.should_exit = True
    thread.join(timeout=5)
    app.state.store.close()


@pytest.fixture
def server(tmp_path: Path, fake: Any) -> Iterator[Server]:
    """Fresh bot (sample bot), setup not done."""
    yield from _serve(SAMPLE_BOT, tmp_path / "data")


BOARD_SERVICE = """
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from core.sdk import user_level

router = APIRouter()


@router.get("/board")
@user_level
def board() -> HTMLResponse:
    return HTMLResponse("<!doctype html><title>Board</title><h1>Ticket board</h1>")


@router.get("/report")
def report() -> HTMLResponse:
    return HTMLResponse("<h1>Admin report</h1>")
"""


@pytest.fixture
def board(tmp_path: Path, fake: Any) -> Iterator[Server]:
    """Sample bot plus a user-level page (/r/sample/board) and an admin page (/report),
    set up like ``ready``."""
    import shutil

    bot = tmp_path / "board-bot"
    shutil.copytree(SAMPLE_BOT, bot)
    (bot / "services").mkdir()
    (bot / "services" / "pages.py").write_text(BOARD_SERVICE)
    (bot / "bot.yaml").write_text((bot / "bot.yaml").read_text() + "services: services/\n")
    for srv in _serve(bot, tmp_path / "data"):
        yield _set_up(srv)


@pytest.fixture
def ready(server: Server) -> Server:
    """Set up through the real setup routes (stub model); admin is ``admin``/``ADMIN_PW``."""
    return _set_up(server)


def _set_up(server: Server) -> Server:
    from starlette.testclient import TestClient

    from tests.conftest import complete_setup

    client = TestClient(server.app)
    complete_setup(client)
    # complete_setup uses the unit-test password; reset it to the e2e one for clarity.
    from core.store.db import hash_password

    server.store.cx.execute(
        "UPDATE users SET password_hash=? WHERE username='admin'", (hash_password(ADMIN_PW),)
    )
    server.store.cx.commit()
    return server


def live_enabled() -> bool:
    return os.environ.get("GVS_E2E_LIVE") == "1"
