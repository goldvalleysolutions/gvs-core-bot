"""First-boot setup flow (core): fresh /data redirects to /setup; /health stays 200."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.setup import setup_steps
from core.setup.middleware import is_exempt
from tests.conftest import HELLO, make_settings


@pytest.fixture
def fresh(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    return TestClient(create_app(make_settings(HELLO, data)), follow_redirects=False)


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


def test_setup_page_lists_box_steps(fresh: TestClient) -> None:
    resp = fresh.get("/setup")
    assert resp.status_code == 200
    assert "Set up Hello in a Box" in resp.text
    assert "Create the root password" in resp.text
    assert "LLM API key" in resp.text
    assert "Run the self-test" in resp.text


def test_configured_box_does_not_redirect(tmp_path: Path) -> None:
    (tmp_path / "setup.json").write_text("{}")
    client = TestClient(create_app(make_settings(HELLO, tmp_path)), follow_redirects=False)
    assert client.get("/chat").status_code == 404  # no redirect; chat arrives in PR 2
    assert client.get("/setup").headers["location"] == "/"
    assert client.get("/health").json()["setup_complete"] is True


def test_setup_steps_include_declared_tool_credentials() -> None:
    manifest = {
        "connectors": {"email": {"mode": "stub", "secrets": ["POSTMARK_TOKEN"]}},
        "wizard": ["root_account", "hours"],  # core step names are not repeated
    }
    steps = setup_steps(manifest)
    assert steps[0] == "Create the root password"
    assert "Tool credentials for email: POSTMARK_TOKEN" in steps
    assert steps[-2:] == ["Box step: hours", "Run the self-test"]
    assert "Box step: root_account" not in steps


@pytest.mark.parametrize(
    ("path", "exempt"),
    [("/health", True), ("/setup", True), ("/setup/llm", True), ("/static/app.css", True),
     ("/", False), ("/healthz", False), ("/setupx", False)],
)  # fmt: skip
def test_exempt_paths(path: str, exempt: bool) -> None:
    assert is_exempt(path) is exempt
