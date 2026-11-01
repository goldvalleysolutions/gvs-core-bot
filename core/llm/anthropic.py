"""Native Anthropic Messages API adapter. CI mocks urlopen; no live calls."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from core.llm.base import Message, Reply, Usage

ADAPTER_NAME = "anthropic"
BASE_URL = "https://api.anthropic.com/v1"
# Current IDs per https://platform.claude.com/docs/en/about-claude/models/overview
# (checked 2026-11-01). First entry is the fallback default.
CURATED_MODELS = [
    "claude-sonnet-5-5",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-haiku-5-5",
    "claude-haiku-4-5",
    "claude-sonnet-4-5",  # retires 2026-11-30 per Anthropic deprecations page
]
DEFAULT_TIMEOUT_S = 30
DEFAULT_PRICE = (3.0, 15.0)


class AnthropicAdapter:
    name = ADAPTER_NAME

    def __init__(self, api_key: str = "", max_tokens: int = 256) -> None:
        self.api_key = api_key
        self.max_tokens = max_tokens
        self.base_url = BASE_URL

    def _request(self, path: str, body: dict[str, Any] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310
            f"{self.base_url}{path}",
            data=data,
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            method="GET" if body is None else "POST",
        )
        with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT_S) as resp:  # noqa: S310
            return json.load(resp)

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str) -> Reply:
        if not self.api_key or not model:
            raise ValueError("anthropic needs an api_key and a model")
        system = next((m.content for m in messages if m.role == "system"), None)
        converted = []
        for message in messages:
            if message.role == "system":
                continue
            role = "assistant" if message.role == "assistant" else "user"
            converted.append({"role": role, "content": message.content})
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "messages": converted,
        }
        if system:
            body["system"] = system
        data = self._request("/messages", body)
        usage = data.get("usage") or {}
        text = "".join(
            b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"
        )
        in_tok = int(usage.get("input_tokens", 0))
        out_tok = int(usage.get("output_tokens", 0))
        return Reply(text=text, usage=Usage(in_tok, out_tok))

    def list_models(self) -> list[str]:
        if not self.api_key:
            return list(CURATED_MODELS)
        try:
            data = self._request("/models")
            ids = [m["id"] for m in data.get("data", []) if "id" in m]
            return ids or list(CURATED_MODELS)
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            return list(CURATED_MODELS)

    def cost(self, usage: Usage) -> float:
        if usage.cost_usd is not None:
            return usage.cost_usd
        inn, out = DEFAULT_PRICE
        return (usage.input_tokens * inn + usage.output_tokens * out) / 1_000_000
