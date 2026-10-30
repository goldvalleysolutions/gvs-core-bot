"""Official MCP SDK at ``/mcp``: translate protocol, check token, call services."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from mcp.server import Server
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from core.services import (
    ALLOWED_MCP_HOSTS,
    RateLimiter,
    call_mcp,
    list_mcp_tools,
    origin_allowed,
    reset_token_scope,
    set_token_scope,
    verify_token,
)
from core.store import BotStore

_actor: ContextVar[str] = ContextVar("mcp_actor", default="")
_limiter = RateLimiter()


def _allowed(store: BotStore) -> list[str]:
    raw = store.get_setting("tools_allowed") or "[]"
    data = json.loads(raw) if raw.startswith("[") else [n for n in raw.split(",") if n]
    return list(data)


def _is_mcp_path(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/")


class McpGate(BaseHTTPMiddleware):
    """404 when off; Bearer token only; rate-limit; Origin check. No cookies."""

    def __init__(self, app: ASGIApp, store: BotStore) -> None:
        super().__init__(app)
        self.store = store

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not _is_mcp_path(request.url.path):
            return await call_next(request)
        try:
            if not self.store.mcp_enabled():
                return JSONResponse({"error": "not_found"}, status_code=404)
            host = request.headers.get("host") or ""
            if not origin_allowed(request.headers.get("origin"), host):
                return JSONResponse({"error": "origin_rejected"}, status_code=403)
            raw = request.headers.get("authorization") or ""
            token = raw[7:].strip() if raw.lower().startswith("bearer ") else ""
            row = verify_token(self.store, token)
            if row is None:
                return JSONResponse({"error": "invalid_token"}, status_code=401)
            if not _limiter.allow(row["id"]):
                return JSONResponse({"error": "rate_limited"}, status_code=429)
            reset = _actor.set(f"mcp:{row['name']}")
            scope = set_token_scope(row["scope"])
            try:
                return await call_next(request)
            finally:
                reset_token_scope(scope)
                _actor.reset(reset)
        except Exception:
            return JSONResponse({"error": "request failed"}, status_code=500)


def build_server(store: BotStore, manifest_of: Callable[[], dict[str, Any] | None]) -> Server[Any]:
    async def on_list_tools(_ctx: Any, _params: Any) -> ListToolsResult:
        tools = [
            Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
            for t in list_mcp_tools(store, manifest_of(), _allowed(store))
        ]
        return ListToolsResult(tools=tools)

    async def on_call_tool(_ctx: Any, params: Any) -> CallToolResult:
        try:
            result = call_mcp(
                store,
                params.name,
                dict(params.arguments or {}),
                _actor.get() or "mcp",
                _allowed(store),
                manifest_of(),
            )
            text = json.dumps(result) if isinstance(result, dict) else str(result)
            return CallToolResult(content=[TextContent(type="text", text=text)])
        except Exception:
            return CallToolResult(
                content=[
                    TextContent(type="text", text='{"status":"error","error":"request failed"}')
                ],
                is_error=True,
            )

    return Server("gvs-bot", on_list_tools=on_list_tools, on_call_tool=on_call_tool)


def mcp_transport_security() -> TransportSecuritySettings:
    """SDK Host/Origin allow-lists (DNS-rebinding protection on)."""
    hosts: list[str] = []
    origins: list[str] = []
    for raw in sorted(ALLOWED_MCP_HOSTS):
        label = f"[{raw}]" if ":" in raw else raw
        hosts.extend([label, f"{label}:*"])
        for scheme in ("http", "https"):
            origins.extend([f"{scheme}://{label}", f"{scheme}://{label}:*"])
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


def mount_mcp(app: Any, store: BotStore) -> None:
    def manifest_of() -> dict[str, Any] | None:
        getter = getattr(app.state, "manifest", None)
        return getter() if getter else None

    server = build_server(store, manifest_of)
    inner = server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=mcp_transport_security(),
    )
    app.state.mcp_session_manager = server.session_manager
    app.add_middleware(McpGate, store=store)
    app.mount("/mcp", inner)
