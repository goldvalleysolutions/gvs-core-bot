"""Native Anthropic Messages API adapter. CI mocks urlopen; no live calls."""

from __future__ import annotations

import json
import logging
import urllib.request
from typing import Any

from core.llm.base import Message, Reply, Usage
from core.llm.limits import resolve_max_tokens
from core.llm.openai_compat import wire_name, wire_names

log = logging.getLogger(__name__)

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


def _wire_tool(tool: dict[str, Any]) -> dict[str, Any]:
    """Core tool schema -> Anthropic ``{name, description, input_schema}``."""
    from core.tools.registry import get_spec

    spec = get_spec(tool["name"])
    words = tool["name"].replace(".", " ").replace("_", " ")
    description = tool.get("description") or (spec.label if spec and spec.label else "")
    schema = dict(tool.get("schema") or {})
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    return {
        "name": wire_name(tool["name"]),  # Anthropic names: ^[a-zA-Z0-9_-]{1,64}$
        "description": description or f"Tool {tool['name']} ({words})",
        "input_schema": schema,
    }


def _wire_messages(messages: list[Message]) -> list[dict[str, Any]]:
    """Core turns -> Anthropic turns: tool calls as ``tool_use`` blocks, results as
    ``tool_result`` blocks in a user turn (matched by id). Same-role turns are merged.

    A tool turn becomes a ``tool_result`` only when its id matches a ``tool_use`` sent in
    the assistant turn just before it; otherwise it is plain text, so the API never sees
    an unpaired result."""
    out: list[dict[str, Any]] = []
    open_ids: set[str] = set()  # tool_use ids still waiting for their result
    for m in messages:
        if m.role == "system":
            continue
        blocks: list[dict[str, Any]]
        if m.role == "assistant" and m.tool_calls and all(c.get("id") for c in m.tool_calls):
            role = "assistant"
            blocks = [{"type": "text", "text": m.content}] if m.content else []
            blocks += [
                {
                    "type": "tool_use",
                    "id": c["id"],
                    "name": wire_name(str(c.get("name", ""))),
                    "input": c.get("args") or {},
                }
                for c in m.tool_calls
            ]
            open_ids = {str(c["id"]) for c in m.tool_calls}
        elif m.role == "tool" and m.tool_call_id and m.tool_call_id in open_ids:
            role = "user"
            open_ids.discard(m.tool_call_id)
            blocks = [{"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}]
        elif m.role == "tool":  # no id, or no matching tool_use: plain context
            role, blocks = "user", [{"type": "text", "text": f"[tool result] {m.content}"}]
        else:
            role = "assistant" if m.role == "assistant" else "user"
            text = m.content
            if not text and m.tool_calls:
                text = "tool " + ", ".join(str(c.get("name", "")) for c in m.tool_calls)
            blocks = [{"type": "text", "text": text or "(empty)"}]
            open_ids = set()
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": blocks})
    for turn in out:  # tool_result blocks must come first in a user turn
        turn["content"].sort(key=lambda b: b.get("type") != "tool_result")
    return out


class AnthropicAdapter:
    name = ADAPTER_NAME

    def __init__(self, api_key: str = "", max_tokens: int | None = None) -> None:
        self.api_key = api_key
        self.max_tokens = resolve_max_tokens(max_tokens)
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
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "messages": _wire_messages(messages),
        }
        if system:
            body["system"] = system
        names = wire_names(tools)
        if tools:
            body["tools"] = [_wire_tool(t) for t in tools]
        data = self._request("/messages", body)
        usage = data.get("usage") or {}
        text_parts: list[str] = []
        calls: list[dict[str, Any]] = []
        for block in data.get("content") or []:
            kind = block.get("type")
            if kind == "text":
                text_parts.append(block.get("text", ""))
            elif kind == "tool_use":
                wire = block.get("name", "")
                calls.append(
                    {
                        "id": block.get("id", ""),
                        "name": names.get(wire, wire),
                        "args": block.get("input") or {},
                    }
                )
        # stop_reason "tool_use" means the calls above are complete; "max_tokens" can cut
        # a tool_use off mid-way, so only calls the API returned whole are kept (above).
        if data.get("stop_reason") == "max_tokens":
            log.warning(
                "anthropic reply hit the max_tokens limit (%d); output truncated", self.max_tokens
            )
        in_tok = int(usage.get("input_tokens", 0))
        out_tok = int(usage.get("output_tokens", 0))
        return Reply(text="".join(text_parts), tool_calls=calls, usage=Usage(in_tok, out_tok))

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
