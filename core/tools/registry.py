"""Tool registry: decorator, allowlist gate, built-in and bot tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from core.tools.untrusted import tag

ENTRY_POINT_GROUP = "gvs_core_bot.tools"
BUILTIN_TOOLS: tuple[str, ...] = ("clock.now", "notes", "email.send")
KINDS = ("read", "action")


@dataclass
class ToolSpec:
    name: str
    fn: Callable[..., Any]
    schema: dict[str, Any] = field(default_factory=dict)
    kind: str = "action"
    expose: tuple[str, ...] = ("chat",)
    label: str = ""  # friendly activity line, e.g. "Checking business hours"
    summarize: Callable[[dict[str, Any]], str] | None = None  # safe detail, never raw args
    untrusted: bool = False  # output is outside content: tagged, gates later actions


_REGISTRY: dict[str, ToolSpec] = {}


def tool(
    name: str,
    schema: dict[str, Any] | None = None,
    kind: str = "action",
    expose: list[str] | tuple[str, ...] = ("chat",),
    label: str = "",
    summarize: Callable[[dict[str, Any]], str] | None = None,
    untrusted: bool = False,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a tool. ``kind`` is ``read`` or ``action`` (AC-29).

    ``label`` is the friendly line shown in chat activity steps; ``summarize(args)``
    returns a short, PII-free detail. Without it only argument *names* are shown.
    ``untrusted=True`` marks output from outside (mail, web): see ``core.tools.untrusted``.
    """

    if kind not in KINDS:
        raise ValueError(f"kind must be read or action, not {kind!r}")

    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        if name in _REGISTRY:
            raise ValueError(f"tool '{name}' is already registered")
        _REGISTRY[name] = ToolSpec(
            name, fn, schema or {}, kind, tuple(expose), label, summarize, untrusted
        )
        return fn

    return register


def registered() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def get_spec(name: str) -> ToolSpec | None:
    return _REGISTRY.get(name)


def describe(name: str, args: dict[str, Any]) -> dict[str, str]:
    """Friendly, secret- and PII-safe description of a tool call for activity steps.

    Raw argument values are never returned: only the tool's own ``summarize`` text
    (which must not echo values) or the argument names.
    """
    spec = _REGISTRY.get(name)
    words = name.replace(".", " ").replace("_", " ").strip()
    label = (spec.label if spec and spec.label else "") or f"Using {words}"
    kind = spec.kind if spec else "action"
    detail = ""
    if spec and spec.summarize:
        try:
            detail = str(spec.summarize(dict(args or {})))[:80]
        except Exception:
            detail = ""
    elif args:
        detail = "with " + ", ".join(sorted(str(k) for k in args)[:4])
    return {"label": label, "detail": detail, "kind": kind}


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
    if spec.untrusted:
        return tag(str(result), name)
    return str(result)
