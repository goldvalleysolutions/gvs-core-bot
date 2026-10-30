"""MCP settings, tokens, tool surface and dispatch. Adapters stay thin."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from contextvars import ContextVar
from typing import Any
from urllib.parse import urlparse

from core.services.actions import approve, deny, get_request, pending, request_action
from core.services.ask import ask
from core.services.lookup import list_items, search
from core.store import BotStore
from core.tools.builtins import EmailDisabled, EmailRefused
from core.tools.registry import Blocked, get_spec

MCP_MODES = ("read_only", "write_with_approval", "write_without_approval")
DEFAULT_MCP_EXPOSE = ("ask", "search", "list_items")
CORE_MCP_TOOLS = ("ask", "search", "list_items", "get_request")
CORE_READ_TOOLS = ("ask", "search", "list_items")
RATE_PER_MINUTE = 60
# Hosts the bot itself binds (loopback, TestClient, docker-from-host). Not "Host==Origin".
ALLOWED_MCP_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "testserver", "host.docker.internal"}
)

_CORE_SCHEMAS: dict[str, dict[str, Any]] = {
    "ask": {
        "description": "Ask the bot a question (same service as POST /api/ask).",
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    "search": {
        "description": "Look up role and skill text.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    "list_items": {
        "description": "List a collection (default: notes).",
        "input_schema": {
            "type": "object",
            "properties": {"collection": {"type": "string"}},
        },
    },
    "get_request": {
        "description": "Check a requested action by id.",
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    "approvals.list": {
        "description": "Pending approval requests (id, tool, safe summary, requested_by).",
        "input_schema": {"type": "object", "properties": {}},
    },
    "approvals.approve": {
        "description": "Approve a pending request by id: the action runs; returns its result.",
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    "approvals.deny": {
        "description": "Deny a pending request by id (optional reason): it never runs.",
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["id"],
        },
    },
}
# Deciding needs a token whose effective mode is "write without approval": such a token
# can already run actions directly, so deciding grants it nothing new.
APPROVAL_TOOLS = ("approvals.list", "approvals.approve", "approvals.deny")
DECIDE_MODE = "write_without_approval"


def hash_mcp_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def mcp_expose(manifest: dict[str, Any] | None) -> list[str]:
    raw = ((manifest or {}).get("mcp") or {}).get("expose")
    return list(raw) if raw else list(DEFAULT_MCP_EXPOSE)


def set_mcp(
    store: BotStore, enabled: bool | None = None, mode: str | None = None
) -> dict[str, Any]:
    before = mcp_status(store)
    if enabled is not None:
        store.set_mcp_enabled(enabled)
    if mode is not None:
        if mode not in MCP_MODES:
            raise ValueError(f"mcp mode must be one of {MCP_MODES}")
        store.set_mcp_mode(mode)
    after = mcp_status(store)
    if before["enabled"] != after["enabled"]:
        action = "mcp.enabled" if after["enabled"] else "mcp.disabled"
        store.log(
            "bot_admin",
            action,
            f"enabled={after['enabled']} mode={after['mode']}",
            source="admin",
        )
    if before["mode"] != after["mode"]:
        store.log(
            "bot_admin",
            "mcp.mode",
            f"from={before['mode']} to={after['mode']}",
            source="admin",
        )
    return after


def mcp_status(store: BotStore) -> dict[str, Any]:
    return {"enabled": store.mcp_enabled(), "mode": store.mcp_mode()}


EXPIRY_DAYS = (7, 30, 90, 365, 0)  # 0 = never
_token_scope: ContextVar[str] = ContextVar("mcp_token_scope", default="")


def expires_at(days: int | str | None, now: float | None = None) -> float | None:
    """Epoch seconds ``days`` from now; ``None`` (never) for 0 / blank / bad input."""
    try:
        n = int(days or 0)
    except (TypeError, ValueError):
        return None
    return (now or time.time()) + n * 86400 if n > 0 else None


def effective_mode(store: BotStore) -> str:
    """The bot's MCP mode, narrowed to the calling token's scope (never widened)."""
    mode = store.mcp_mode()
    scope = _token_scope.get()
    if scope in MCP_MODES and MCP_MODES.index(scope) < MCP_MODES.index(mode):
        return scope
    return mode


def set_token_scope(scope: str) -> Any:
    return _token_scope.set(scope)


def reset_token_scope(marker: Any) -> None:
    _token_scope.reset(marker)


def issue_token(
    store: BotStore, name: str, scope: str = "", days: int | str | None = 90
) -> dict[str, Any]:
    """New token. The raw value is returned once and only its SHA-256 is stored.

    ``scope`` "" follows the bot's MCP access; a mode narrows it (never widens it).
    """
    if scope and scope not in MCP_MODES:
        raise ValueError(f"scope must be one of {MCP_MODES}")
    raw = "mcp_" + secrets.token_urlsafe(32)
    tid = uuid.uuid4().hex
    expires = expires_at(days)
    store.add_mcp_token(tid, name, hash_mcp_token(raw), scope, expires)
    store.log("bot_admin", "mcp.token", f"issued name={name} scope={scope}", source="admin")
    return {"id": tid, "name": name, "token": raw, "scope": scope, "expires": expires}


def set_token_expiry(store: BotStore, tid: str, days: int | str | None) -> dict[str, Any]:
    expires = expires_at(days)
    if not store.set_mcp_token_expiry(tid, expires):
        return {"status": "missing"}
    store.log("bot_admin", "mcp.token", f"expiry id={tid} days={days}", source="admin")
    return {"status": "updated", "id": tid, "expires": expires}


def set_token_scope_for(store: BotStore, tid: str, scope: str) -> dict[str, Any]:
    """Change a live token's scope ("" follows the bot's access; a mode narrows it)."""
    if scope and scope not in MCP_MODES:
        raise ValueError(f"scope must be one of {MCP_MODES}")
    if not store.set_mcp_token_scope(tid, scope):
        return {"status": "missing"}
    store.log("bot_admin", "mcp.token", f"scope id={tid} scope={scope}", source="admin")
    return {"status": "updated", "id": tid, "scope": scope}


def revoke_token(store: BotStore, tid: str) -> dict[str, str]:
    if not store.revoke_mcp_token(tid):
        return {"status": "missing"}
    store.log("bot_admin", "mcp.token", f"revoked id={tid}", source="admin")
    return {"status": "revoked", "id": tid}


def verify_token(store: BotStore, raw: str) -> dict[str, Any] | None:
    if not store.mcp_enabled() or not raw:
        return None
    want = hash_mcp_token(raw)
    match: dict[str, Any] | None = None
    for row in store.mcp_token_rows():
        stored = str(row["token_hash"])
        if len(stored) != len(want):
            hmac.compare_digest(want, want)
            continue
        if hmac.compare_digest(stored, want):
            match = row
    if match is None or match["revoked"]:
        return None
    if match.get("expires") and float(match["expires"]) <= time.time():
        return None
    return {
        "id": match["id"],
        "name": match["name"],
        "revoked": match["revoked"],
        "scope": match.get("scope") or "",
    }


def _request_host(host: str) -> str:
    value = (host or "").strip().lower()
    if not value:
        return ""
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end != -1 else value
    if value.count(":") == 1:
        return value.split(":", 1)[0]
    return value


def origin_allowed(origin: str | None, host: str) -> bool:
    """Host must be on the allow-list. A present Origin must be too.

    Missing Origin is accepted only after the Host check (official MCP clients
    often send none). Matching Host to Origin is not enough.
    """
    if _request_host(host) not in ALLOWED_MCP_HOSTS:
        return False
    if not origin:
        return True
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"}:
        return False
    return (parsed.hostname or "").lower() in ALLOWED_MCP_HOSTS


class RateLimiter:
    def __init__(self, limit: int = RATE_PER_MINUTE, window: float = 60.0) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.time()
        keep = [t for t in self._hits.get(key, []) if now - t < self.window]
        if len(keep) >= self.limit:
            self._hits[key] = keep
            return False
        keep.append(now)
        self._hits[key] = keep
        return True


def list_mcp_tools(
    store: BotStore, manifest: dict[str, Any] | None, allowed: list[str]
) -> list[dict[str, Any]]:
    mode = effective_mode(store)
    expose = set(mcp_expose(manifest))
    out: list[dict[str, Any]] = []
    for name in CORE_READ_TOOLS:
        if name in expose:
            info = _CORE_SCHEMAS[name]
            out.append({"name": name, "kind": "read", **info})
    if mode != "read_only":
        info = _CORE_SCHEMAS["get_request"]
        out.append({"name": "get_request", "kind": "read", **info})
        if mode == DECIDE_MODE:
            for name in APPROVAL_TOOLS:
                out.append({"name": name, "kind": "action", **_CORE_SCHEMAS[name]})
        for name in allowed:
            spec = get_spec(name)
            if spec is None or spec.kind != "action" or "mcp" not in spec.expose:
                continue
            if name not in expose:
                continue
            out.append(
                {
                    "name": name,
                    "kind": "action",
                    "description": f"Action tool {name}.",
                    "input_schema": spec.schema or {"type": "object"},
                }
            )
    else:
        for name in allowed:
            spec = get_spec(name)
            if spec is None or spec.kind != "read" or "mcp" not in spec.expose:
                continue
            if name not in expose:
                continue
            out.append(
                {
                    "name": name,
                    "kind": "read",
                    "description": f"Read tool {name}.",
                    "input_schema": spec.schema or {"type": "object"},
                }
            )
    return out


def call_mcp(
    store: BotStore,
    name: str,
    args: dict[str, Any],
    actor: str,
    allowed: list[str],
    manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    mode = effective_mode(store)
    expose = set(mcp_expose(manifest))
    store.log(actor, "mcp.call", f"tool={name}", source="mcp")
    if name == "get_request":
        if mode == "read_only":
            return {"status": "error", "error": "action status is hidden in read only mode"}
        return get_request(store, str(args.get("id") or ""))
    if name in APPROVAL_TOOLS:
        return _decide_mcp(store, name, args, actor, allowed, mode)
    if name == "ask":
        if "ask" not in expose:
            return _blocked(store, actor, name)
        return ask(
            store,
            str(args.get("text") or ""),
            user_key=f"mcp:{actor}",
            actor=actor,
            source="mcp",
            allowed=allowed,
            read_only=mode == "read_only",
        )
    if name == "search":
        if "search" not in expose:
            return _blocked(store, actor, name)
        return {"hits": search(store, str(args.get("query") or ""))}
    if name == "list_items":
        if "list_items" not in expose:
            return _blocked(store, actor, name)
        return {"items": list_items(store, str(args.get("collection") or "notes"))}
    spec = get_spec(name)
    if spec is None or "mcp" not in spec.expose or name not in allowed or name not in expose:
        return _blocked(store, actor, name)
    if spec.kind == "action" and mode == "read_only":
        return {"status": "error", "error": "action tools are hidden in read only mode"}
    try:
        if spec.kind == "action":
            return request_action(
                store,
                name,
                args,
                actor,
                allowed,
                require_approval=mode == "write_with_approval",
                source="mcp",
            )
        from core.tools.registry import call

        return {"status": "ok", "result": call(name, args, allowed, store, actor, source="mcp")}
    except (Blocked, EmailDisabled, EmailRefused) as exc:
        return {"status": "error", "error": str(exc)}
    except Exception:
        return {"status": "error", "error": "request failed"}


def _decide_mcp(
    store: BotStore, name: str, args: dict[str, Any], actor: str, allowed: list[str], mode: str
) -> dict[str, Any]:
    if mode != DECIDE_MODE:
        store.log(actor, "approval.refused", f"tool={name} reason=token_scope", source="mcp")
        return {
            "status": "error",
            "error": "this token can't decide approvals (needs Read + write, no approval)",
        }
    if name == "approvals.list":
        return {"status": "ok", "pending": pending(store)}
    from core.loop.agent import follow_up  # lazy: the agent loop imports services

    aid = str(args.get("id") or "")
    if name == "approvals.approve":
        out = approve(store, aid, actor, allowed, source="mcp")
    else:
        out = deny(store, aid, actor, str(args.get("reason") or ""), source="mcp")
    follow_up(store, aid)  # a chat-born request: its conversation gets the model's reply
    return out


def _blocked(store: BotStore, actor: str, name: str) -> dict[str, Any]:
    store.log(actor, "tool_call", f"tool={name} reason=not_allowed", source="mcp")
    return {"status": "error", "error": f"tool '{name}' is not available"}
