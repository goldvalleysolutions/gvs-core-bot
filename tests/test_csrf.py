"""CSRF cookie and hidden field must be the same token on first load (no cookie yet)."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.requests import Request

from core.app import create_app
from core.auth import csrf
from tests.conftest import SAMPLE_BOT, complete_setup, make_settings


def _hidden_csrf(html: str) -> str:
    match = re.search(r"name=csrf value='([^']+)'", html)
    assert match, html[:800]
    return match.group(1)


def test_token_reuses_request_state() -> None:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [],
        "query_string": b"",
    }
    request = Request(scope)
    first = csrf.token(request)
    second = csrf.token(request)
    assert first == second
    assert first == request.state.csrf


def test_setup_first_post_uses_hidden_field(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    page = client.get("/setup")
    assert page.status_code == 200
    field = _hidden_csrf(page.text)
    assert page.cookies.get("gvs_csrf") == field
    resp = client.post(
        "/setup",
        data={
            "step": "bot_admin",
            "username": "admin",
            "password": "secret12-long",
            "email": "admin@example.com",
            "csrf": field,
        },
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/setup"
    row = client.app.state.store.cx.execute("SELECT COUNT(*) AS n FROM users").fetchone()
    assert int(row["n"]) == 1


def test_admin_login_first_post_uses_hidden_field(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    setup = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(setup)
    client = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    page = client.get("/admin/login")
    assert page.status_code == 200
    field = _hidden_csrf(page.text)
    assert page.cookies.get("gvs_csrf") == field
    resp = client.post(
        "/admin/login",
        data={"username": "admin", "password": "secret12-long", "csrf": field},
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"
