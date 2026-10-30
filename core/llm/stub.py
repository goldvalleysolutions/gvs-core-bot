"""Stub adapter: the default. $0, no network. Understands ``CALL name {json}`` for tests."""

from __future__ import annotations

import json
from typing import Any

from core.llm.base import Message, Reply, Usage

ADAPTER_NAME = "stub"


class StubAdapter:
    name = ADAPTER_NAME

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str = "") -> Reply:
        last = next((m.content for m in reversed(messages) if m.role == "user"), "")
        system = next((m.content for m in messages if m.role == "system"), "")
        if messages and messages[-1].role == "tool":
            # One CALL per user turn: after the tool runs, echo its result.
            return Reply(text=f"(stub) {messages[-1].content}")
        if last.startswith("CALL "):
            rest = last[5:]
            name, _, raw = rest.partition(" ")
            args = json.loads(raw) if raw else {}
            return Reply(text="", tool_calls=[{"name": name, "args": args}])
        if "who are you" in last.lower():
            return Reply(text=system[:800] or "(stub) Hello!")
        if "name" in last.lower() and "User facts:" in system:
            return Reply(text=system[system.index("User facts:") :][:400])
        return Reply(text=f"(stub) You said: {last}" if last else "(stub) Hello!")

    def list_models(self) -> list[str]:
        return ["stub"]

    def cost(self, usage: Usage) -> float:
        return 0.0
