"""Thin REST adapter over ``core.services``. No SQL, no business rules here."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core.auth.users import current_actor, require, visitor_key
from core.services import approve, ask, list_items, reject, request_action, search
from core.tools.registry import Blocked

router = APIRouter()


class AskIn(BaseModel):
    text: str = Field(min_length=1)


class ActionIn(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    require_approval: bool = True


def _allowed(request: Request) -> list[str]:
    raw = request.app.state.store.get_setting("tools_allowed") or "[]"
    return json.loads(raw)


def _actor_name(request: Request) -> str:
    actor = current_actor(request)
    return actor.name if actor else "visitor"


@router.post("/api/ask")
def api_ask(body: AskIn, request: Request) -> dict[str, Any]:
    return ask(
        request.app.state.store,
        body.text,
        user_key=visitor_key(request),
        actor=_actor_name(request),
        source="rest",
        allowed=_allowed(request),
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
    if not require(actor, "box_admin"):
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
    if not require(actor, "box_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    return JSONResponse({"items": request.app.state.store.list_approvals()})


@router.post("/api/approvals/{aid}/approve")
def api_approve(aid: str, request: Request) -> JSONResponse:
    actor = current_actor(request)
    if not require(actor, "box_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    try:
        return JSONResponse(approve(request.app.state.store, aid, actor.name, _allowed(request)))
    except Blocked as exc:
        return JSONResponse({"detail": str(exc)}, status_code=403)


@router.post("/api/approvals/{aid}/reject")
def api_reject(aid: str, request: Request) -> JSONResponse:
    actor = current_actor(request)
    if not require(actor, "box_admin"):
        return JSONResponse({"detail": "login required"}, status_code=401)
    return JSONResponse(reject(request.app.state.store, aid, actor.name))
