"""Fixture read tool offered over MCP (AC-26)."""

from typing import Any

from core.sdk import tool


@tool(
    "ping.echo",
    schema={"type": "object", "properties": {"text": {"type": "string"}}},
    kind="read",
    expose=["mcp"],
)
def ping_echo(store: Any = None, actor: str = "", text: str = "", **_: Any) -> str:
    return text or "pong"
