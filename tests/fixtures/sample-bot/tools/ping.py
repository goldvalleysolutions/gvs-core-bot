"""Fixture read tool offered over MCP (AC-26).

Loaded twice in one process when a test builds a second app against the same
``/bot`` (restart). Skip re-register like ``hours.py``.
"""

from typing import Any

from core.sdk import tool
from core.tools.registry import registered


def ping_echo(store: Any = None, actor: str = "", text: str = "", **_: Any) -> str:
    return text or "pong"


if "ping.echo" not in registered():
    tool(
        "ping.echo",
        schema={"type": "object", "properties": {"text": {"type": "string"}}},
        kind="read",
        expose=["mcp"],
    )(ping_echo)
