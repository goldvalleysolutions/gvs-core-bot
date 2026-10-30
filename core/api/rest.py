"""Thin REST adapter over ``core.services``. No SQL, no business rules here."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core.auth.users import current_actor, require, visitor_key
from core.services import (
    MCP_MODES,
    approve,
    ask,
    issue_token,
    list_items,
    mcp_status,
    reject,
    request_action,
    revoke_token,
    search,
    set_mcp,
)
from core.tools.registry import Blocked

router = APIRouter()


class AskIn(BaseModel):
    text: str = Field(min_length=1)


class ActionIn(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    require_approval: bool = True


class McpIn(BaseModel):
    enabled: bool | None = None
    mode: str | None = None


class McpTokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def _allowed(request: Request) -> list[str]:
    raw = request.app.state.store.get_setting("tools_allowed") or "[]"
    return json.loads(raw)


def _actor_name(request: Request) -> str:
    actor = current_actor(request)
    return actor.name if actor else "visitor"


@router.post("/api/ask")
def api_ask(body: AskIn, request: Request) -> dict[str, Any]:
    actor = current_actor(request)
    return ask(
        request.app.state.store,
        body.text,
        user_key=visitor_key(request),
        actor=_actor_name(request),
        source="rest",
        allowed=_allowed(request),
        is_admin=bool(actor and actor.is_admin),
    )


@router.get("/api/search")
def api_search(q: str, request: Request) -> dict[str, Any]:
    return {"hits": search(request.app.state.store, q)}


@router.get("/api/items")
def api_items(request: Request, collection: str = "notes") -> dict[str, Any]:
    return {"items": list_items(request.app.state.store, collection)}


@router.post("/api/actions")
def api_actions(body: ActionIn, request: Request) -> JSONResponse:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    try:
        result = request_action(
            request.app.state.store,
            body.tool,
            body.args,
            actor.name,
            _allowed(request),
            require_approval=body.require_approval,
        )
    except Blocked as exc:
        return JSONResponse({"detail": str(exc)}, status_code=403)
    return JSONResponse(result)


@router.get("/api/approvals")
def api_approvals(request: Request) -> JSONResponse:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    return JSONResponse({"items": request.app.state.store.list_approvals()})


@router.post("/api/approvals/{aid}/approve")
def api_approve(aid: str, request: Request) -> JSONResponse:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    try:
        return JSONResponse(approve(request.app.state.store, aid, actor.name, _allowed(request)))
    except Blocked as exc:
        return JSONResponse({"detail": str(exc)}, status_code=403)


@router.post("/api/approvals/{aid}/reject")
def api_reject(aid: str, request: Request) -> JSONResponse:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    return JSONResponse(reject(request.app.state.store, aid, actor.name))


def _admin(request: Request) -> JSONResponse | None:
    if not require(current_actor(request), "bot_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    return None


@router.get("/api/admin/mcp")
def api_mcp_get(request: Request) -> JSONResponse:
    denied = _admin(request)
    return denied or JSONResponse(mcp_status(request.app.state.store))


@router.post("/api/admin/mcp")
def api_mcp_set(body: McpIn, request: Request) -> JSONResponse:
    denied = _admin(request)
    if denied:
        return denied
    if body.mode is not None and body.mode not in MCP_MODES:
        return JSONResponse({"detail": "invalid mode"}, status_code=400)
    return JSONResponse(set_mcp(request.app.state.store, body.enabled, body.mode))


@router.get("/api/admin/mcp/tokens")
def api_mcp_tokens(request: Request) -> JSONResponse:
    denied = _admin(request)
    if denied:
        return denied
    return JSONResponse({"items": request.app.state.store.list_mcp_tokens()})


@router.post("/api/admin/mcp/tokens")
def api_mcp_issue(body: McpTokenIn, request: Request) -> JSONResponse:
    denied = _admin(request)
    if denied:
        return denied
    return JSONResponse(issue_token(request.app.state.store, body.name))


@router.post("/api/admin/mcp/tokens/{tid}/revoke")
def api_mcp_revoke(tid: str, request: Request) -> JSONResponse:
    denied = _admin(request)
    if denied:
        return denied
    return JSONResponse(revoke_token(request.app.state.store, tid))
