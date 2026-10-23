"""Request an action tool; queue it for approval or run it with the same guards."""

from __future__ import annotations

import json
from typing import Any

from core.store import BoxStore
from core.tools.registry import Blocked, call, get_spec


def request_action(
    store: BoxStore,
    tool: str,
    args: dict[str, Any],
    actor: str,
    allowed: list[str],
    require_approval: bool = True,
    source: str = "rest",
) -> dict[str, Any]:
    spec = get_spec(tool)
    if spec is None:
        raise Blocked(f"tool '{tool}' is not registered")
    if tool not in allowed:
        store.log(actor, "tool_call", f"tool={tool} reason=not_allowed", source=source)
        raise Blocked(f"tool '{tool}' is not allowed")
    if spec.kind == "action" and require_approval:
        aid = store.add_approval(tool, args, actor)
        store.log(actor, "approval", f"id={aid} tool={tool} status=pending", source=source)
        return {"status": "pending_approval", "id": aid, "tool": tool}
    result = call(tool, args, allowed, store, actor, source=source)
    return {"status": "ok", "result": result}


def get_request(store: BoxStore, aid: str) -> dict[str, Any]:
    row = store.get_approval(aid)
    if row is None:
        return {"status": "missing"}
    return {
        "status": row["status"],
        "id": row["id"],
        "tool": row["tool"],
        "result": row.get("result") or "",
    }


def approve(store: BoxStore, aid: str, actor: str, allowed: list[str]) -> dict[str, Any]:
    row = store.get_approval(aid)
    if row is None or row["status"] != "pending":
        return {"status": "missing"}
    args = json.loads(row["args"])
    result = call(row["tool"], args, allowed, store, actor)
    store.set_approval(aid, "approved", str(result))
    store.log(actor, "approval", f"id={aid} status=approved", source="admin")
    return {"status": "approved", "result": result}


def reject(store: BoxStore, aid: str, actor: str) -> dict[str, Any]:
    row = store.get_approval(aid)
    if row is None or row["status"] != "pending":
        return {"status": "missing"}
    store.set_approval(aid, "rejected", "")
    store.log(actor, "approval", f"id={aid} status=rejected", source="admin")
    return {"status": "rejected"}
