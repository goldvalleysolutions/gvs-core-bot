"""Action tools that need approval: queue, decide (approve → run, deny → refuse), status.

Who decides is unchanged from the old Approvals tab: the bot admin (and the GVS
operator), in chat (inline card) or under Admin → Logs. Over MCP, a token whose
effective mode is *write without approval* may also decide (``approvals.*`` tools); it
can already run actions directly, so that grants nothing new. Every decision is logged
(``approval.decided``) and kept on the approval row (who, when, what, result).
"""

from __future__ import annotations

import json
from typing import Any

from core.store import BotStore
from core.tools.registry import Blocked, call, describe, get_spec


def summarize(tool: str, args: dict[str, Any]) -> str:
    """A safe one-line description (tool label + its own summary; never raw values)."""
    info = describe(tool, args)
    return info["label"] + (f" · {info['detail']}" if info["detail"] else "")


def approval_required(aid: str, tool: str, summary: str) -> dict[str, Any]:
    return {
        "status": "approval_required",
        "approval_id": aid,
        "id": aid,
        "tool": tool,
        "summary": summary,
        "next": "A bot admin must approve. Poll get_request(id) for the result.",
    }


def queue(
    store: BotStore,
    tool: str,
    args: dict[str, Any],
    actor: str,
    *,
    source: str,
    owner: str = "",
    conversation_id: str | None = None,
) -> dict[str, Any]:
    summary = summarize(tool, args)
    aid = store.add_approval(
        tool,
        args,
        actor,
        summary=summary,
        owner=owner,
        conversation_id=conversation_id,
        source=source,
    )
    store.log(actor, "approval.requested", f"id={aid} tool={tool}", source=source)
    return approval_required(aid, tool, summary)


def request_action(
    store: BotStore,
    tool: str,
    args: dict[str, Any],
    actor: str,
    allowed: list[str],
    require_approval: bool = True,
    source: str = "mcp",
) -> dict[str, Any]:
    spec = get_spec(tool)
    if spec is None:
        raise Blocked(f"tool '{tool}' is not registered")
    if tool not in allowed:
        store.log(actor, "tool_call", f"tool={tool} reason=not_allowed", source=source)
        raise Blocked(f"tool '{tool}' is not allowed")
    if spec.kind == "action" and require_approval:
        return queue(store, tool, args, actor, source=source)
    result = call(tool, args, allowed, store, actor, source=source)
    return {"status": "ok", "result": result}


def get_request(store: BotStore, aid: str) -> dict[str, Any]:
    row = store.get_approval(aid)
    if row is None:
        return {"status": "missing"}
    return {
        "status": row["status"],
        "id": row["id"],
        "tool": row["tool"],
        "summary": row.get("summary") or "",
        "result": row.get("result") or "",
        "reason": row.get("reason") or "",
    }


def pending(store: BotStore) -> list[dict[str, Any]]:
    return [
        {"id": r["id"], "tool": r["tool"], "summary": r["summary"], "requested_by": r["actor"]}
        for r in store.list_approvals("pending")
    ]


def approve(
    store: BotStore, aid: str, actor: str, allowed: list[str], source: str = "admin"
) -> dict[str, Any]:
    """Run the queued action as approved by ``actor``. ``executed`` or ``missing``."""
    row = store.get_approval(aid)
    if row is None or row["status"] != "pending":
        return {"status": "missing"}
    try:
        result = call(row["tool"], json.loads(row["args"]), allowed, store, row["actor"], source)
        ok = True
    except Exception as exc:  # refused by a guard or failed: recorded, never raised
        result, ok = f"error: {exc}", False
    if not store.decide_approval(aid, "approved", actor, result=str(result)):
        return {"status": "missing"}
    store.log(
        actor,
        "approval.decided",
        f"id={aid} tool={row['tool']} decision=approved result={'ok' if ok else 'failed'}",
        source=source,
    )
    return {"status": "executed" if ok else "failed", "id": aid, "result": str(result)}


def deny(
    store: BotStore, aid: str, actor: str, reason: str = "", source: str = "admin"
) -> dict[str, Any]:
    row = store.get_approval(aid)
    if row is None or row["status"] != "pending":
        return {"status": "missing"}
    reason = reason.strip()[:200]
    if not store.decide_approval(aid, "denied", actor, reason=reason):
        return {"status": "missing"}
    store.log(actor, "approval.decided", f"id={aid} tool={row['tool']} decision=denied", source)
    return {"status": "refused", "id": aid, "reason": reason}


def reject(store: BotStore, aid: str, actor: str) -> dict[str, Any]:  # old name
    return deny(store, aid, actor)
