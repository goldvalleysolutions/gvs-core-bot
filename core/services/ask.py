"""Ask the box: one service used by REST (and later MCP)."""

from __future__ import annotations

from typing import Any

from core.loop.agent import run_turn
from core.store import BoxStore


def ask(
    store: BoxStore,
    text: str,
    user_key: str = "visitor",
    actor: str = "visitor",
    source: str = "chat",
    allowed: list[str] | None = None,
    read_only: bool = False,
) -> dict[str, Any]:
    names = allowed if allowed is not None else list(store.get_setting("tools_allowed") or "")
    if isinstance(names, str):
        import json

        names = json.loads(names) if names.startswith("[") else [n for n in names.split(",") if n]
    return run_turn(store, text, user_key, names, actor=actor, source=source, read_only=read_only)
