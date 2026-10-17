"""Tool registry (placeholder; PR 2 adds the allowlist gate and built-ins)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

ENTRY_POINT_GROUP = "gvs_box_base.tools"
BUILTIN_TOOLS: tuple[str, ...] = ("clock.now", "notes.append", "notes.read")

_REGISTRY: dict[str, Callable[..., Any]] = {}


def tool(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a tool function under ``name`` (for example ``"notes.append"``)."""

    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        if name in _REGISTRY:
            raise ValueError(f"tool '{name}' is already registered")
        _REGISTRY[name] = fn
        return fn

    return register


def registered() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))
