"""Tool contract: ``@tool("name", schema=…, kind=read|action, expose=[chat, mcp])``."""

from core.tools.registry import ENTRY_POINT_GROUP, tool

__all__ = ["ENTRY_POINT_GROUP", "tool"]
