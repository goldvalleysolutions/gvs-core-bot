"""Chat conversations: a sidebar of past chats per owner, plus retention cleanup.

Owner keys: a visitor's ``gvs_uid`` cookie value, or ``admin:<username>`` for a signed-in
bot admin. Every read and delete takes the owner, so one owner never sees or deletes
another owner's conversation (callers turn a miss into 404).
"""

from __future__ import annotations

import time
import uuid
from typing import Any

ADMIN_PREFIX = "admin:"
TITLE_MAX = 60
DAY = 86400.0
# Approved defaults. 0 means keep forever.
RETENTION_DEFAULTS = {
    "retention_visitor_days": 90,
    "retention_admin_days": 0,
    "retention_log_days": 365,
}
# Fixed queries (no string-built SQL) for the Data tab's row counts.
COUNT_SQL = {
    "conversations": "SELECT COUNT(*) FROM conversations",
    "messages": "SELECT COUNT(*) FROM messages",
    "summaries": "SELECT COUNT(*) FROM summaries",
    "lessons": "SELECT COUNT(*) FROM lessons",
    "facts": "SELECT COUNT(*) FROM facts",
    "activity": "SELECT COUNT(*) FROM activity",
}
_STALE_SQL = {
    False: "SELECT id FROM conversations WHERE owner NOT LIKE 'admin:%' AND updated < ?",
    True: "SELECT id FROM conversations WHERE owner LIKE 'admin:%' AND updated < ?",
}


def make_title(text: str) -> str:
    one = " ".join((text or "").split())
    if len(one) <= TITLE_MAX:
        return one or "New chat"
    return one[: TITLE_MAX - 1].rstrip() + "…"


class ConversationsMixin:
    cx: Any

    def _migrate_conversations(self) -> None:
        """Add ``messages.conversation_id``; move each user_key's thread into one
        conversation. Idempotent; no message is dropped or rewritten."""
        cols = {r["name"] for r in self.cx.execute("PRAGMA table_info(messages)")}
        if "conversation_id" not in cols:
            self.cx.execute("ALTER TABLE messages ADD COLUMN conversation_id TEXT")
        self.cx.execute("CREATE INDEX IF NOT EXISTS messages_conv ON messages(conversation_id, id)")
        legacy = self.cx.execute(
            "SELECT user_key, MIN(ts) AS created, MAX(ts) AS updated FROM messages "
            "WHERE conversation_id IS NULL AND user_key NOT LIKE 'mcp:%' GROUP BY user_key"
        ).fetchall()
        for row in legacy:
            first = self.cx.execute(
                "SELECT content FROM messages WHERE user_key=? AND conversation_id IS NULL "
                "AND role='user' ORDER BY id LIMIT 1",
                (row["user_key"],),
            ).fetchone()
            cid = uuid.uuid4().hex
            self.cx.execute(
                "INSERT INTO conversations(id, owner, title, created, updated) VALUES(?,?,?,?,?)",
                (
                    cid,
                    row["user_key"],
                    make_title(first["content"] if first else ""),
                    row["created"],
                    row["updated"],
                ),
            )
            self.cx.execute(
                "UPDATE messages SET conversation_id=? "
                "WHERE user_key=? AND conversation_id IS NULL",
                (cid, row["user_key"]),
            )
        self.cx.commit()

    def create_conversation(self, owner: str, title: str, now: float | None = None) -> str:
        cid = uuid.uuid4().hex
        ts = time.time() if now is None else now
        self.cx.execute(
            "INSERT INTO conversations(id, owner, title, created, updated) VALUES(?,?,?,?,?)",
            (cid, owner, make_title(title), ts, ts),
        )
        self.cx.commit()
        return cid

    def get_conversation(self, owner: str, cid: str) -> dict[str, Any] | None:
        row = self.cx.execute(
            "SELECT * FROM conversations WHERE id=? AND owner=?", (cid or "", owner)
        ).fetchone()
        return dict(row) if row else None

    def conversation_by_id(self, cid: str) -> dict[str, Any] | None:
        """Any owner's conversation (admin review of a pending approval only)."""
        row = self.cx.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
        return dict(row) if row else None

    def list_conversations(self, owner: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.cx.execute(
            "SELECT c.* FROM conversations c WHERE c.owner=? AND EXISTS "
            "(SELECT 1 FROM messages m WHERE m.conversation_id=c.id) "
            "ORDER BY c.updated DESC LIMIT ?",
            (owner, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def latest_conversation(self, owner: str) -> dict[str, Any] | None:
        rows = self.list_conversations(owner, limit=1)
        return rows[0] if rows else None

    def touch_conversation(self, cid: str, now: float | None = None) -> None:
        ts = time.time() if now is None else now
        self.cx.execute("UPDATE conversations SET updated=? WHERE id=?", (ts, cid))
        self.cx.commit()

    def delete_conversation(self, owner: str, cid: str) -> bool:
        if not self.get_conversation(owner, cid):
            return False
        self.cx.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
        self.cx.execute("DELETE FROM conversations WHERE id=? AND owner=?", (cid, owner))
        self.cx.commit()
        return True

    def conversation_messages(self, cid: str, n: int = 200) -> list[dict[str, Any]]:
        rows = self.cx.execute(
            "SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
            (cid, n),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    # Retention ------------------------------------------------------------------------
    def retention_days(self, key: str) -> int:
        raw = self.get_setting(key)  # type: ignore[attr-defined]
        try:
            return max(0, int(raw)) if raw is not None else RETENTION_DEFAULTS[key]
        except ValueError:
            return RETENTION_DEFAULTS[key]

    def _drop_conversations(self, admin: bool, cutoff: float) -> int:
        ids = [r["id"] for r in self.cx.execute(_STALE_SQL[admin], (cutoff,))]
        for cid in ids:
            self.cx.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
            self.cx.execute("DELETE FROM conversations WHERE id=?", (cid,))
        return len(ids)

    def run_retention(self, now: float | None = None) -> dict[str, int]:
        """Delete inactive conversations and old log rows per the retention settings."""
        ts = time.time() if now is None else now
        visitor = self.retention_days("retention_visitor_days")
        admin = self.retention_days("retention_admin_days")
        logs = self.retention_days("retention_log_days")
        out = {"visitor_conversations": 0, "admin_conversations": 0, "log_rows": 0}
        if visitor:
            out["visitor_conversations"] = self._drop_conversations(False, ts - visitor * DAY)
        if admin:
            out["admin_conversations"] = self._drop_conversations(True, ts - admin * DAY)
        if logs:
            cur = self.cx.execute("DELETE FROM activity WHERE ts < ?", (ts - logs * DAY,))
            out["log_rows"] = cur.rowcount
        self.cx.commit()
        detail = ", ".join(f"{k}={v}" for k, v in out.items())
        detail += f" (keep visitor={visitor}d admin={admin}d log={logs}d; 0=forever)"
        self.log("system", "retention.cleanup", detail, source="system")  # type: ignore[attr-defined]
        return out

    def db_stats(self) -> dict[str, Any]:
        path = self.db_path  # type: ignore[attr-defined]
        size = path.stat().st_size if path.exists() else 0
        counts = {t: int(self.cx.execute(sql).fetchone()[0]) for t, sql in COUNT_SQL.items()}
        return {"bytes": size, "counts": counts}
