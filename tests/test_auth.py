"""AC-7 / AC-19: GVS signed tokens and no client-visible bootstrap of that login."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import fields
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from core.auth.token import (
    MAX_TTL_S,
    PUBLIC_KEY_PATH,
    TokenError,
    load_private_key,
    load_public_key,
    sign_token,
    verify_token,
)
from core.config import Settings, load_settings
from core.store import BotStore
from tests.conftest import (
    SAMPLE_BOT,
    TEST_KEY,
    app_client,
    complete_setup,
    html_post,
    make_settings,
)

SHIPPED_FINGERPRINT = "SHA256:NN0qF5gxLnrGskRjrW4pr0842HTFjNvdaXVRnkrnddY"


def _openssh_fingerprint(data: bytes) -> str:
    blob = base64.b64decode(data.decode().split()[1])
    digest = hashlib.sha256(blob).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def _token(store: BotStore, ttl: int = 60, nonce: str | None = None, bot: str | None = None) -> str:
    key = load_private_key(TEST_KEY)
    return sign_token(key, bot or store.bot_id, nonce or secrets.token_urlsafe(8), ttl_s=ttl)


def test_root_token_valid(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    payload = verify_token(_token(store), store)
    assert payload["bot"] == store.bot_id
    assert payload["exp"] - int(time.time()) <= MAX_TTL_S


def test_root_token_expired(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    token = _token(store, ttl=1)
    with pytest.raises(TokenError, match="expired"):
        verify_token(token, store, now=time.time() + 120)


def test_root_token_replayed(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    token = _token(store)
    verify_token(token, store)
    with pytest.raises(TokenError, match="replayed"):
        verify_token(token, store)


def test_root_token_wrong_bot(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    token = _token(store, bot="other-bot")
    with pytest.raises(TokenError, match="wrong bot"):
        verify_token(token, store)


def test_root_token_bad_signature(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    token = _token(store)
    bad = token[:-4] + "xxxx"
    with pytest.raises(TokenError, match="bad signature"):
        verify_token(bad, store)


def test_root_full_access(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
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
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    for path in ("/setup/root", "/admin/reset-root", "/api/root", "/export/root"):
        resp = client.get(path)
        assert resp.status_code in {404, 303, 405}


def test_bot_admin_scope(tmp_path: Path) -> None:
    from core.admin.roles import GVS_PATHS
    from core.app import create_app

    data = tmp_path / "data"
    client = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(client)
    login = html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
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


@pytest.mark.shipped_root_key
def test_shipped_root_pubkey_loads() -> None:
    raw = PUBLIC_KEY_PATH.read_bytes()
    assert raw.split()[0] == b"ssh-ed25519"
    assert raw.decode().split()[-1] == "gvs-root"
    key = load_public_key()
    assert isinstance(key, Ed25519PublicKey)
    assert _openssh_fingerprint(raw) == SHIPPED_FINGERPRINT


@pytest.mark.shipped_root_key
def test_token_signed_by_test_key_rejected_with_shipped_key(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    token = _token(store)
    with pytest.raises(TokenError, match="bad signature"):
        verify_token(token, store)


def test_non_ed25519_root_pubkey_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "rsa.pub"
    path.write_bytes(rsa_key.public_key().public_bytes(Encoding.OpenSSH, PublicFormat.OpenSSH))
    monkeypatch.setattr("core.auth.token.PUBLIC_KEY_PATH", path)
    with pytest.raises(TokenError, match="Ed25519"):
        load_public_key()


@pytest.mark.shipped_root_key
def test_root_pubkey_not_configurable_from_setup_or_admin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.auth import token as token_mod

    names = {item.name for item in fields(Settings)}
    assert "public_key_path" not in names
    assert "gvs_root" not in names
    token_src = Path(token_mod.__file__).read_text()
    assert "environ" not in token_src
    assert "getenv" not in token_src

    evil = tmp_path / "evil.pub"
    monkeypatch.setenv("GVS_ROOT_PUBKEY", str(evil))
    monkeypatch.setenv("GVS_PUBLIC_KEY_PATH", str(evil))
    settings = load_settings(
        {
            "GVS_ROOT_PUBKEY": str(evil),
            "GVS_PUBLIC_KEY_PATH": str(evil),
            "GVS_IMAGE_TAG": "t",
            "GVS_BOT_DIR": str(SAMPLE_BOT),
            "GVS_DATA_DIR": str(tmp_path / "data"),
        }
    )
    assert not hasattr(settings, "public_key_path")

    data = tmp_path / "data"
    client = app_client(SAMPLE_BOT, data)
    setup = client.get("/setup")
    assert setup.status_code == 200
    for needle in ("gvs_root", "public_key_path", "gvs public key", "root pubkey"):
        assert needle not in setup.text.lower()

    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    admin = client.get("/admin")
    assert admin.status_code == 200
    for needle in ("gvs_root", "public_key_path", "gvs public key", "root pubkey"):
        assert needle not in admin.text.lower()
    html_post(
        client,
        "/admin/settings",
        {"public_key_path": str(evil), "gvs_root_pub": "ssh-ed25519 AAAA"},
    )
    store = client.app.state.store
    store.set_setting("gvs_root_pub", "ssh-ed25519 AAAA")
    store.set_setting("public_key_path", str(evil))

    assert token_mod.PUBLIC_KEY_PATH.resolve() == PUBLIC_KEY_PATH.resolve()
    assert PUBLIC_KEY_PATH.name == "gvs_root.pub"
    assert _openssh_fingerprint(PUBLIC_KEY_PATH.read_bytes()) == SHIPPED_FINGERPRINT
    assert isinstance(load_public_key(), Ed25519PublicKey)

    other = BotStore(tmp_path / "other")
    forged = sign_token(Ed25519PrivateKey.generate(), other.bot_id, "nonce-1")
    with pytest.raises(TokenError, match="bad signature"):
        verify_token(forged, other)
