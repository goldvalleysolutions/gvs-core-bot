"""Native Anthropic Messages API adapter (placeholder; PR 2, mocked in CI)."""

from __future__ import annotations

from typing import Any

from core.llm.base import Message, Reply, Usage

ADAPTER_NAME = "anthropic"


class AnthropicAdapter:
    name = ADAPTER_NAME

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str) -> Reply:
        raise NotImplementedError("anthropic arrives in PR 2")

    def list_models(self) -> list[str]:
        raise NotImplementedError("anthropic arrives in PR 2")

    def cost(self, usage: Usage) -> float:
        raise NotImplementedError("anthropic arrives in PR 2")
