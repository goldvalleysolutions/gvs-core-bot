"""Anthropic adapter tool use: tools sent, tool_use parsed, tool_result round-trips.

No network: ``urllib.request.urlopen`` is replaced by a fake transport that records each
request body and replays canned Messages API responses.
"""

from __future__ import annotations

import io
import itertools
import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from core.llm.anthropic import AnthropicAdapter
from core.llm.base import Message
from core.loop.agent import _turn
from tests.conftest import SAMPLE_BOT, app_client, complete_setup

TOOLS = [
    {"name": "clock.now", "schema": {}, "kind": "read"},
    {
        "name": "search_manuals",
        "schema": {"type": "object", "properties": {"q": {"type": "string"}}},
        "kind": "read",
    },
]


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _fake(monkeypatch: pytest.MonkeyPatch, replies: list[dict[str, Any]]) -> list[dict]:
    bodies: list[dict] = []

    def urlopen(request: urllib.request.Request, timeout: int) -> _Resp:
        assert request.full_url == "https://api.anthropic.com/v1/messages"
        bodies.append(json.loads(request.data))  # type: ignore[arg-type]
        return _Resp(json.dumps(replies[len(bodies) - 1]).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return bodies


TOOL_USE = {
    "stop_reason": "tool_use",
    "content": [
        {"type": "text", "text": "Let me check the clock."},
        {"type": "tool_use", "id": "toolu_01", "name": "clock__now", "input": {}},
    ],
    "usage": {"input_tokens": 20, "output_tokens": 5},
}
FINAL = {
    "stop_reason": "end_turn",
    "content": [{"type": "text", "text": "It is noon."}],
    "usage": {"input_tokens": 30, "output_tokens": 4},
}


def test_request_includes_tools_in_anthropic_format(monkeypatch: pytest.MonkeyPatch) -> None:
    bodies = _fake(monkeypatch, [FINAL])
    AnthropicAdapter(api_key="k").chat(
        [Message("system", "sys"), Message("user", "time?")], TOOLS, "claude-haiku-5-5"
    )
    tools = bodies[0]["tools"]
    assert [t["name"] for t in tools] == ["clock__now", "search_manuals"]
    for t in tools:
        assert set(t) == {"name", "description", "input_schema"}
        assert t["description"]
        assert t["input_schema"]["type"] == "object"
    assert tools[1]["input_schema"]["properties"] == {"q": {"type": "string"}}


def test_no_tools_key_without_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    bodies = _fake(monkeypatch, [FINAL])
    AnthropicAdapter(api_key="k").chat([Message("user", "hi")], [], "m")
    assert "tools" not in bodies[0]


def test_mixed_text_and_tool_use_is_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake(monkeypatch, [TOOL_USE])
    reply = AnthropicAdapter(api_key="k").chat([Message("user", "time?")], TOOLS, "m")
    assert reply.text == "Let me check the clock."
    assert reply.tool_calls == [{"id": "toolu_01", "name": "clock.now", "args": {}}]
    assert reply.usage.input_tokens == 20


def test_loop_round_trips_tool_result(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    bodies = _fake(monkeypatch, [TOOL_USE, FINAL])
    events: list[dict] = []
    out = _turn(
        store,
        "what time is it? use your tool",
        "visitor",
        ["clock.now"],
        "visitor",
        "chat",
        "anthropic",
        "claude-haiku-5-5",
        {"api_key": "k"},
        False,
        events.append,
    )
    assert out["text"] == "It is noon."
    assert any(e["type"] == "tool" and e["status"] == "done" for e in events)
    second = bodies[1]["messages"]
    assistant, result = second[-2], second[-1]
    assert assistant["role"] == "assistant"
    assert {"type": "text", "text": "Let me check the clock."} in assistant["content"]
    use = [b for b in assistant["content"] if b["type"] == "tool_use"]
    assert use == [{"type": "tool_use", "id": "toolu_01", "name": "clock__now", "input": {}}]
    assert result["role"] == "user"
    assert result["content"][0]["type"] == "tool_result"
    assert result["content"][0]["tool_use_id"] == "toolu_01"
    assert result["content"][0]["content"]  # the clock's output
    roles = [m["role"] for m in second]
    assert all(a != b for a, b in itertools.pairwise(roles))


def test_tool_turn_without_id_falls_back_to_text() -> None:
    from core.llm.anthropic import _wire_messages

    wire = _wire_messages(
        [Message("user", "x"), Message("assistant", "tool clock.now"), Message("tool", "12:00")]
    )
    assert wire[-1] == {
        "role": "user",
        "content": [{"type": "text", "text": "[tool result] 12:00"}],
    }
