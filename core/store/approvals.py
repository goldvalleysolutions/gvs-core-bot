"""Approval requests: queued tool actions a bot admin approves or denies.

Statuses: ``pending``, ``approved`` (the action ran; ``result`` holds its output) and
``denied`` (``reason`` optional). Legacy ``rejected`` rows read as ``denied``.
Each row keeps who asked (``actor``), the owner and conversation it belongs to (chat),
a safe ``summary`` (never raw arguments) and who decided and when: the decision log.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

_COLUMNS = {
    "summary": "TEXT NOT NULL DEFAULT ''",
    "owner": "TEXT NOT NULL DEFAULT ''",
    "conversation_id": "TEXT",
    "source": "TEXT NOT NULL DEFAULT ''",
    "decided_by": "TEXT",
    "decided_ts": "REAL",
    "reason": "TEXT NOT NULL DEFAULT ''",
    "followup": "TEXT NOT NULL DEFAULT ''",
}
_ADD_COLUMN = {
    name: f"ALTER TABLE approvals ADD COLUMN {name} {decl}"  # fixed strings, no user input
    for name, decl in _COLUMNS.items()
}


def _row(row: Any) -> dict[str, Any]:
    out = dict(row)
    if out.get("status") == "rejected":
        out["status"] = "denied"
    return out


class ApprovalsMixin:
    cx: Any

    def _migrate_approvals(self) -> None:
        cols = {r["name"] for r in self.cx.execute("PRAGMA table_info(approvals)")}
        for name, sql in _ADD_COLUMN.items():
            if name not in cols:
                self.cx.execute(sql)
        self.cx.commit()

    def add_approval(
        self,
        tool: str,
        args: dict[str, Any],
        actor: str,
        *,
        summary: str = "",
        owner: str = "",
        conversation_id: str | None = None,
        source: str = "",
    ) -> str:
        aid = uuid.uuid4().hex
        self.cx.execute(
            "INSERT INTO approvals(id, tool, args, status, actor, ts, summary, owner,"
            " conversation_id, source) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                aid,
                tool,
                json.dumps(args),
                "pending",
                actor,
                time.time(),
                summary,
                owner,
                conversation_id,
                source,
            ),
        )
        self.cx.commit()
        return aid

    def get_approval(self, aid: str) -> dict[str, Any] | None:
        row = self.cx.execute("SELECT * FROM approvals WHERE id=?", (aid or "",)).fetchone()
        return _row(row) if row else None

    def list_approvals(self, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if status == "denied":
            rows = self.cx.execute(
                "SELECT * FROM approvals WHERE status IN ('denied','rejected')"
                " ORDER BY ts DESC LIMIT ?",
                (limit,),
            ).fetchall()
        elif status:
            rows = self.cx.execute(
                "SELECT * FROM approvals WHERE status=? ORDER BY ts DESC LIMIT ?", (status, limit)
            ).fetchall()
        else:
            rows = self.cx.execute(
                "SELECT * FROM approvals ORDER BY ts DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_row(r) for r in rows]

    def decisions(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.cx.execute(
            "SELECT * FROM approvals WHERE status != 'pending' ORDER BY COALESCE(decided_ts, ts)"
            " DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_row(r) for r in rows]

    def decide_approval(
        self, aid: str, status: str, decided_by: str, result: str = "", reason: str = ""
    ) -> bool:
        """Pending → approved/denied, once. False if it was already decided or missing."""
        cur = self.cx.execute(
            "UPDATE approvals SET status=?, result=?, decided_by=?, decided_ts=?, reason=?"
            " WHERE id=? AND status='pending'",
            (status, result, decided_by, time.time(), reason, aid),
        )
        self.cx.commit()
        return cur.rowcount == 1

    def set_followup(self, aid: str, text: str) -> None:
        """The model's reply after the decision (shown under the card, also a chat row)."""
        self.cx.execute("UPDATE approvals SET followup=? WHERE id=?", (text, aid))
        self.cx.commit()

    def set_approval(self, aid: str, status: str, result: str = "") -> None:
        self.cx.execute("UPDATE approvals SET status=?, result=? WHERE id=?", (status, result, aid))
        self.cx.commit()
