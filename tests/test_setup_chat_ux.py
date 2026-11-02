"""PR A: gated model Save, key persistence, provider peers + migration, chat markup. Mocked."""

from __future__ import annotations

import io
import json
import logging
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.llm import check
from core.llm.check import make_token
from core.llm.providers import PEER_IDS, adapter_spec, normalize, saved_peer
from tests.conftest import SAMPLE_BOT, complete_setup, html_post, make_settings

SECRET = "fake-ux-key-for-tests"  # not a real key


class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


@pytest.fixture(autouse=True)
def net(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    seen: list[Any] = []

    def fake(request: urllib.request.Request, timeout: int | None = None) -> FakeResponse:
        seen.append(request)
        auth = request.get_header("Authorization") or request.get_header("X-api-key") or ""
        if "bad" in auth:
            import urllib.error

            raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]
        body = {"choices": [{"message": {"content": "pong"}}], "usage": {}}
        if "anthropic" in request.full_url:
            body = {"content": [{"type": "text", "text": "pong"}], "usage": {}}
        return FakeResponse(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return seen


@pytest.fixture
def fresh(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    c.get("/setup")
    html_post(c, "/setup", {"step": "bot_admin", "password": "abcdefghijkl", "email": "a@b.c"})
    html_post(c, "/setup", {"step": "access", "access_policy": "anyone"})
    return c


def _save_button(page: str) -> str:
    match = re.search(r"<button type=submit id=save-model[^>]*>", page)
    assert match, "save button missing"
    return match.group(0)


# --- 1. gating ----------------------------------------------------------------------------


def test_buttons_side_by_side_and_save_disabled_until_tested(fresh: TestClient) -> None:
    page = fresh.get("/setup").text
    assert "<div class=btn-row data-model-gate" in page
    assert page.index("id=test-model") < page.index("id=save-model")
    assert "disabled" in _save_button(page)


def test_untested_save_is_rejected_server_side(fresh: TestClient) -> None:
    form = {"step": "model", "provider": "openrouter", "model": "openai/gpt-4o-mini"}
    resp = html_post(fresh, "/setup", {**form, "api_key": SECRET})
    assert resp.status_code == 400
    assert "Test the model first" in resp.text
    assert fresh.app.state.store.get_setting("setup_step") == "model"
    assert fresh.app.state.store.get_secret("LLM_API_KEY") is None


def test_json_test_then_save(fresh: TestClient) -> None:
    form = {"provider": "openrouter", "model": "openai/gpt-4o-mini", "api_key": SECRET}
    resp = html_post(fresh, "/setup/test-model", form)
    data = resp.json()
    assert data["ok"] is True and data["token"]
    assert SECRET not in resp.text  # fetch path never echoes the key
    saved = html_post(fresh, "/setup", {"step": "model", **form, "model_token": data["token"]})
    assert saved.status_code == 303
    store = fresh.app.state.store
    assert store.get_setting("llm_provider") == "openrouter"
    assert store.get_secret("LLM_API_KEY") == SECRET


def test_bad_key_json_test_gives_no_token(fresh: TestClient) -> None:
    data = html_post(
        fresh, "/setup/test-model", {"provider": "openrouter", "model": "m", "api_key": "sk-bad"}
    ).json()
    assert data["ok"] is False and data["token"] == "" and "did not accept" in data["message"]


@pytest.mark.parametrize(
    "change",
    [{"model": "openai/gpt-4o"}, {"api_key": "sk-other"}, {"provider": "openai"}],
)
def test_token_bound_to_provider_model_key(fresh: TestClient, change: dict[str, str]) -> None:
    form = {"provider": "openrouter", "model": "openai/gpt-4o-mini", "api_key": SECRET}
    token = html_post(fresh, "/setup/test-model", form).json()["token"]
    resp = html_post(fresh, "/setup", {"step": "model", **form, **change, "model_token": token})
    assert resp.status_code == 400


def test_expired_or_forged_token_rejected(
    fresh: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = fresh.app.state.store
    token = make_token(store, "openrouter", "m", SECRET)
    assert check.token_ok(store, token, "openrouter", "m", SECRET)
    # Forge by changing the last hex digit. (Always to a DIFFERENT digit: replacing it with a
    # fixed "0" left the token unchanged 1 time in 16, which was the old flaky failure.)
    forged = token[:-1] + ("1" if token[-1] == "0" else "0")
    assert forged != token
    assert not check.token_ok(store, forged, "openrouter", "m", SECRET)
    monkeypatch.setattr(time, "time", lambda: int(token.split(".")[0]) + check.TOKEN_TTL_S + 1)
    assert not check.token_ok(store, token, "openrouter", "m", SECRET)


def test_stub_needs_no_test(fresh: TestClient) -> None:
    resp = html_post(fresh, "/setup", {"step": "model", "provider": "stub", "model": "stub"})
    assert resp.status_code == 303


# --- 2. key field ---------------------------------------------------------------------------


def test_no_js_test_keeps_key_in_field_and_enables_save(fresh: TestClient) -> None:
    form = {"step": "model", "action": "test", "provider": "openrouter", "model": "m"}
    page = html_post(fresh, "/setup", {**form, "api_key": SECRET}).text
    assert f"name=api_key type=password value='{SECRET}'" in page
    assert page.count(SECRET) == 1  # only inside the password input
    assert "disabled" not in _save_button(page)
    assert "aria-label='Show key'" in page and "aria-pressed=false" in page


def test_key_never_logged(fresh: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        html_post(
            fresh, "/setup/test-model", {"provider": "openrouter", "model": "m", "api_key": SECRET}
        )
        html_post(
            fresh,
            "/setup/test-model",
            {"provider": "openrouter", "model": "m", "api_key": "sk-bad"},
        )
    assert SECRET not in caplog.text
    assert all(SECRET not in str(row) for row in fresh.app.state.store.activity())


def test_admin_tab_masks_saved_key_and_gates_changes(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(c)
    store = c.app.state.store
    store.set_setting("llm_provider", "openrouter")  # the saved key belongs to OpenRouter
    store.set_setting("llm_model", "a/b")
    store.put_secret("LLM_API_KEY", SECRET)
    html_post(c, "/admin/login", {"username": "admin", "password": "abcdefghijkl"})
    page = c.get("/admin").text
    assert SECRET not in page
    assert "placeholder='******'" in page and "data-model-gate" in page
    # Untested change: not saved, sent back to the Model tab with the gate message.
    resp = html_post(c, "/admin/settings", {"provider": "openrouter", "model": "x/y"})
    assert "untested=1" in resp.headers["location"]
    assert store.get_setting("llm_model") == "a/b"
    token = html_post(c, "/admin/test-model", {"provider": "openrouter", "model": "x/y"}).json()[
        "token"
    ]
    html_post(
        c, "/admin/settings", {"provider": "openrouter", "model": "x/y", "model_token": token}
    )
    assert saved_peer(store) == "openrouter" and store.get_setting("llm_model") == "x/y"
    assert store.get_secret("LLM_API_KEY") == SECRET  # blank key field keeps the saved key
    # Unchanged provider + model passes without a new test.
    resp = html_post(
        c, "/admin/settings", {"provider": "openrouter", "model": "x/y", "spend_cap": "9"}
    )
    assert resp.headers["location"] == "/admin" and store.get_setting("spend_cap") == "9"


def test_admin_test_model_needs_admin(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(c)
    resp = html_post(c, "/admin/test-model", {"provider": "openrouter", "model": "m"})
    assert resp.status_code == 404


# --- 3. provider peers + migration ----------------------------------------------------------


def test_provider_peers_in_order(fresh: TestClient) -> None:
    page = fresh.get("/setup").text
    assert "<label for=provider>Select model provider</label>" in page
    assert "<label for=model-pick>Choose a model</label>" in page
    assert "<label for=model>Model id</label>" in page
    values = re.findall(
        r"<option value='([a-z_]+)'", page.split("id=provider")[1].split("</select>")[0]
    )
    assert values == ["openrouter", "openai", "anthropic", "xai", "stub"]
    assert tuple(values) == PEER_IDS
    assert "Test model (stub, for testing only" in page


@pytest.mark.parametrize(
    ("provider", "preset", "peer"),
    [
        ("openai_compat", "openrouter", "openrouter"),
        ("openai_compat", "openai", "openai"),
        ("openai_compat", "xai", "xai"),
        ("openai_compat", None, "openrouter"),
        ("anthropic", "openrouter", "anthropic"),
        ("stub", None, "stub"),
        ("nonsense", None, "stub"),
    ],
)
def test_legacy_settings_map_to_peers(provider: str, preset: str | None, peer: str) -> None:
    assert normalize(provider, preset) == peer


def test_legacy_saved_settings_still_chat(tmp_path: Path, net: list[Any]) -> None:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(c)
    store = c.app.state.store
    store.set_setting("llm_provider", "openai_compat")  # 0.2.0-era saved values
    store.set_setting("llm_preset", "xai")
    store.set_setting("llm_model", "grok-2")
    store.put_secret("LLM_API_KEY", SECRET)
    resp = c.post("/", data={"text": "hi"}, headers={"Accept": "application/json"})
    assert resp.json()["text"] == "pong" and resp.json()["error"] == ""
    assert net[-1].full_url.startswith("https://api.x.ai/")
    assert adapter_spec("anthropic", "k")[0] == "anthropic"


# --- 4a. chat window --------------------------------------------------------------------------


def test_chat_markup_left_right_avatars_and_composer(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(c)
    c.post("/", data={"text": "hello"})
    page = c.get("/").text
    assert "<li class='msg you'>" in page and "<li class='msg bot'>" in page
    assert "src=/static/brand/gvs-mark.png" in page and "user-avatar" in page
    assert "<textarea id=text name=text" in page and "Shift+Enter" in page
    assert "id=tpl-thinking" in page and "Bot is thinking" in page
    assert "<form method=post class=composer" in page  # no-JS fallback
    assert c.get("/static/brand/gvs-mark.png").status_code == 200


def test_chat_json_post_saves_and_returns_reply(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(c)
    resp = c.post("/", data={"text": "hi"}, headers={"Accept": "application/json"})
    assert resp.status_code == 200 and resp.json()["error"] == ""
    assert "hi" in c.get("/").text


def test_bot_js_has_gate_and_chat_handlers() -> None:
    js = (Path(__file__).resolve().parents[1] / "core/ui/bot.js").read_text()
    for needle in ("bindModelGate", "bindChat", 'e.key === "Enter" && !e.shiftKey', "tpl-thinking"):
        assert needle in js


# --- live-found fixes ---------------------------------------------------------------------


def test_tool_names_are_wire_safe_and_mapped_back(
    net: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.llm.base import Message
    from core.llm.openai_compat import OpenAICompatAdapter, wire_name

    assert wire_name("clock.now") == "clock__now" and wire_name("email.send") == "email__send"
    sent: list[Any] = []

    def fake(request: urllib.request.Request, timeout: int | None = None) -> FakeResponse:
        sent.append(json.loads(request.data))  # type: ignore[arg-type]
        call = {"function": {"name": "clock__now", "arguments": "{}"}}
        body = {"choices": [{"message": {"content": "", "tool_calls": [call]}}], "usage": {}}
        return FakeResponse(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    adapter = OpenAICompatAdapter("openrouter", api_key="k")
    msgs = [
        Message("user", "time?"),
        Message("assistant", "tool clock.now"),
        Message("tool", "9:00"),
    ]
    reply = adapter.chat(msgs, [{"name": "clock.now", "schema": {}}], "m")
    assert reply.tool_calls[0]["name"] == "clock.now"
    names = [t["function"]["name"] for t in sent[0]["tools"]]
    assert names == ["clock__now"]
    assert all(m["role"] != "tool" for m in sent[0]["messages"])


def test_http_400_points_at_model_id() -> None:
    import urllib.error

    err = urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b""))  # type: ignore[arg-type]
    assert "Check that the model id 'x/y' exists" in check.setup_message(err, "OpenRouter", "x/y")


def test_out_of_credit_400_is_billing() -> None:
    import urllib.error

    body = b'{"error":{"message":"Your credit balance is too low to access the API."}}'
    err = urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(body))  # type: ignore[arg-type]
    assert check.classify(err) == ("billing", 400)
    assert "out of credit" in check.setup_message(err, "Claude (Anthropic)", "m")
    assert "out of credit" in check.chat_message("billing", is_admin=True)
