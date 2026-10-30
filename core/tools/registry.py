"""Tool registry: decorator, allowlist gate, built-in and bot tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

ENTRY_POINT_GROUP = "gvs_bot_core.tools"
BUILTIN_TOOLS: tuple[str, ...] = ("clock.now", "notes", "email.send")
KINDS = ("read", "action")


@dataclass
class ToolSpec:
    name: str
    fn: Callable[..., Any]
    schema: dict[str, Any] = field(default_factory=dict)
    kind: str = "action"
    expose: tuple[str, ...] = ("chat",)


_REGISTRY: dict[str, ToolSpec] = {}


def tool(
    name: str,
    schema: dict[str, Any] | None = None,
    kind: str = "action",
    expose: list[str] | tuple[str, ...] = ("chat",),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a tool. ``kind`` is ``read`` or ``action`` (AC-29)."""

    if kind not in KINDS:
        raise ValueError(f"kind must be read or action, not {kind!r}")

    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        if name in _REGISTRY:
            raise ValueError(f"tool '{name}' is already registered")
        _REGISTRY[name] = ToolSpec(name, fn, schema or {}, kind, tuple(expose))
        return fn

    return register


def registered() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def get_spec(name: str) -> ToolSpec | None:
    return _REGISTRY.get(name)


def schemas_for(names: list[str]) -> list[dict[str, Any]]:
    out = []
    for name in names:
        spec = _REGISTRY.get(name)
        if spec:
            out.append({"name": name, "schema": spec.schema, "kind": spec.kind})
    return out


def reset() -> None:
    """Tests only: drop non-builtin registrations after importing extra tools."""
    keep = {n: s for n, s in _REGISTRY.items() if n in BUILTIN_TOOLS}
    _REGISTRY.clear()
    _REGISTRY.update(keep)


class Blocked(ValueError):
    """The tool is not on the bot allowlist."""


def call(
    name: str,
    args: dict[str, Any],
    allowed: list[str],
    store: Any,
    actor: str,
    source: str = "chat",
) -> str:
    if name not in allowed:
        store.log(actor, "tool_call", f"tool={name} reason=not_allowed", source=source)
        if name == "email.send":
            raise Blocked("email is not available for this bot")
        raise Blocked(f"tool '{name}' is not allowed")
    spec = _REGISTRY.get(name)
    if spec is None:
        store.log(actor, "tool_call", f"tool={name} reason=unknown", source=source)
        raise Blocked(f"tool '{name}' is not registered")
    result = spec.fn(store=store, actor=actor, source=source, **args)
    store.log(actor, "tool_call", f"tool={name} result=ok", source=source)
    return str(result)
