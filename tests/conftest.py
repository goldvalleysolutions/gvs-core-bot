"""Shared fixtures."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from core.app import create_app
from core.auth.token import load_private_key
from core.config import Settings
from core.tools import registry as tool_registry

REPO = Path(__file__).resolve().parents[1]
HELLO = REPO / "boxes" / "hello"
INBOX = REPO / "boxes" / "inbox-assistant"
MANUALS = REPO / "boxes" / "manuals-expert"
FRONT = REPO / "boxes" / "front-desk"
MCP_BOX = REPO / "tests" / "fixtures" / "mcp-box"
TEST_KEY = REPO / "tests" / "fixtures" / "gvs_test_ed25519"


@pytest.fixture(autouse=True)
def _reset_extra_tools() -> Iterator[None]:
    """Drop role-registered tools so fixture boxes can reload (AC-26)."""
    yield
    tool_registry.reset()


@pytest.fixture(autouse=True)
def _ci_test_root_key(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """CI/local pytest uses the test key pair; production always loads keys/gvs_root.pub."""
    if request.node.get_closest_marker("shipped_root_key"):
        return
    pub_dir = tmp_path_factory.getbasetemp() / "ci-gvs-root"
    pub_dir.mkdir(exist_ok=True)
    pub_path = pub_dir / "gvs_test.pub"
    if not pub_path.exists():
        pub = load_private_key(TEST_KEY).public_key()
        blob = pub.public_bytes(Encoding.OpenSSH, PublicFormat.OpenSSH)
        pub_path.write_bytes(blob + b" gvs-test\n")
    monkeypatch.setattr("core.auth.token.PUBLIC_KEY_PATH", pub_path)


@pytest.fixture
def hello_copy(tmp_path: Path) -> Path:
    """A writable copy of Hello in a Box, for tests that break its manifest."""
    dest = tmp_path / "hello"
    shutil.copytree(HELLO, dest)
    return dest


def make_settings(box_dir: Path, tmp_path: Path) -> Settings:
    return Settings(version="0.1.0", image_tag="test:1", box_dir=box_dir, data_dir=tmp_path)


def app_client(box_dir: Path, data_dir: Path, follow: bool = False) -> TestClient:
    return TestClient(create_app(make_settings(box_dir, data_dir)), follow_redirects=follow)


def html_post(client: TestClient, path: str, data: dict[str, str] | None = None) -> object:
    """POST an HTML form with the CSRF token from the gvs_csrf cookie."""
    if not client.cookies.get("gvs_csrf"):
        client.get("/setup")
        if not client.cookies.get("gvs_csrf"):
            client.get("/admin/login")
    payload = dict(data or {})
    payload["csrf"] = client.cookies.get("gvs_csrf") or ""
    return client.post(path, data=payload)


def complete_setup(
    client: TestClient,
    email: str = "admin@example.com",
    smtp: dict[str, str] | None = None,
) -> None:
    client.get("/setup")
    html_post(
        client,
        "/setup",
        {"step": "box_admin", "username": "admin", "password": "secret12", "email": email},
    )
    html_post(
        client,
        "/setup",
        {"step": "model", "provider": "stub", "model": "stub", "spend_cap": "25"},
    )
    payload = {"step": "connectors"}
    if smtp:
        payload.update(smtp)
    html_post(client, "/setup", payload)
    page = client.get("/setup")
    if "value=wizard" in page.text:
        wiz = {"step": "wizard"}
        if "wiz_hours" in page.text:
            wiz["wiz_hours"] = "7:00-15:00"
        if "wiz_property" in page.text:
            wiz["wiz_property"] = "Maple Court Apartments"
        if "wiz_oncall" in page.text:
            wiz["wiz_oncall"] = "555-0140"
        html_post(client, "/setup", wiz)
    html_post(client, "/setup", {"step": "self_test"})
