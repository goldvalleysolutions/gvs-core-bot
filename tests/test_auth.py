"""AC-7 / AC-19: GVS signed tokens and no client-visible bootstrap of that login."""

from __future__ import annotations

import secrets
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.auth.token import MAX_TTL_S, TokenError, load_private_key, sign_token, verify_token
from core.store import BoxStore
from tests.conftest import HELLO, TEST_KEY, app_client, complete_setup, make_settings


def _token(store: BoxStore, ttl: int = 60, nonce: str | None = None, box: str | None = None) -> str:
    key = load_private_key(TEST_KEY)
    return sign_token(key, box or store.box_id, nonce or secrets.token_urlsafe(8), ttl_s=ttl)


def test_root_token_valid(tmp_path: Path) -> None:
    store = BoxStore(tmp_path)
    payload = verify_token(_token(store), store)
    assert payload["box"] == store.box_id
    assert payload["exp"] - int(time.time()) <= MAX_TTL_S


def test_root_token_expired(tmp_path: Path) -> None:
    store = BoxStore(tmp_path)
    token = _token(store, ttl=1)
    with pytest.raises(TokenError, match="expired"):
        verify_token(token, store, now=time.time() + 120)


def test_root_token_replayed(tmp_path: Path) -> None:
    store = BoxStore(tmp_path)
    token = _token(store)
    verify_token(token, store)
    with pytest.raises(TokenError, match="replayed"):
        verify_token(token, store)


def test_root_token_wrong_box(tmp_path: Path) -> None:
    store = BoxStore(tmp_path)
    token = _token(store, box="other-box")
    with pytest.raises(TokenError, match="wrong box"):
        verify_token(token, store)


def test_root_token_bad_signature(tmp_path: Path) -> None:
    store = BoxStore(tmp_path)
    token = _token(store)
    bad = token[:-4] + "xxxx"
    with pytest.raises(TokenError, match="bad signature"):
        verify_token(bad, store)


def test_root_full_access(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    token = _token(store)
    resp = client.get(f"/gvs/login?token={token}", follow_redirects=True)
    assert resp.status_code == 200
    assert "Role" in resp.text
    assert client.get("/gvs/activity").status_code == 200
    assert client.get("/gvs/memory").status_code == 200
    assert "root" not in resp.text.lower()


def test_no_root_bootstrap_routes(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    for path in ("/setup/root", "/admin/reset-root", "/api/root", "/export/root"):
        resp = client.get(path)
        assert resp.status_code in {404, 303, 405}


def test_box_admin_scope(tmp_path: Path) -> None:
    from core.admin.roles import GVS_PATHS
    from core.app import create_app

    data = tmp_path / "data"
    client = TestClient(create_app(make_settings(HELLO, data)), follow_redirects=False)
    complete_setup(client)
    login = client.post("/admin/login", data={"username": "admin", "password": "secret12"})
    assert login.status_code == 303
    for path in GVS_PATHS:
        if path == "/gvs/login":
            continue
        resp = client.get(path)
        assert resp.status_code == 404, path
        assert "root" not in resp.text.lower()
    settings = client.get("/admin")
    assert settings.status_code == 200
    assert "spend" in settings.text.lower()
