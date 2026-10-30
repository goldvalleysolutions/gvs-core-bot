"""Admin / setup / chat punchlist: persist, login toast, tabs, logs, history."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.app import create_app
from core.llm.check import make_token
from core.setup.catalog import DEFAULT_SMTP_PORT, models_for
from tests.conftest import SAMPLE_BOT, complete_setup, html_post, make_settings


def _client(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    return TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)


def _login(client: TestClient) -> None:
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})


def test_setup_values_populate_admin_after_setup(tmp_path: Path) -> None:
    """#13: setup writes stick; Admin form fields show those values, not blanks."""
    client = _client(tmp_path)
    complete_setup(
        client,
        smtp={
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_FROM": "cafe@example.com",
        },
    )
    _login(client)
    page = client.get("/admin")
    assert page.status_code == 200
    text = page.text
    assert "value='stub'" in text or "value=stub" in text
    assert "selected" in text and "stub" in text
    assert "value='25'" in text
    assert "admin@example.com" in text
    assert "smtp.example.com" in text
    assert "cafe@example.com" in text
    assert "7:00-15:00" in text
    assert "id=tab-look" not in text  # Look tab parked (theme still saved via the form)
    store = client.app.state.store
    assert store.get_setting("llm_provider") == "stub"
    assert store.get_setting("llm_model") == "stub"
    assert store.get_setting("spend_cap") == "25"
    assert store.get_secret("SMTP_HOST") == "smtp.example.com"


def test_admin_save_round_trip_keeps_values(tmp_path: Path) -> None:
    client = _client(tmp_path)
    complete_setup(client)
    _login(client)
    store = client.app.state.store
    # Model changes are gated on a passing Test model (token over provider+model+key).
    token = make_token(store, "openai", "gpt-4o-mini", "")
    html_post(
        client,
        "/admin/settings",
        {
            "provider": "openai_compat",  # legacy id + preset still accepted
            "preset": "openai",
            "model": "gpt-4o-mini",
            "model_token": token,
            "spend_cap": "40",
            "allowlist": "admin@example.com, extra@example.com",
            "SMTP_HOST": "mail.example.com",
            "SMTP_PORT": "587",
            "SMTP_FROM": "bot@example.com",
        },
    )
    page = client.get("/admin").text
    assert store.get_setting("llm_provider") == "openai"  # saved as the peer id
    assert store.get_setting("llm_model") == "gpt-4o-mini"
    assert store.get_setting("llm_preset") == "openai"
    assert store.get_setting("spend_cap") == "40"
    assert "gpt-4o-mini" in page
    assert "<option value='openai' selected>" in page
    assert "mail.example.com" in page
    assert "extra@example.com" in page
    assert "value='40'" in page


def test_setup_username_is_admin_and_notes_social_login(tmp_path: Path) -> None:
    """#3: username is admin; social login is planned, not implemented."""
    client = _client(tmp_path)
    page = client.get("/setup").text
    assert "for=username" in page
    assert "value='admin'" in page
    assert "readonly" in page
    assert "social login" in page.lower()
    assert "oauth" not in page.lower()
    html_post(
        client,
        "/setup",
        {
            "step": "bot_admin",
            "username": "someone-else",
            "password": "secret12-long",
            "email": "a@b.c",
        },
    )
    assert client.app.state.store.user_by_name("admin") is not None
    assert client.app.state.store.user_by_name("someone-else") is None


def test_setup_requires_12_character_admin_password_inline(tmp_path: Path) -> None:
    """Blank or short admin passwords are refused with an inline error; 12+ is accepted."""
    client = _client(tmp_path)
    page = client.get("/setup").text
    assert "minlength=12" in page and "At least 12 characters" in page
    for bad in ("", "short-pass1"):
        resp = html_post(
            client,
            "/setup",
            {"step": "bot_admin", "username": "admin", "password": bad, "email": "a@b.c"},
        )
        assert resp.status_code == 400
        assert "id=password-error role=alert" in resp.text
        assert "Use at least 12 characters for the password." in resp.text
        assert "aria-invalid=true" in resp.text and "value='a@b.c'" in resp.text
        assert client.app.state.store.user_by_name("admin") is None
    ok = html_post(
        client,
        "/setup",
        {"step": "bot_admin", "username": "admin", "password": "twelve-chars", "email": "a@b.c"},
    )
    assert ok.status_code == 303
    assert client.app.state.store.user_by_name("admin") is not None


def test_model_setup_uses_plain_labels_and_aligned_lists(tmp_path: Path) -> None:
    """#5: no jargon on the model step; provider change refreshes models."""
    client = _client(tmp_path)
    html_post(
        client,
        "/setup",
        {"step": "bot_admin", "username": "admin", "password": "secret12-long", "email": "a@b.c"},
    )
    html_post(client, "/setup", {"step": "access", "access_policy": "anyone"})
    page = client.get("/setup").text
    assert "Select model provider" in page
    assert "Test model (stub" in page
    assert "Chat service" not in page
    assert "id=preset" not in page
    assert "id=model-catalog" in page
    assert "bot.js" in page
    assert models_for("stub")[0][0] == "stub"
    assert "gpt-4o-mini" in str(models_for("openai_compat", "openai"))
    assert "claude-sonnet-4-5" in str(models_for("anthropic"))


def test_smtp_setup_uses_helpers_and_default_port(tmp_path: Path) -> None:
    """#6: mail fields are plain language; port defaults to 587."""
    client = _client(tmp_path)
    html_post(
        client,
        "/setup",
        {"step": "bot_admin", "username": "admin", "password": "secret12-long", "email": "a@b.c"},
    )
    html_post(client, "/setup", {"step": "access", "access_policy": "anyone"})
    html_post(
        client,
        "/setup",
        {"step": "model", "provider": "stub", "model": "stub", "spend_cap": "25"},
    )
    page = client.get("/setup").text
    assert "Mail server" in page
    assert "From address" in page
    assert DEFAULT_SMTP_PORT in page
    assert "SMTP_HOST" in page
    assert "smtp.example.com" in page


def test_admin_login_failure_keeps_form_and_toasts(tmp_path: Path) -> None:
    """#7: bad password toasts and leaves the login form (with CSRF) in place."""
    client = _client(tmp_path)
    complete_setup(client)
    client.get("/admin/login")
    failed = html_post(client, "/admin/login", {"username": "admin", "password": "wrong-pass"})
    assert failed.status_code == 401
    text = failed.text
    assert "Could not sign in" in text
    assert "role=alert" in text or "toast" in text
    assert "name=username" in text
    assert "name=password" in text
    assert "name=csrf" in text
    assert "<form" in text
    retry = html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    assert retry.status_code == 303
    assert client.get("/admin").status_code == 200


def test_admin_settings_are_tabs_with_logs(tmp_path: Path) -> None:
    """#8 / #9: settings are tabbed; logs window lists activity."""
    client = _client(tmp_path)
    complete_setup(client)
    _login(client)
    page = client.get("/admin").text
    assert "role=tablist" in page
    assert "role=tab" in page
    assert "data-tab=model" in page
    assert "data-tab=email" in page
    assert "data-tab=logs" in page
    assert "class=logs" in page
    assert "configured" in page or "login" in page


def test_chat_history_survives_turns_and_reload(tmp_path: Path) -> None:
    """#12: same browser keeps history; a fresh browser does not see it."""
    data = tmp_path / "data"
    data.mkdir()
    client_a = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(client_a)
    first = client_a.post("/", data={"text": "hello there"})
    assert first.status_code == 200
    assert "hello there" in first.text
    assert "(stub) You said: hello there" in first.text
    uid_a = client_a.cookies.get("gvs_uid")
    assert uid_a and uid_a != "visitor"
    reload_a = client_a.get("/")
    assert "hello there" in reload_a.text
    second = client_a.post("/", data={"text": "second turn"})
    assert "hello there" in second.text
    assert "second turn" in second.text
    assert "hello there" in client_a.get("/").text

    client_b = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    fresh = client_b.get("/")
    assert "hello there" not in fresh.text
    assert "second turn" not in fresh.text
    uid_b = client_b.cookies.get("gvs_uid")
    assert uid_b and uid_b != "visitor" and uid_b != uid_a
    client_b.post("/", data={"text": "bravo only"})
    again_b = client_b.get("/")
    assert "bravo only" in again_b.text
    assert "hello there" not in again_b.text
    assert "second turn" not in again_b.text
    again_a = client_a.get("/")
    assert "hello there" in again_a.text
    assert "second turn" in again_a.text
    assert "bravo only" not in again_a.text


def test_admin_ids_are_unique_and_labels_resolve(tmp_path: Path) -> None:
    """Tab buttons use tab-*/panel-* ids, never a form field's id."""
    import re
    from collections import Counter

    client = _client(tmp_path)
    complete_setup(client)
    _login(client)
    page = client.get("/admin").text
    ids = re.findall(r"\bid=['\"]?([\w-]+)", page)
    dups = [i for i, n in Counter(ids).items() if n > 1]
    assert not dups, dups
    for target in re.findall(r"\bfor=['\"]?([\w-]+)", page):
        assert target in ids, target
    q = "['\"]?"
    tabs = re.findall(rf"role={q}tab{q} id={q}([\w-]+)[^>]*aria-controls={q}([\w-]+)", page)
    assert tabs and all(t.startswith("tab-") and c.startswith("panel-") for t, c in tabs)
    assert all(c in ids for _, c in tabs)
