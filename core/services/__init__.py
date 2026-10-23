"""One service layer: ask, search, list, actions, approvals, MCP. Adapters stay thin."""

from core.services.actions import approve, get_request, reject, request_action
from core.services.ask import ask
from core.services.lookup import list_items, search
from core.services.mcp import (
    ALLOWED_MCP_HOSTS,
    CORE_MCP_TOOLS,
    DEFAULT_MCP_EXPOSE,
    MCP_MODES,
    RateLimiter,
    call_mcp,
    issue_token,
    list_mcp_tools,
    mcp_expose,
    mcp_status,
    origin_allowed,
    revoke_token,
    set_mcp,
    verify_token,
)

__all__ = [
    "ALLOWED_MCP_HOSTS",
    "CORE_MCP_TOOLS",
    "DEFAULT_MCP_EXPOSE",
    "MCP_MODES",
    "RateLimiter",
    "approve",
    "ask",
    "call_mcp",
    "get_request",
    "issue_token",
    "list_items",
    "list_mcp_tools",
    "mcp_expose",
    "mcp_status",
    "origin_allowed",
    "reject",
    "request_action",
    "revoke_token",
    "search",
    "set_mcp",
    "verify_token",
]
