"""OpenAI-compatible adapter: one implementation for every vendor that speaks the
Chat Completions API, picked by ``base_url`` (presets: OpenRouter, OpenAI, xAI Grok).

PR 1 has a minimal, stdlib-only ``chat()`` (no SDK), exercised only with mocked HTTP in
tests; tools, retries, the model list and pricing arrive in PR 2. The API key is entered
by the user on ``/setup`` and passed in from ``/data`` (never from CI, env files or the image).
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from core.llm.base import Message, Reply, Usage

ADAPTER_NAME = "openai_compat"
BASE_URLS: dict[str, str] = {
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "xai": "https://api.x.ai/v1",
}
DEFAULT_TIMEOUT_S = 30


class OpenAICompatAdapter:
    name = ADAPTER_NAME

    def __init__(self, base_url: str = "openrouter", api_key: str = "", max_tokens: int = 256):
        self.base_url = BASE_URLS.get(base_url, base_url).rstrip("/")
        if not self.base_url.startswith(("https://", "http://")):
            raise ValueError(f"base_url must be http(s): {self.base_url!r}")
        self.api_key = api_key
        self.max_tokens = max_tokens

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str) -> Reply:
        if not self.api_key or not model:
            raise ValueError("openai_compat needs an api_key and a model")
        body = {
            "model": model,
            "max_tokens": self.max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        request = urllib.request.Request(  # noqa: S310 - scheme checked in __init__
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT_S) as resp:  # noqa: S310
            data = json.load(resp)
        usage = data.get("usage") or {}
        cost = usage.get("cost")
        return Reply(
            text=data["choices"][0]["message"].get("content") or "",
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens", 0)),
                output_tokens=int(usage.get("completion_tokens", 0)),
                cost_usd=float(cost) if cost is not None else None,
            ),
        )

    def list_models(self) -> list[str]:
        raise NotImplementedError("model picker arrives in PR 2")

    def cost(self, usage: Usage) -> float:
        if usage.cost_usd is not None:
            return usage.cost_usd
        raise NotImplementedError("price table arrives in PR 2")
