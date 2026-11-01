"""The ``LLMAdapter`` interface and the adapter registry.

``chat(messages, tools, model)`` returns one ``Reply`` (text and/or tool calls, plus
usage); ``list_models()`` feeds the model picker; ``cost(usage)`` feeds the spend cap.
The agent loop never needs to know which vendor answered.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

DEFAULT_ADAPTER = "stub"


@dataclass(frozen=True)
class Message:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str
    # Assistant turns that asked for tools carry the calls (``{"id", "name", "args"}``);
    # a ``tool`` turn carries the id of the call it answers. Both optional: adapters
    # that need ids (Anthropic's tool_use / tool_result) fall back to plain text without.
    tool_calls: tuple[dict[str, Any], ...] = ()
    tool_call_id: str = ""


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None  # set when the provider reports it (OpenRouter does)


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


@runtime_checkable
class LLMAdapter(Protocol):
    """What the agent loop calls. One implementation per module in ``core/llm/``."""

    name: str

    def chat(self, messages: list[Message], tools: list[dict[str, Any]], model: str) -> Reply: ...

    def list_models(self) -> list[str]: ...

    def cost(self, usage: Usage) -> float: ...


def adapter_names() -> tuple[str, ...]:
    return ("stub", "openai_compat", "anthropic")


def get_adapter(name: str = DEFAULT_ADAPTER, **options: Any) -> LLMAdapter:
    """Return an adapter by name. Unknown names fail loudly."""
    if name == "stub":
        from core.llm.stub import StubAdapter

        return StubAdapter()
    if name == "openai_compat":
        from core.llm.openai_compat import OpenAICompatAdapter

        return OpenAICompatAdapter(**options)
    if name in ("openrouter", "openai", "xai"):  # provider peers on the openai_compat adapter
        from core.llm.openai_compat import OpenAICompatAdapter

        return OpenAICompatAdapter(base_url=name, **options)
    if name == "anthropic":
        from core.llm.anthropic import AnthropicAdapter

        return AnthropicAdapter(**options)
    raise ValueError(f"unknown LLM adapter '{name}'; choose one of {', '.join(adapter_names())}")
