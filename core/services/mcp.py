"""MCP settings, tokens, tool surface and dispatch. Adapters stay thin."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from typing import Any
from urllib.parse import urlparse

from core.services.actions import get_request, request_action
from core.services.ask import ask
from core.services.lookup import list_items, search
from core.store import BoxStore
from core.tools.builtins import EmailDisabled, EmailRefused
from core.tools.registry import Blocked, get_spec

MCP_MODES = ("read_only", "write_with_approval", "write_without_approval")
DEFAULT_MCP_EXPOSE = ("ask", "search", "list_items")
CORE_MCP_TOOLS = ("ask", "search", "list_items", "get_request")
CORE_READ_TOOLS = ("ask", "search", "list_items")
RATE_PER_MINUTE = 60
# Hosts the box itself binds (loopback, TestClient, docker-from-host). Not "Host==Origin".
ALLOWED_MCP_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "testserver", "host.docker.internal"}
)

_CORE_SCHEMAS: dict[str, dict[str, Any]] = {
    "ask": {
        "description": "Ask the box a question (same service as POST /api/ask).",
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
}


def hash_mcp_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def mcp_expose(manifest: dict[str, Any] | None) -> list[str]:
    raw = ((manifest or {}).get("mcp") or {}).get("expose")
    return list(raw) if raw else list(DEFAULT_MCP_EXPOSE)


def set_mcp(
    store: BoxStore, enabled: bool | None = None, mode: str | None = None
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
            "box_admin",
            action,
            f"enabled={after['enabled']} mode={after['mode']}",
            source="admin",
        )
    if before["mode"] != after["mode"]:
        store.log(
            "box_admin",
            "mcp.mode",
            f"from={before['mode']} to={after['mode']}",
            source="admin",
        )
    return after


def mcp_status(store: BoxStore) -> dict[str, Any]:
    return {"enabled": store.mcp_enabled(), "mode": store.mcp_mode()}


def issue_token(store: BoxStore, name: str) -> dict[str, str]:
    raw = "mcp_" + secrets.token_urlsafe(32)
    tid = uuid.uuid4().hex
    store.add_mcp_token(tid, name, hash_mcp_token(raw))
    store.log("box_admin", "mcp.token", f"issued name={name}", source="admin")
    return {"id": tid, "name": name, "token": raw}


def revoke_token(store: BoxStore, tid: str) -> dict[str, str]:
    if not store.revoke_mcp_token(tid):
        return {"status": "missing"}
    store.log("box_admin", "mcp.token", f"revoked id={tid}", source="admin")
    return {"status": "revoked", "id": tid}


def verify_token(store: BoxStore, raw: str) -> dict[str, Any] | None:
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
    return {"id": match["id"], "name": match["name"], "revoked": match["revoked"]}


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
    store: BoxStore, manifest: dict[str, Any] | None, allowed: list[str]
) -> list[dict[str, Any]]:
    mode = store.mcp_mode()
    expose = set(mcp_expose(manifest))
    out: list[dict[str, Any]] = []
    for name in CORE_READ_TOOLS:
        if name in expose:
            info = _CORE_SCHEMAS[name]
            out.append({"name": name, "kind": "read", **info})
    if mode != "read_only":
        info = _CORE_SCHEMAS["get_request"]
        out.append({"name": "get_request", "kind": "read", **info})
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
    store: BoxStore,
    name: str,
    args: dict[str, Any],
    actor: str,
    allowed: list[str],
    manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    mode = store.mcp_mode()
    expose = set(mcp_expose(manifest))
    store.log(actor, "mcp.call", f"tool={name}", source="mcp")
    if name == "get_request":
        if mode == "read_only":
            return {"status": "error", "error": "action status is hidden in read only mode"}
        return get_request(store, str(args.get("id") or ""))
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


def _blocked(store: BoxStore, actor: str, name: str) -> dict[str, Any]:
    store.log(actor, "tool_call", f"tool={name} reason=not_allowed", source="mcp")
    return {"status": "error", "error": f"tool '{name}' is not available"}
