"""OpenAI-compatible adapter (OpenRouter, OpenAI, xAI) via stdlib HTTP. CI mocks urlopen."""

from __future__ import annotations

import hashlib
import json
import logging
import urllib.request
from typing import Any

from core.llm.base import Message, Reply, Usage
from core.llm.limits import resolve_max_tokens

log = logging.getLogger(__name__)

ADAPTER_NAME = "openai_compat"
BASE_URLS: dict[str, str] = {
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "xai": "https://api.x.ai/v1",
}
CURATED_MODELS: dict[str, list[str]] = {
    "openrouter": ["openai/gpt-4o-mini", "openai/gpt-4o", "x-ai/grok-2"],
    "openai": ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
    "xai": ["grok-4", "grok-3-mini", "grok-2"],
}
DEFAULT_TIMEOUT_S = 30
DEFAULT_PRICE = (0.15, 0.60)  # USD / 1M in, out


MAX_TOOL_NAME = 64  # OpenAI and Anthropic both cap tool names at 64 chars


def wire_name(name: str) -> str:
    """Tool names like ``clock.now`` break the pattern ``^[a-zA-Z0-9_-]{1,64}$``.

    Over-long names are cut and suffixed with a short hash so they stay unique."""
    safe = "".join(c if c.isalnum() or c in "_-" else "__" for c in name)
    if len(safe) <= MAX_TOOL_NAME:
        return safe
    digest = hashlib.sha256(name.encode()).hexdigest()[:8]
    return f"{safe[: MAX_TOOL_NAME - 9]}_{digest}"


def wire_names(tools: list[dict[str, Any]]) -> dict[str, str]:
    """``{wire name: tool name}``; two tools that map to one wire name fail loudly."""
    names: dict[str, str] = {}
    for t in tools:
        wire = wire_name(t["name"])
        if wire in names and names[wire] != t["name"]:
            raise ValueError(
                f"tool names {names[wire]!r} and {t['name']!r} both become {wire!r} on the wire"
            )
        names[wire] = t["name"]
    return names


def _wire_message(m: Message) -> dict[str, Any]:
    # The loop keeps tool results as plain ``tool`` turns without tool_call ids; the
    # OpenAI format rejects those, so they go back to the model as user-side context.
    if m.role == "tool":
        return {"role": "user", "content": f"[tool result] {m.content}"}
    if m.role == "assistant" and not m.content and m.tool_calls:
        # The loop stores "" when the model only called tools; keep a readable turn.
        names = ", ".join(str(c.get("name", "")) for c in m.tool_calls)
        return {"role": "assistant", "content": f"tool {names}"}
    return {"role": m.role, "content": m.content}


class OpenAICompatAdapter:
    name = ADAPTER_NAME

    def __init__(
        self, base_url: str = "openrouter", api_key: str = "", max_tokens: int | None = None
    ):
        self.preset = base_url if base_url in BASE_URLS else "custom"
        self.base_url = BASE_URLS.get(base_url, base_url).rstrip("/")
        if not self.base_url.startswith(("https://", "http://")):
            raise ValueError(f"base_url must be http(s): {self.base_url!r}")
        self.api_key = api_key
        self.max_tokens = resolve_max_tokens(max_tokens)

    def _request(self, path: str, body: dict[str, Any] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310
            f"{self.base_url}{path}",
            data=data,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="GET" if body is None else "POST",
        )
        with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT_S) as resp:  # noqa: S310
            return json.load(resp)

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str) -> Reply:
        if not self.api_key or not model:
            raise ValueError("openai_compat needs an api_key and a model")
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "messages": [_wire_message(m) for m in messages],
        }
        names = wire_names(tools)
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": wire_name(t["name"]),
                        "parameters": t.get("schema") or {"type": "object", "properties": {}},
                    },
                }
                for t in tools
            ]
        data = self._request("/chat/completions", body)
        usage = data.get("usage") or {}
        cost = usage.get("cost")
        choice = data["choices"][0]
        message = choice["message"]
        if choice.get("finish_reason") == "length":
            log.warning(
                "%s reply hit the max_tokens limit (%d); output truncated",
                self.preset,
                self.max_tokens,
            )
        calls = []
        for item in message.get("tool_calls") or []:
            fn = item.get("function") or {}
            args = fn.get("arguments") or "{}"
            wire = fn.get("name", "")
            calls.append({"name": names.get(wire, wire), "args": json.loads(args) if args else {}})
        return Reply(
            text=message.get("content") or "",
            tool_calls=calls,
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens", 0)),
                output_tokens=int(usage.get("completion_tokens", 0)),
                cost_usd=float(cost) if cost is not None else None,
            ),
        )

    def list_models(self) -> list[str]:
        fallback = CURATED_MODELS.get(self.preset, CURATED_MODELS["openrouter"])
        if not self.api_key:
            return list(fallback)
        try:
            data = self._request("/models")
            ids = [m["id"] for m in data.get("data", []) if "id" in m]
            return ids or list(fallback)
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            return list(fallback)

    def cost(self, usage: Usage) -> float:
        if usage.cost_usd is not None:
            return usage.cost_usd
        inn, out = DEFAULT_PRICE
        return (usage.input_tokens * inn + usage.output_tokens * out) / 1_000_000
