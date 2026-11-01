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


# ---- Round 1: multi-tool, approvals, multi-step, pairing, wire names ----


def _use(*calls: tuple[str, str], text: str = "") -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "id": i, "name": n, "input": {}} for i, n in calls]
    return {"stop_reason": "tool_use", "content": content, "usage": {}}


def _run(tmp_path: Path, tools: list[str], approval: list[str] | None = None) -> dict:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    store.set_setting("approval_required", json.dumps(approval or []))
    return _turn(
        store,
        "go",
        "visitor",
        tools,
        "visitor",
        "chat",
        "anthropic",
        "claude-haiku-5-5",
        {"api_key": "k"},
        False,
        lambda e: None,
    )


def _results(turn: dict[str, Any]) -> list[tuple[str, str]]:
    return [(b["tool_use_id"], b["content"]) for b in turn["content"] if b["type"] == "tool_result"]


def _uses(turn: dict[str, Any]) -> list[str]:
    return [b["id"] for b in turn["content"] if b["type"] == "tool_use"]


def test_two_tool_uses_one_assistant_turn_two_results(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bodies = _fake(monkeypatch, [_use(("t1", "clock__now"), ("t2", "notes")), FINAL])
    out = _run(tmp_path, ["clock.now", "notes"])
    assert out["text"] == "It is noon."
    msgs = bodies[1]["messages"]
    assert msgs[-2]["role"] == "assistant" and _uses(msgs[-2]) == ["t1", "t2"]
    assert msgs[-1]["role"] == "user"
    assert [i for i, _ in _results(msgs[-1])] == ["t1", "t2"]
    assert len(msgs[-1]["content"]) == 2  # nothing but the two results


def test_approval_pending_ends_turn_with_approval_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bodies = _fake(monkeypatch, [_use(("n1", "notes"))])
    out = _run(tmp_path, ["clock.now", "notes"], approval=["notes"])
    assert len(bodies) == 1, "queued-only: no second model call"
    assert len(out["approvals"]) == 1 and out["approvals"][0]
    assert out["text"]  # the waiting reply


def test_mixed_approval_and_auto_run_pair_results(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bodies = _fake(monkeypatch, [_use(("n1", "notes"), ("c1", "clock__now")), FINAL])
    out = _run(tmp_path, ["clock.now", "notes"], approval=["notes"])
    assert len(out["approvals"]) == 1
    msgs = bodies[1]["messages"]
    assert _uses(msgs[-2]) == ["n1", "c1"]
    results = _results(msgs[-1])
    assert [i for i, _ in results] == ["n1", "c1"]
    assert "Approval requested" in results[0][1]
    assert results[1][1].endswith("Z")  # the clock ran


def test_multi_step_tool_use_then_tool_use_then_final(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bodies = _fake(
        monkeypatch,
        [_use(("a", "clock__now"), text="first"), _use(("b", "clock__now")), FINAL],
    )
    out = _run(tmp_path, ["clock.now"])
    assert out["text"] == "It is noon."
    msgs = bodies[2]["messages"]
    roles = [m["role"] for m in msgs]
    assert all(x != y for x, y in itertools.pairwise(roles))
    assert roles[-4:] == ["assistant", "user", "assistant", "user"]
    assert _uses(msgs[-4]) == ["a"] and [i for i, _ in _results(msgs[-3])] == ["a"]
    assert _uses(msgs[-2]) == ["b"] and [i for i, _ in _results(msgs[-1])] == ["b"]
    # the step-2 assistant turn had no text: only the tool_use block, no placeholder
    assert [b["type"] for b in msgs[-2]["content"]] == ["tool_use"]


def test_unpaired_tool_result_becomes_text() -> None:
    from core.llm.anthropic import _wire_messages

    wire = _wire_messages(
        [
            Message("user", "x"),
            Message("assistant", "", tool_calls=({"id": "a", "name": "clock.now"},)),
            Message("tool", "ok", tool_call_id="a"),
            Message("tool", "stray", tool_call_id="zzz"),  # no tool_use with this id
            Message("tool", "again", tool_call_id="a"),  # already answered
        ]
    )
    last = wire[-1]["content"]
    assert [b["type"] for b in last] == ["tool_result", "text", "text"]
    assert last[0]["tool_use_id"] == "a"
    assert last[1]["text"] == "[tool result] stray"
    # an assistant turn whose calls lack ids: plain text, and its results are text too
    wire = _wire_messages(
        [
            Message("user", "x"),
            Message("assistant", "", tool_calls=({"name": "clock.now"},)),
            Message("tool", "ok", tool_call_id="a"),
        ]
    )
    assert wire[1]["content"] == [{"type": "text", "text": "tool clock.now"}]
    assert wire[2]["content"][0]["type"] == "text"


def test_wire_name_collision_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.llm.openai_compat import wire_names

    with pytest.raises(ValueError, match="both become 'a__b'"):
        wire_names([{"name": "a.b"}, {"name": "a__b"}])
    _fake(monkeypatch, [FINAL])
    with pytest.raises(ValueError, match="on the wire"):
        AnthropicAdapter(api_key="k").chat(
            [Message("user", "x")], [{"name": "a.b"}, {"name": "a__b"}], "m"
        )


def test_wire_name_64_char_limit_with_hash() -> None:
    import re

    from core.llm.openai_compat import wire_name, wire_names

    long_a, long_b = "x" * 70 + ".alpha", "x" * 70 + ".beta"
    wa, wb = wire_name(long_a), wire_name(long_b)
    assert len(wa) == len(wb) == 64
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", wa)
    assert wa != wb and wire_name(long_a) == wa  # unique and stable
    assert wire_names([{"name": long_a}, {"name": long_b}]) == {wa: long_a, wb: long_b}
    assert wire_name("clock.now") == "clock__now"


def test_openai_compat_tool_only_assistant_turn_gets_placeholder() -> None:
    from core.llm.openai_compat import _wire_message

    m = Message("assistant", "", tool_calls=({"name": "clock.now"},))
    assert _wire_message(m) == {"role": "assistant", "content": "tool clock.now"}
