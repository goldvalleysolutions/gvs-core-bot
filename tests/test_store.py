"""AC-2b: one SQLite store, AES-GCM secrets, configured flag in bot.db."""

from __future__ import annotations

from pathlib import Path

import cryptography.hazmat.bindings._rust as rust_binding

from core.config import DEFAULT_DB_NAME, DEFAULT_KEY_NAME
from core.store import KEY_MODE, BotStore
from tests.conftest import SAMPLE_BOT, app_client, complete_setup, make_settings


def test_cryptography_rust_binding_imports() -> None:
    """The rust OpenSSL binding must load; SIGILL here is the AppleHV wheel bug."""
    assert rust_binding is not None


def test_single_store(tmp_path: Path) -> None:
    data = tmp_path / "data"
    client = app_client(SAMPLE_BOT, data)
    complete_setup(client)
    names = {p.name for p in data.iterdir() if p.is_file()}
    assert names <= {DEFAULT_DB_NAME, DEFAULT_KEY_NAME} or names == {
        DEFAULT_DB_NAME,
        DEFAULT_KEY_NAME,
    }
    assert DEFAULT_DB_NAME in names and DEFAULT_KEY_NAME in names
    assert not (data / "setup.json").exists()
    assert client.app.state.store.is_configured()
    mode = (data / DEFAULT_KEY_NAME).stat().st_mode & 0o777
    assert mode == KEY_MODE


def test_secrets_encrypted_at_rest(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    secret = "sk-TESTSECRET-not-in-db"
    store.put_secret("LLM_API_KEY", secret)
    raw = (tmp_path / DEFAULT_DB_NAME).read_bytes()
    assert secret.encode() not in raw
    assert store.get_secret("LLM_API_KEY") == secret


def test_configured_flag_in_db(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    assert store.is_configured() is False
    store.mark_configured()
    store2 = BotStore(tmp_path)
    assert store2.is_configured() is True
    from core.app import create_app

    app = create_app(make_settings(SAMPLE_BOT, tmp_path))
    assert app.state.store.is_configured()
