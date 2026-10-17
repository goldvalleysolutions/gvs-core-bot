"""Stub adapter: the default. $0, no network. PR 2 adds canned tool calls."""

from __future__ import annotations

from typing import Any

from core.llm.base import Message, Reply, Usage

ADAPTER_NAME = "stub"


class StubAdapter:
    name = ADAPTER_NAME

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str = "") -> Reply:
        last = next((m.content for m in reversed(messages) if m.role == "user"), "")
        return Reply(text=f"(stub) You said: {last}" if last else "(stub) Hello!")

    def list_models(self) -> list[str]:
        return ["stub"]

    def cost(self, usage: Usage) -> float:
        return 0.0
