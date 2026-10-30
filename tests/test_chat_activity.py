"""PR B: live activity steps over SSE. Stub model drives tool calls; no network."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.loop.agent import run_turn
from core.tools.registry import describe
from tests.conftest import SAMPLE_BOT, complete_setup, make_settings

SSE = {"Accept": "text/event-stream"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: Any, timeout: int | None = None) -> Any:
        raise AssertionError("unexpected network call")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    complete_setup(c)
    return c


def frames(text: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in text.split("\n\n"):
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data += line[6:]
        if name:
            out.append((name, json.loads(data)))
    return out


def test_describe_uses_metadata_and_never_values(client: TestClient) -> None:
    hours = describe("hours.today", {})
    assert hours == {"label": "Checking business hours", "detail": "", "kind": "read"}
    mail = describe(
        "email.send", {"to": "jane@example.com, bob@example.com", "subject": "s", "body": "b"}
    )
    assert mail["label"] == "Sending email" and mail["detail"] == "to 2 recipients"
    assert describe("notes", {"text": "my SSN is 123"})["detail"] == "saving a note"
    unknown = describe("crm.lookup", {"email": "jane@example.com", "token": "sk-secret"})
    assert unknown["label"] == "Using crm lookup" and unknown["detail"] == "with email, token"
    for d in (mail, unknown):
        assert "jane@" not in json.dumps(d) and "sk-secret" not in json.dumps(d)


def test_stream_shows_tool_steps_then_reply(client: TestClient) -> None:
    resp = client.post("/", data={"text": "CALL hours.today {}"}, headers=SSE)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = frames(resp.text)
    steps = [d for n, d in events if n == "step"]
    assert steps[0]["type"] == "thinking"
    tool = [s for s in steps if s["type"] == "tool"]
    assert [s["status"] for s in tool] == ["running", "done"]
    assert tool[0]["label"] == "Checking business hours" and tool[0]["kind"] == "read"
    name, reply = events[-1]
    assert name == "reply" and reply["error"] == ""
    assert client.app.state.store.recent_messages(client.cookies.get("gvs_uid") or "visitor")


def test_stream_never_leaks_args_or_results(client: TestClient) -> None:
    secret_args = {"to": "jane@example.com", "subject": "Private", "body": "card 4111"}
    text = "CALL email.send " + json.dumps(secret_args)
    resp = client.post("/", data={"text": text}, headers=SSE)
    steps = [d for n, d in frames(resp.text) if n == "step"]
    blob = json.dumps(steps)
    assert "Sending email" in blob and "to 1 recipient" in blob
    for value in ("jane@example.com", "Private", "card 4111"):
        assert value not in blob


def test_blocked_tool_step_is_marked(client: TestClient) -> None:
    resp = client.post("/", data={"text": "CALL web.browse {}"}, headers=SSE)
    tool = [d for n, d in frames(resp.text) if n == "step" and d["type"] == "tool"]
    assert tool[-1]["status"] == "blocked"


def test_stream_adapter_error_is_friendly(client: TestClient) -> None:
    store = client.app.state.store
    store.set_setting("llm_provider", "openrouter")
    store.set_setting("llm_model", "m")  # no key: config error, no network
    events = frames(client.post("/", data={"text": "hi"}, headers=SSE).text)
    name, reply = events[-1]
    assert name == "reply" and reply["error"] == "config" and "isn't set up" in reply["text"]


def test_non_streaming_fallbacks_still_work(client: TestClient) -> None:
    data = client.post(
        "/", data={"text": "CALL hours.today {}"}, headers={"Accept": "application/json"}
    )
    assert data.json()["error"] == ""
    page = client.post("/", data={"text": "plain form"})
    assert page.status_code == 200 and "plain form" in page.text


def test_broken_listener_never_breaks_turn(client: TestClient) -> None:
    def boom(event: dict[str, Any]) -> None:
        raise RuntimeError("listener down")

    store = client.app.state.store
    out = run_turn(store, "CALL hours.today {}", "u1", ["hours.today"], on_event=boom)
    assert "error" not in out


def test_page_has_activity_markup_and_js() -> None:
    js = (Path(__file__).resolve().parents[1] / "core/ui/bot.js").read_text()
    for needle in ("text/event-stream", "readEvents", "Show steps (", "showStep"):
        assert needle in js
    from core.ui.chat import chat_window

    html = chat_window([])
    assert "class=activity" in html and "thinking-label" in html
