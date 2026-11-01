"""Shared fixtures."""

from __future__ import annotations

import html as html_lib
import re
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
SAMPLE_BOT = REPO / "tests" / "fixtures" / "sample-bot"
TEST_KEY = REPO / "tests" / "fixtures" / "gvs_test_ed25519"


@pytest.fixture(autouse=True)
def _fast_password_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    """600k PBKDF2 rounds per hash would slow every login in the suite; the production
    default is asserted in tests/test_access_hardening.py."""
    from core.store import db

    monkeypatch.setattr(db, "PBKDF2_ROUNDS", 1_000)


class _AnyPort:
    def __contains__(self, port: object) -> bool:
        return True


@pytest.fixture(autouse=True)
def _fake_mail_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fake mail servers live on 127.0.0.1 at random ports with a test certificate.

    Only the test CA is trusted (verification stays on); tests of the real policy
    (tests/test_mail_security.py, ``real_policy``) undo these with their own monkeypatch.
    """
    from core.tools import mailnet
    from tests.tlsfake import client_context

    monkeypatch.setattr(mailnet, "ssl_context", client_context)
    monkeypatch.setattr(mailnet, "IMAP_PORTS", _AnyPort())
    monkeypatch.setattr(mailnet, "SMTP_PORTS", _AnyPort())
    monkeypatch.setenv(mailnet.ALLOW_PRIVATE_ENV, "1")


@pytest.fixture(autouse=True)
def _reset_extra_tools() -> Iterator[None]:
    """Drop role-registered tools so fixture bots can reload (AC-26)."""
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
def sample_copy(tmp_path: Path) -> Path:
    """A writable copy of Sample Bot, for tests that break its manifest."""
    dest = tmp_path / "sample"
    shutil.copytree(SAMPLE_BOT, dest)
    return dest


def make_settings(bot_dir: Path, tmp_path: Path) -> Settings:
    return Settings(version="0.3.0", image_tag="test:1", bot_dir=bot_dir, data_dir=tmp_path)


def app_client(bot_dir: Path, data_dir: Path, follow: bool = False) -> TestClient:
    return TestClient(create_app(make_settings(bot_dir, data_dir)), follow_redirects=follow)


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
        {"step": "bot_admin", "username": "admin", "password": "abcdefghijkl", "email": email},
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


ACCEPT_JSON = {"accept": "application/json"}
NEW_TOKEN_RE = re.compile(r"id=new-token-value>([^<]+)<")


def chat(client: TestClient, text: str) -> dict[str, object]:
    """One chat turn through the web UI's own JSON path (what bot.js uses)."""
    resp = client.post("/", data={"text": text}, headers={"accept": "application/json"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def admin_login(client: TestClient, password: str = "abcdefghijkl") -> None:  # noqa: S107
    html_post(client, "/admin/login", {"username": "admin", "password": password})


def set_mcp_access(client: TestClient, access: str) -> object:
    """Admin → MCP → Access: ``off`` or an MCP mode (session + CSRF)."""
    return html_post(client, "/admin/mcp", {"access": access})


def issue_mcp_token(client: TestClient, name: str = "ci", scope: str = "", days: str = "90") -> str:
    """Admin → MCP → Add token; returns the one-time value from the reveal dialog."""
    resp = html_post(client, "/admin/mcp/tokens", {"name": name, "scope": scope, "days": days})
    found = NEW_TOKEN_RE.search(resp.text)  # type: ignore[attr-defined]
    assert found, "no one-time token in the response"
    return html_lib.unescape(found.group(1))
