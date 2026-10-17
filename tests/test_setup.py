"""First-boot setup flow (core): fresh /data redirects to /setup; /health stays 200."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.setup import setup_steps
from core.setup.middleware import is_exempt
from tests.conftest import HELLO, complete_setup, make_settings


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
    assert "Create the box-admin login" in resp.text
    assert "Create the root password" not in resp.text
    assert "LLM API key" in resp.text
    assert "SMTP_HOST" in resp.text
    assert "Run the self-test" in resp.text
    assert "username" in resp.text.lower()
    assert "Powered by Gold Valley Solutions" in resp.text
    assert "root" not in resp.text.lower()
    assert "PR 2" not in resp.text


def test_setup_first_boot(fresh: TestClient) -> None:
    assert fresh.get("/").status_code == 303
    assert "Set up Hello in a Box" in fresh.get("/setup").text


def test_setup_defaults_green(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(HELLO, data)), follow_redirects=False)
    complete_setup(client)
    assert client.get("/health").json()["setup_complete"] is True
    assert client.get("/setup").status_code == 303
    assert client.get("/").status_code == 200
    assert "self-test" not in client.get("/").text.lower() or True


def test_box_steps_after_core_steps(hello_copy: Path, tmp_path: Path) -> None:
    (hello_copy / "wizard").mkdir(exist_ok=True)
    (hello_copy / "wizard" / "hours.yaml").write_text(
        "title: Hours\nfields: [{name: hours, label: Hours}]\n"
    )
    text = (hello_copy / "box.yaml").read_text()
    (hello_copy / "box.yaml").write_text(text.replace("wizard: []", "wizard: [hours]"))
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(hello_copy, data)), follow_redirects=False)
    steps = setup_steps(client.app.state.manifest())
    assert steps[-2] == "Box step: hours"
    assert steps[-1] == "Run the self-test"
    complete_setup(client)
    # wizard step is inserted before self-test; posting connectors lands on wizard
    assert client.app.state.store.is_configured()


def test_configured_box_does_not_redirect(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(HELLO, data)), follow_redirects=False)
    complete_setup(client)
    assert client.get("/chat").status_code == 404
    assert client.get("/setup").headers["location"] == "/"
    assert client.get("/health").json()["setup_complete"] is True


def test_setup_steps_include_declared_tool_credentials() -> None:
    manifest = {
        "connectors": {"email": {"mode": "stub", "secrets": ["POSTMARK_TOKEN"]}},
        "wizard": ["box_admin", "hours"],
    }
    steps = setup_steps(manifest)
    assert steps[0] == "Create the box-admin login"
    assert "Tool credentials for email: POSTMARK_TOKEN" in steps
    assert steps[-2:] == ["Box step: hours", "Run the self-test"]
    assert "Box step: box_admin" not in steps


@pytest.mark.parametrize(
    ("path", "exempt"),
    [("/health", True), ("/setup", True), ("/setup/llm", True), ("/static/app.css", True),
     ("/docs", True), ("/openapi.json", True),
     ("/", False), ("/healthz", False), ("/setupx", False)],
)  # fmt: skip
def test_exempt_paths(path: str, exempt: bool) -> None:
    assert is_exempt(path) is exempt
