"""Core Bot UI punchlist round 2: nav, avatars, key masking, per-provider model lists,
tab names, Advanced gating, MCP token table / revoke / expiry / Claude snippet.

All HTTP is mocked; no real keys. The fake keys below are obviously fake strings.
"""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.llm import models
from core.services import effective_mode, set_token_scope, verify_token
from core.services.mcp import expires_at, reset_token_scope
from core.ui.html import CORE_NAME, chrome_nav
from tests.conftest import (
    SAMPLE_BOT,
    admin_login,
    app_client,
    complete_setup,
    html_post,
    issue_mcp_token,
    set_mcp_access,
)

FAKE_KEY = "sk-test-not-a-real-key-0000"


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


@pytest.fixture(autouse=True)
def _fresh_model_cache() -> None:
    models.clear_cache()


@pytest.fixture
def admin(tmp_path: Path) -> TestClient:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    admin_login(client)
    return client


def _net(monkeypatch: pytest.MonkeyPatch, ids: dict[str, list[str]], seen: list[Any]) -> None:
    """Fake list-models endpoints by host. Any non-/models URL is a test failure."""

    def fake(request: urllib.request.Request, timeout: float | None = None) -> _Resp:
        seen.append(request)
        url = request.full_url
        assert "/models" in url, f"unexpected paid call to {url}"
        for host, names in ids.items():
            if host in url:
                if names == ["401"]:
                    raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]
                return _Resp(json.dumps({"data": [{"id": n} for n in names]}).encode())
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", fake)


# --- 1. nav -------------------------------------------------------------------------------


def test_nav_highlights_only_current_view(admin: TestClient) -> None:
    chat = admin.get("/").text.split("</header>")[0]
    page = admin.get("/admin").text.split("</header>")[0]
    assert "<a href='/' class='cta current' aria-current=page>Chat</a>" in chat
    assert "<a href='/admin'>Admin</a>" in chat
    assert "<a href='/admin' class='cta current' aria-current=page>Admin</a>" in page
    assert "<a href='/'>Chat</a>" in page
    assert "cta" not in chrome_nav()  # setup / login: nothing highlighted


# --- 2. avatars ---------------------------------------------------------------------------


def test_avatars_align_to_top_of_bubble(admin: TestClient) -> None:
    css = admin.get("/static/theme.css").text
    assert ".msg { display: flex; align-items: flex-start;" in css
    assert "align-items: flex-end; gap: 0.5rem; max-width: 85%" not in css


# --- 3. API key masking ---------------------------------------------------------------------


def test_key_not_above_tabs_and_masked_in_model_form(admin: TestClient) -> None:
    admin.app.state.store.set_setting("llm_provider", "openai")
    admin.app.state.store.put_secret("LLM_API_KEY", FAKE_KEY)
    text = admin.get("/admin").text
    assert FAKE_KEY not in text and FAKE_KEY[-4:] not in text
    assert "API key:" not in text
    head, model_panel = text.split("id=panel-model", 1)
    assert "id=api_key" not in head
    assert "placeholder='******'" in model_panel
    assert "data-reveal-url='/admin/api-key?provider=openai'" in model_panel
    assert "data-password-toggle=api_key" in model_panel


def test_key_reveal_is_admin_only_and_not_logged(
    admin: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    admin.app.state.store.set_setting("llm_provider", "openai")
    admin.app.state.store.put_secret("LLM_API_KEY", FAKE_KEY)
    assert admin.get("/admin/api-key?provider=anthropic").json() == {"key": ""}
    resp = admin.get("/admin/api-key?provider=openai")
    assert resp.json() == {"key": FAKE_KEY}
    assert resp.headers["cache-control"] == "no-store"
    assert FAKE_KEY not in caplog.text
    assert not any(FAKE_KEY in str(r) for r in admin.app.state.store.activity())
    admin.cookies.clear()
    anon = admin.get("/admin/api-key")
    assert anon.status_code == 404 and FAKE_KEY not in anon.text


def test_revealed_key_resubmitted_counts_as_unchanged(admin: TestClient) -> None:
    store = admin.app.state.store
    store.set_setting("llm_provider", "openai")
    store.set_setting("llm_model", "gpt-4o-mini")
    store.put_secret("LLM_API_KEY", FAKE_KEY)
    resp = html_post(
        admin,
        "/admin/settings",
        {"provider": "openai", "model": "gpt-4o-mini", "api_key": FAKE_KEY, "spend_cap": "7"},
    )
    assert resp.headers["location"] == "/admin"  # type: ignore[attr-defined]
    assert store.get_setting("spend_cap") == "7"


# --- 4. per-provider model lists -------------------------------------------------------------


@pytest.mark.parametrize(
    ("peer", "host", "auth_header"),
    [
        ("openrouter", "openrouter.ai/api/v1/models", None),
        ("openai", "api.openai.com/v1/models", "Authorization"),
        ("anthropic", "api.anthropic.com/v1/models", "X-api-key"),
        ("xai", "api.x.ai/v1/models", "Authorization"),
    ],
)
def test_list_models_hits_that_providers_free_endpoint(
    monkeypatch: pytest.MonkeyPatch, peer: str, host: str, auth_header: str | None
) -> None:
    seen: list[Any] = []
    _net(monkeypatch, {host: [f"{peer}-b", f"{peer}-a"]}, seen)
    out = models.list_models(peer, FAKE_KEY)
    assert out["source"] == "provider" and out["models"] == [f"{peer}-a", f"{peer}-b"]
    assert len(seen) == 1 and host in seen[0].full_url and seen[0].get_method() == "GET"
    if auth_header is None:
        assert seen[0].get_header("Authorization") is None  # OpenRouter list is public
    else:
        assert FAKE_KEY in (seen[0].get_header(auth_header) or "")
    if peer == "anthropic":
        assert seen[0].get_header("Anthropic-version") == "2023-06-01"
    assert FAKE_KEY not in json.dumps(out)
    models.list_models(peer, FAKE_KEY)
    assert len(seen) == 1  # cached per provider + key


def test_list_models_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []
    _net(monkeypatch, {"api.openai.com": ["401"]}, seen)
    no_key = models.list_models("anthropic", "")
    assert no_key["source"] == "fallback" and "claude-sonnet-5-5" in no_key["models"]
    assert len(no_key["models"]) > 1 and not seen  # no key: no call, curated list
    bad = models.list_models("openai", FAKE_KEY)
    assert bad["source"] == "fallback" and "HTTP 401" in bad["message"]
    assert FAKE_KEY not in json.dumps(bad)
    offline = models.list_models("xai", FAKE_KEY)
    assert offline["source"] == "fallback" and "could not reach" in offline["message"]
    assert models.list_models("stub")["models"] == ["stub"]


def test_admin_models_endpoint_per_provider(
    admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []
    _net(
        monkeypatch,
        {"openrouter.ai": ["or/one", "or/two"], "api.anthropic.com": ["claude-x", "claude-y"]},
        seen,
    )
    store = admin.app.state.store
    store.set_setting("llm_provider", "anthropic")
    store.put_secret("LLM_API_KEY", FAKE_KEY)
    claude = html_post(admin, "/admin/models", {"provider": "anthropic"}).json()  # type: ignore[attr-defined]
    assert claude["models"] == ["claude-x", "claude-y"] and claude["source"] == "provider"
    router = html_post(admin, "/admin/models", {"provider": "openrouter"}).json()  # type: ignore[attr-defined]
    assert router["models"] == ["or/one", "or/two"]
    # The saved Anthropic key is never sent to another vendor.
    openai = html_post(admin, "/admin/models", {"provider": "openai"}).json()  # type: ignore[attr-defined]
    assert openai["source"] == "fallback" and "Add your OpenAI key" in openai["message"]
    assert all("api.openai.com" not in r.full_url for r in seen)
    assert html_post(admin, "/admin/models", {"provider": "openai", "csrf": "x"}) is not None
    admin.cookies.clear()
    assert admin.post("/admin/models", data={"provider": "openai"}).status_code == 404


def test_setup_models_endpoint_and_no_load_button(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []
    _net(monkeypatch, {"api.openai.com": ["gpt-a"]}, seen)
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    page = client.get("/setup").text
    html_post(
        client,
        "/setup",
        {"step": "bot_admin", "username": "admin", "password": "abcdefghijkl", "email": "a@b.co"},
    )
    html_post(client, "/setup", {"step": "access", "access_policy": "anyone"})
    page = client.get("/setup").text
    assert "Load models" not in page and "data-models-url='/setup/models'" in page
    assert "<select id=model-pick" in page
    got = html_post(client, "/setup/models", {"provider": "openai", "api_key": FAKE_KEY}).json()  # type: ignore[attr-defined]
    assert got["models"] == ["gpt-a"]
    assert client.post("/setup/models", data={"provider": "openai"}).status_code == 403  # no CSRF
    complete_setup(client)
    assert html_post(client, "/setup/models", {"provider": "openai"}).status_code == 403  # type: ignore[attr-defined]


def test_bot_js_loads_lists_on_switch_without_load_button(admin: TestClient) -> None:
    js = admin.get("/static/bot.js").text
    assert "bindModelPicker" in js and "data-models-url" in js
    assert 'provider.addEventListener("change", function () {' in js and "load(false)" in js
    # A typed key is cleared on switch, so it is never sent to another provider.
    assert 'if (key && key.value) key.value = "";' in js
    assert "load-models" not in js and "Load models" not in js


# --- 5 + 6. tab names ------------------------------------------------------------------------


def test_settings_tab_uses_bot_name_and_look_is_hidden(admin: TestClient) -> None:
    text = admin.get("/admin").text
    assert "<title>Sample Bot settings</title>" in text
    assert "data-tab=bot>Sample Bot</button>" in text
    assert ">This bot<" not in text
    assert "data-tab=look" not in text and "id=panel-look" not in text


def test_core_name_when_no_bot_yaml_name(admin: TestClient) -> None:
    """bot.yaml's name wins; with none, the tab, h1 and title use CORE_NAME."""
    admin.app.state.manifest = lambda: {}
    text = admin.get("/admin").text
    assert f"data-tab=bot>{CORE_NAME}</button>" in text
    assert f"<title>{CORE_NAME} settings</title>" in text


# --- 7. Advanced gating -----------------------------------------------------------------------


def _tab(text: str, name: str) -> str:
    start = text.index(f"id=tab-{name} ")
    return text[start : text.index(">", start)]


def test_advanced_off_by_default_hides_logs_and_mcp(admin: TestClient) -> None:
    text = admin.get("/admin").text
    assert "id=advanced name=advanced value=1>" in text  # unchecked
    for name in ("model", "bot"):
        assert " hidden" not in _tab(text, name)
    for name in ("logs", "mcp"):
        assert "data-advanced hidden" in _tab(text, name)
    assert "data-tab=api" not in text
    # Asking for an Advanced tab while it is off lands on Model.
    off = admin.get("/admin?tab=mcp").text
    assert "id=tab-model aria-selected=true" in off


def test_advanced_on_persists_and_shows_tabs(admin: TestClient) -> None:
    resp = html_post(admin, "/admin/advanced", {"advanced": "1"})
    assert resp.status_code == 303  # type: ignore[attr-defined]
    text = admin.get("/admin").text
    assert "id=advanced name=advanced value=1 checked>" in text
    for name in ("logs", "mcp"):
        assert " hidden" not in _tab(text, name)
    on = admin.get("/admin?tab=mcp").text
    assert "id=tab-mcp aria-selected=true" in on
    fetched = admin.post(
        "/admin/advanced",
        data={"csrf": admin.cookies.get("gvs_csrf") or ""},
        headers={"accept": "application/json"},
    )
    assert fetched.json() == {"advanced": False}
    assert admin.app.state.store.get_setting("ui_advanced") == "0"
    admin.cookies.clear()
    assert admin.post("/admin/advanced", data={"advanced": "1"}).status_code == 404


def test_tabs_keyboard_skips_hidden(admin: TestClient) -> None:
    js = admin.get("/static/bot.js").text
    assert "tabs.filter(function (t) { return !t.hidden; })" in js
    for key in ("ArrowRight", "ArrowLeft", "Home", "End"):
        assert key in js


# --- 8. MCP page -----------------------------------------------------------------------------


@pytest.fixture
def mcp_admin(admin: TestClient) -> TestClient:
    admin.app.state.store.set_setting("ui_advanced", "1")
    return admin


def test_mcp_page_has_no_big_checkbox_and_custom_select(mcp_admin: TestClient) -> None:
    text = mcp_admin.get("/admin?tab=mcp").text
    panel = text.split("id=panel-mcp", 1)[1]
    assert "type=checkbox" not in panel
    assert "<select id=access name=access>" in panel
    css = mcp_admin.get("/static/theme.css").text
    assert "appearance: none" in css and "background-position: right 1rem center" in css
    assert "input[type=checkbox], input[type=radio]" in css


def test_mcp_token_table_add_once_revoke_expiry(mcp_admin: TestClient) -> None:
    store = mcp_admin.app.state.store
    set_mcp_access(mcp_admin, "read_only")
    created = html_post(
        mcp_admin,
        "/admin/mcp/tokens",
        {"name": "Claude laptop", "scope": "read_only", "days": "30"},
    )
    body = created.text  # type: ignore[attr-defined]
    assert created.headers["cache-control"] == "no-store"  # type: ignore[attr-defined]
    token = body.split("id=new-token-value>")[1].split("<")[0]
    assert token.startswith("mcp_")
    assert "<dialog id=new-token" in body and "data-autoshow" in body
    # Table: name, scope, created, expires, status, actions.
    for head in ("Name", "Scope", "Created", "Expires", "Status", "Actions"):
        assert f"<th scope=col>{head}</th>" in body
    assert "Claude laptop" in body and "Read only" in body
    row = store.list_mcp_tokens()[0]
    assert row["scope"] == "read_only"
    assert 29 * 86400 < row["expires"] - time.time() <= 30 * 86400
    # Shown once: the next page view has no token value.
    again = mcp_admin.get("/admin?tab=mcp").text
    assert token not in again and "id=new-token-value" not in again
    assert "data-dialog-open=add-token" in again and "<dialog id=add-token" in again
    tid = row["id"]
    assert f"data-dialog-open=exp-{tid}" in again
    # Adjust expiration.
    html_post(mcp_admin, f"/admin/mcp/tokens/{tid}/expiry", {"days": "0"})
    assert store.list_mcp_tokens()[0]["expires"] is None
    html_post(mcp_admin, f"/admin/mcp/tokens/{tid}/expiry", {"days": "7"})
    assert store.list_mcp_tokens()[0]["expires"] > time.time()
    assert verify_token(store, token) is not None
    # Expired tokens stop working and show as Expired.
    store.set_mcp_token_expiry(tid, time.time() - 1)
    assert verify_token(store, token) is None
    assert "<td>Expired</td>" in mcp_admin.get("/admin?tab=mcp").text
    # Revoke.
    html_post(mcp_admin, f"/admin/mcp/tokens/{tid}/expiry", {"days": "90"})
    assert verify_token(store, token) is not None
    html_post(mcp_admin, f"/admin/mcp/tokens/{tid}/revoke")
    assert verify_token(store, token) is None
    assert "<td>Revoked</td>" in mcp_admin.get("/admin?tab=mcp").text
    assert token.encode() not in json.dumps(store.list_mcp_tokens()).encode()


def test_mcp_token_routes_need_admin(mcp_admin: TestClient) -> None:
    html_post(mcp_admin, "/admin/mcp/tokens", {"name": "x"})
    tid = mcp_admin.app.state.store.list_mcp_tokens()[0]["id"]
    mcp_admin.cookies.clear()
    for path in ("/admin/mcp/tokens", f"/admin/mcp/tokens/{tid}/revoke"):
        assert html_post(mcp_admin, path, {"name": "y"}).status_code == 404  # type: ignore[attr-defined]
    assert html_post(mcp_admin, f"/admin/mcp/tokens/{tid}/expiry", {"days": "0"}).status_code == 404  # type: ignore[attr-defined]


def test_claude_desktop_snippet_in_reveal_only(mcp_admin: TestClient) -> None:
    body = html_post(mcp_admin, "/admin/mcp/tokens", {"name": "c"}).text  # type: ignore[attr-defined]
    token = body.split("id=new-token-value>")[1].split("<")[0]
    raw = body.split("<code id=claude-config>")[1].split("</code>")[0]
    import html as html_lib

    config = json.loads(html_lib.unescape(raw))
    server = config["mcpServers"]["sample"]
    assert server["command"] == "npx"
    assert server["args"] == [
        "-y",
        "mcp-remote",
        "http://testserver/mcp",
        "--header",
        "Authorization:${AUTH_HEADER}",
    ]
    assert server["env"] == {"AUTH_HEADER": f"Bearer {token}"}
    assert "claude_desktop_config.json" in body and "MCP must be On" in body
    assert "data-copy=claude-config" in body and "data-copy=new-token-value" in body
    assert token not in mcp_admin.get("/admin?tab=mcp").text
    assert not any(token in str(r) for r in mcp_admin.app.state.store.activity())


def test_token_scope_narrows_never_widens(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    admin_login(client)
    store = client.app.state.store
    set_mcp_access(client, "write_without_approval")
    narrow = issue_mcp_token(client, "narrow", scope="read_only")
    inherit = issue_mcp_token(client, "inherit")
    assert verify_token(store, narrow)["scope"] == "read_only"
    assert verify_token(store, inherit)["scope"] == ""
    for scope, want in (("read_only", "read_only"), ("", "write_without_approval")):
        mark = set_token_scope(scope)
        try:
            assert effective_mode(store) == want
        finally:
            reset_token_scope(mark)
    set_mcp_access(client, "read_only")
    mark = set_token_scope("write_without_approval")
    try:
        assert effective_mode(store) == "read_only"  # scope never widens
    finally:
        reset_token_scope(mark)


def test_expires_at() -> None:
    assert expires_at(0) is None and expires_at("") is None and expires_at("x") is None
    assert expires_at(7, now=100.0) == 100.0 + 7 * 86400


def test_old_token_table_is_migrated(tmp_path: Path) -> None:
    import sqlite3

    from core.store import BotStore

    data = tmp_path / "data"
    store = BotStore(data)
    store.cx.execute("DROP TABLE mcp_tokens")
    store.cx.execute(
        "CREATE TABLE mcp_tokens (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
        "token_hash TEXT NOT NULL UNIQUE, created REAL NOT NULL, revoked INTEGER NOT NULL "
        "DEFAULT 0)"
    )
    store.cx.execute("INSERT INTO mcp_tokens VALUES('t','old','h',1.0,0)")
    store.cx.commit()
    store.cx.close()
    again = BotStore(data)
    row = again.list_mcp_tokens()[0]
    assert row["scope"] == "" and row["expires"] is None
    assert isinstance(again.cx, sqlite3.Connection)
