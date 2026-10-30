"""Approval card: inline in chat (and under Admin → Logs for requests from elsewhere).

Pending: Approve / Deny for a bot admin (CSRF form; ``bot.js`` posts it with fetch),
"Waiting for the bot admin" for anyone else. Decided: an activity step with the result.
"""

from __future__ import annotations

import time
from typing import Any

from core.ui.html import esc

RESULT_MAX = 160


def _when(ts: Any) -> str:
    try:
        return time.strftime("%b %d, %H:%M", time.localtime(float(ts))).replace(" 0", " ")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _who(actor: str) -> str:
    if actor.startswith("mcp:"):
        return f"MCP token “{actor[4:]}”"
    return "a visitor" if actor in ("visitor", "") else actor


def approval_card(
    row: dict[str, Any], *, can_decide: bool, csrf_field: str, back: str = "chat"
) -> str:
    aid = esc(row["id"])
    status = row["status"]
    summary = esc(row.get("summary") or row["tool"])
    meta = f"Requested by {esc(_who(row.get('actor') or ''))} · {esc(_when(row.get('ts')))}"
    if status == "pending":
        title = "Approval needed"
        if can_decide:
            body = (
                f"<form method=post action=/chat/approvals/{aid} class=approval-actions>"
                f"{csrf_field}<input type=hidden name=back value={esc(back)}>"
                "<button name=decision value=approve class=approve>Approve</button>"
                "<button name=decision value=deny class='secondary deny'>Deny</button></form>"
            )
        else:
            body = "<p class='muted approval-wait'>Waiting for the bot admin to decide.</p>"
    else:
        approved = status == "approved"
        failed = approved and str(row.get("result") or "").startswith("error:")
        title = "Approved" if approved else "Denied"
        detail = row.get("result") if approved else (row.get("reason") or "Not run.")
        detail = str(detail or "Done.")[:RESULT_MAX]
        step = "failed" if failed else ("done" if approved else "blocked")
        by = esc(row.get("decided_by") or "")
        label = (
            f"Ran after approval by {by}"
            if approved and not failed
            else f"Approved by {by}, but it failed"
            if failed
            else f"Denied by {by}"
        )
        body = (
            "<ol class=activity aria-label='Result'>"
            f"<li class='step action' data-status={step}><span class=step-label>{label}</span>"
            f"<span class=step-detail> · {esc(detail)}</span></li></ol>"
            f"<p class=muted><small>{esc(_when(row.get('decided_ts')))}</small></p>"
        )
    return (
        f"<li class='msg approval' data-approval={aid} data-status={esc(status)}>"
        f"<div class=approval-card role=group aria-label='{esc(title)}: {summary}'>"
        f"<p class=approval-title>{esc(title)}</p>"
        f"<p class=approval-summary>{summary}</p>"
        f"<p class='muted approval-meta'><small>{meta}</small></p>{body}</div></li>"
    )


def decisions_table(rows: list[dict[str, Any]]) -> str:
    """The decision log: when, who decided, what, who asked, outcome and result."""
    if not rows:
        return "<h2>Approval decisions</h2><p class=muted>No decisions yet.</p>"

    def line(r: dict[str, Any]) -> str:
        approved = r["status"] == "approved"
        outcome = "Approved" if approved else "Denied"
        note = str((r.get("result") if approved else r.get("reason")) or "")[:RESULT_MAX]
        return (
            "<tr>"
            f"<td>{esc(_when(r.get('decided_ts') or r.get('ts')))}</td>"
            f"<td>{esc(r.get('decided_by') or '')}</td>"
            f"<td>{esc(r.get('summary') or r['tool'])}</td>"
            f"<td>{esc(_who(r.get('actor') or ''))}</td>"
            f"<td class=decision-{esc(r['status'])}>{outcome}</td>"
            f"<td>{esc(note)}</td></tr>"
        )

    body = "".join(line(r) for r in rows)
    return (
        "<h2>Approval decisions</h2><div class=table-wrap><table class=token-table id=decisions>"
        "<thead><tr><th>When</th><th>Decided by</th><th>Action</th><th>Requested by</th>"
        f"<th>Decision</th><th>Result</th></tr></thead><tbody>{body}</tbody></table></div>"
        "<h2>Activity</h2>"
    )
