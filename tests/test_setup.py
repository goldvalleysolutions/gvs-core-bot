"""First-boot setup flow (core): fresh /data redirects to /setup; /health stays 200."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.setup import setup_steps
from core.setup.middleware import is_exempt
from tests.conftest import SAMPLE_BOT, complete_setup, html_post, make_settings


@pytest.fixture
def fresh(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    return TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)


@pytest.mark.parametrize("path", ["/", "/chat", "/admin", "/admin/role", "/api/anything"])
def test_setup_screen_first_boot(fresh: TestClient, path: str) -> None:
    for method in ("get", "post"):
        resp = getattr(fresh, method)(path)
        assert resp.status_code == 303, (method, path)
        assert resp.headers["location"] == "/setup"


def test_health_stays_200_on_fresh_data(fresh: TestClient) -> None:
    resp = fresh.get("/health")
    assert resp.status_code == 200
    assert resp.json()["setup_complete"] is False


def test_setup_page_lists_bot_steps(fresh: TestClient) -> None:
    resp = fresh.get("/setup")
    assert resp.status_code == 200
    assert "Set up Sample Bot" in resp.text
    assert "Create your admin sign-in" in resp.text
    assert "Create the root password" not in resp.text
    assert "AI model" in resp.text
    assert "Set up email (mail server), optional" in resp.text
    assert "<h2>smtp</h2>" not in resp.text
    assert "Check that everything works" in resp.text
    for jargon in ("LLM", "SMTP_HOST", "Tool credentials", "Bot step"):
        assert jargon not in resp.text
    assert "username" in resp.text.lower()
    assert "Powered by Gold Valley Solutions" in resp.text
    assert "root" not in resp.text.lower()
    assert "PR 2" not in resp.text
    assert "<header" in resp.text
    assert "for=username" in resp.text
    assert "aria-current=step" in resp.text
    assert "Step 1 of" in resp.text


def test_setup_first_boot(fresh: TestClient) -> None:
    assert fresh.get("/").status_code == 303
    assert "Set up Sample Bot" in fresh.get("/setup").text


def test_setup_defaults_green(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(client)
    assert client.get("/health").json()["setup_complete"] is True
    assert client.get("/setup").status_code == 303
    assert client.get("/").status_code == 200
    assert "self-test" not in client.get("/").text.lower()


def test_bot_steps_after_core_steps(sample_copy: Path, tmp_path: Path) -> None:
    (sample_copy / "wizard").mkdir(exist_ok=True)
    (sample_copy / "wizard" / "hours.yaml").write_text(
        "title: Hours\nfields: [{name: hours, label: Hours}]\n"
    )
    text = (sample_copy / "bot.yaml").read_text()
    (sample_copy / "bot.yaml").write_text(text.replace("wizard: []", "wizard: [hours]"))
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(sample_copy, data)), follow_redirects=False)
    steps = setup_steps(client.app.state.manifest())
    assert steps[-2] == "Bot settings: hours"
    assert steps[-1] == "Check that everything works"
    complete_setup(client)
    # wizard step is inserted before self-test; posting connectors lands on wizard
    assert client.app.state.store.is_configured()


def test_configured_bot_does_not_redirect(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(client)
    assert client.get("/chat").status_code == 404
    assert client.get("/setup").headers["location"] == "/"
    assert client.get("/health").json()["setup_complete"] is True


def test_setup_steps_include_declared_tool_credentials() -> None:
    manifest = {
        "connectors": {"email": {"mode": "stub", "secrets": ["POSTMARK_TOKEN"]}},
        "wizard": ["bot_admin", "hours"],
    }
    steps = setup_steps(manifest)
    assert steps[0] == "Create your admin sign-in"
    assert "Set up email, optional" in steps
    assert "POSTMARK_TOKEN" not in " ".join(steps)
    assert steps[-2:] == ["Bot settings: hours", "Check that everything works"]
    assert len(steps) == 6


@pytest.mark.parametrize(
    ("path", "exempt"),
    [("/health", True), ("/setup", True), ("/setup/llm", True), ("/static/app.css", True),
     ("/docs", False), ("/openapi.json", False),
     ("/", False), ("/healthz", False), ("/setupx", False)],
)  # fmt: skip
def test_exempt_paths(path: str, exempt: bool) -> None:
    assert is_exempt(path) is exempt


def _user_count(client: TestClient) -> int:
    row = client.app.state.store.cx.execute("SELECT COUNT(*) AS n FROM users").fetchone()
    return int(row["n"])


def test_setup_self_test_first_post_stays_unconfigured(fresh: TestClient) -> None:
    resp = html_post(fresh, "/setup", {"step": "self_test"})
    store = fresh.app.state.store
    assert store.get_setting("configured") == "0"
    assert store.is_configured() is False
    assert _user_count(fresh) == 0
    assert fresh.get("/").status_code == 303
    assert resp.status_code != 303 or resp.headers.get("location") != "/"


def test_setup_steps_out_of_order_rejected(fresh: TestClient) -> None:
    store = fresh.app.state.store
    resp = html_post(
        fresh,
        "/setup",
        {"step": "model", "provider": "anthropic", "model": "claude", "spend_cap": "1"},
    )
    assert store.is_configured() is False
    assert _user_count(fresh) == 0
    assert (store.get_setting("setup_step") or "bot_admin") == "bot_admin"
    assert store.get_setting("llm_provider") == "stub"
    assert store.get_setting("llm_model") == "stub"
    assert resp.status_code == 400


def test_setup_post_without_csrf_rejected(fresh: TestClient) -> None:
    fresh.get("/setup")
    resp = fresh.post(
        "/setup",
        data={
            "step": "bot_admin",
            "username": "admin",
            "password": "secret12-long",
            "email": "admin@example.com",
        },
    )
    assert resp.status_code == 403
    assert _user_count(fresh) == 0
    assert fresh.app.state.store.is_configured() is False


def test_setup_cannot_rerun_after_configured(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(client)
    assert client.app.state.store.is_configured() is True
    before = _user_count(client)
    resp = client.post(
        "/setup",
        data={
            "step": "bot_admin",
            "username": "intruder",
            "password": "secret12-long",
            "email": "other@example.com",
        },
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"
    assert _user_count(client) == before
    assert client.app.state.store.user_by_name("intruder") is None


def test_setup_step_count_matches_list(fresh: TestClient) -> None:
    import re

    resp = fresh.get("/setup")
    total = int(re.search(r"Step 1 of (\d+)", resp.text).group(1))
    assert resp.text.count("<li") - resp.text.split("<ol class=steps>")[0].count("<li") == total
    assert resp.text.count("aria-current=step") == 1
