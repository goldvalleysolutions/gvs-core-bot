"""Thin MCP adapter (Streamable HTTP at ``/mcp``). Logic lives in ``core.services``."""

from core.mcp.server import mount_mcp

__all__ = ["mount_mcp"]
