"""Café hours for the sample fixture bot. Loaded from ``/bot/tools``."""

from __future__ import annotations

from typing import Any

from core.sdk import tool
from core.tools.registry import registered

DEFAULT_HOURS = "7:00-15:00"


def hours_today(store: Any = None, actor: str = "", **_: Any) -> str:
    if store is None:
        return DEFAULT_HOURS
    return store.get_setting("wiz_hours") or DEFAULT_HOURS


if "hours.today" not in registered():
    tool(
        "hours.today",
        schema={"type": "object", "properties": {}},
        kind="read",
        label="Checking business hours",
    )(hours_today)
