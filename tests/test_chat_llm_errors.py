"""Chat-turn adapter errors: friendly bot reply, never a 500, never the key, not saved.

All HTTP is mocked; any real ``urlopen`` call fails the test.
"""

from __future__ import annotations

import html
import io
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.services import ask
from tests.conftest import ACCEPT_JSON, SAMPLE_BOT, app_client, complete_setup, html_post

SECRET = "sk-test-SECRET-chat-never-echo-456"


class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: Any, timeout: int | None = None) -> Any:
        raise AssertionError(f"unexpected network call to {request.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def mock_net(monkeypatch: pytest.MonkeyPatch, mode: str, seen: list[Any] | None = None) -> None:
    def fake(request: urllib.request.Request, timeout: int | None = None) -> FakeResponse:
        if seen is not None:
            seen.append(request)
        url = request.full_url
        if mode.isdigit():
            raise urllib.error.HTTPError(url, int(mode), "err", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]
        if mode == "connect":
            raise urllib.error.URLError(ConnectionRefusedError("refused"))
        if mode == "timeout":
            raise TimeoutError("timed out")
        if mode == "weird":
            raise RuntimeError(f"boom {SECRET}")
        body = {"choices": [{"message": {"content": "pong"}}], "usage": {}}
        if "anthropic" in url:
            body = {"content": [{"type": "text", "text": "pong"}], "usage": {}}
        return FakeResponse(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    c = app_client(SAMPLE_BOT, data)
    complete_setup(c)
    return c


def configure(c: TestClient, provider: str, preset: str, model: str, key: str = SECRET) -> None:
    store = c.app.state.store
    store.set_setting("llm_provider", provider)
    store.set_setting("llm_preset", preset)
    store.set_setting("llm_model", model)
    if key:
        store.put_secret("LLM_API_KEY", key)


class Page:
    def __init__(self, resp: Any) -> None:
        self.status_code = resp.status_code
        self.text = html.unescape(resp.text)


def chat(c: TestClient, text: str = "hello there") -> Page:
    return Page(html_post(c, "/", {"text": text}))


def assistant_rows(c: TestClient) -> int:
    row = c.app.state.store.cx.execute(
        "SELECT COUNT(*) AS n FROM messages WHERE role='assistant'"
    ).fetchone()
    return int(row["n"])


CASES = [
    ("401", "auth", "didn't accept its key"),
    ("403", "auth", "didn't accept its key"),
    ("404", "model", "doesn't recognise the model"),
    ("429", "rate_limit", "busy or out of credit"),
    ("500", "http", "returned an error"),
    ("connect", "network", "couldn't reach its AI service"),
    ("timeout", "network", "couldn't reach its AI service"),
    ("weird", "unexpected", "Something went wrong"),
]


@pytest.mark.parametrize(("mode", "kind", "phrase"), CASES, ids=[c[0] for c in CASES])
def test_openrouter_chat_errors_are_friendly(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    kind: str,
    phrase: str,
) -> None:
    configure(client, "openai_compat", "openrouter", "openai/gpt-4o-mini")
    mock_net(monkeypatch, mode)
    before = assistant_rows(client)
    with caplog.at_level(logging.WARNING, logger="gvs.llm"):
        resp = chat(client, "what are your hours?")
    assert resp.status_code == 200
    assert "class='msg bot error' role=alert" in resp.text and phrase in resp.text
    assert "what are your hours?" in resp.text
    assert "Admin → Model" not in resp.text  # visitor, not admin
    assert SECRET not in resp.text and SECRET not in caplog.text
    assert f"kind={kind}" in caplog.text
    # Not persisted as a model reply.
    assert assistant_rows(client) == before
    assert "msg bot error" not in client.get("/").text
    logs = client.app.state.store.activity()
    assert any(r.get("action") == "llm_error" and SECRET not in str(r) for r in logs)


def test_missing_key_is_config_error(client: TestClient) -> None:
    configure(client, "openai_compat", "openrouter", "openai/gpt-4o-mini", key="")
    resp = chat(client)
    assert resp.status_code == 200
    assert "isn't set up yet" in resp.text


def test_admin_sees_where_to_fix(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(client, "openai_compat", "openrouter", "openai/gpt-4o-mini")
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    mock_net(monkeypatch, "401")
    resp = chat(client)
    assert "An admin can fix the key in Admin → Model." in resp.text
    assert "OpenRouter, HTTP 401" in resp.text
    assert SECRET not in resp.text


PROVIDERS = [
    ("openai_compat", "openai", "gpt-4o-mini", "api.openai.com", "OpenAI"),
    ("openai_compat", "xai", "grok-2", "api.x.ai", "xAI"),
    ("anthropic", "openrouter", "claude-sonnet-4-5", "api.anthropic.com", "Claude"),
]


@pytest.mark.parametrize(("provider", "preset", "model", "host", "who"), PROVIDERS)
def test_other_providers_bad_key(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    preset: str,
    model: str,
    host: str,
    who: str,
) -> None:
    configure(client, provider, preset, model)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    seen: list[Any] = []
    mock_net(monkeypatch, "401", seen)
    resp = chat(client)
    assert resp.status_code == 200
    assert "didn't accept its key" in resp.text and who in resp.text
    assert host in seen[0].full_url
    assert SECRET not in resp.text


def test_openrouter_ok_reply_is_saved(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(client, "openai_compat", "openrouter", "openai/gpt-4o-mini")
    mock_net(monkeypatch, "ok")
    before = assistant_rows(client)
    resp = chat(client)
    assert "pong" in resp.text and "bot error" not in resp.text
    assert assistant_rows(client) == before + 1


def test_stub_still_works(client: TestClient) -> None:
    configure(client, "stub", "openrouter", "stub", key="")
    before = assistant_rows(client)
    resp = chat(client, "hello stub")
    assert resp.status_code == 200 and "bot error" not in resp.text
    assert assistant_rows(client) == before + 1


def test_chat_json_ask_is_friendly(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(client, "openai_compat", "openrouter", "openai/gpt-4o-mini")
    mock_net(monkeypatch, "401")
    resp = client.post("/", data={"text": "hi"}, headers=ACCEPT_JSON)
    assert resp.status_code == 200
    body = resp.json()
    assert body["error"] == "auth" and "didn't accept its key" in body["text"]
    assert SECRET not in resp.text


def test_service_ask_used_by_mcp_is_friendly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(client, "anthropic", "", "claude-sonnet-4-5")
    mock_net(monkeypatch, "timeout")
    out = ask(client.app.state.store, "hi", user_key="mcp:t", actor="t", source="mcp")
    assert out["error"] == "network" and SECRET not in out["text"]
