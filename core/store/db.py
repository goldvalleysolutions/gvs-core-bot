"""The one SQLite store: settings, encrypted secrets, memory, logs, users."""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from core.config import DEFAULT_DB_NAME, DEFAULT_KEY_NAME, DEFAULT_MONTHLY_CAP_USD
from core.store.approvals import ApprovalsMixin
from core.store.conversations import ConversationsMixin
from core.store.crypto import MasterKey
from core.store.schema import SCHEMA

PBKDF2_ROUNDS = 600_000  # OWASP 2023 for PBKDF2-HMAC-SHA256
LEGACY_ROUNDS = 200_000  # hashes stored as "salt$dk" before 0.3 (rehashed on login)
HASH_SCHEME = "pbkdf2_sha256"


def _derive(password: str, salt: bytes, rounds: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds).hex()


def hash_password(password: str, salt: bytes | None = None, rounds: int | None = None) -> str:
    """``pbkdf2_sha256$<rounds>$<salt hex>$<dk hex>``. The round count travels with it."""
    salt = salt or hashlib.sha256(uuid.uuid4().bytes).digest()[:16]
    rounds = rounds or PBKDF2_ROUNDS
    return f"{HASH_SCHEME}${rounds}${salt.hex()}${_derive(password, salt, rounds)}"


def _parts(stored: str) -> tuple[int, bytes, str]:
    if stored.startswith(HASH_SCHEME + "$"):
        _scheme, rounds, salt_hex, dk_hex = stored.split("$", 3)
        return int(rounds), bytes.fromhex(salt_hex), dk_hex
    salt_hex, dk_hex = stored.split("$", 1)  # legacy
    return LEGACY_ROUNDS, bytes.fromhex(salt_hex), dk_hex


def verify_password(password: str, stored: str) -> bool:
    try:
        rounds, salt, dk_hex = _parts(stored)
    except ValueError:
        return False
    return hmac.compare_digest(_derive(password, salt, rounds), dk_hex)


def needs_rehash(stored: str) -> bool:
    """True for legacy or weaker hashes; login then stores a fresh one transparently."""
    try:
        rounds, _salt, _dk = _parts(stored)
    except ValueError:
        return True
    return not stored.startswith(HASH_SCHEME + "$") or rounds < PBKDF2_ROUNDS


USER_ROLE = "user"
MIN_PASSWORD = 12  # admin (setup) and user passwords; existing hashes keep working


def password_problem(password: str) -> str:
    """'' when a new password is acceptable, else a plain message for an inline error."""
    if len(password or "") < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters for the password."
    return ""


class BotStore(ConversationsMixin, ApprovalsMixin):
    """Everything the core saves. Only ``bot.db`` and ``bot.key`` are written."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = data_dir / DEFAULT_DB_NAME
        self.key_path = data_dir / DEFAULT_KEY_NAME
        self.key = MasterKey(self.key_path)
        self.cx = sqlite3.connect(self.db_path, check_same_thread=False)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("PRAGMA journal_mode=DELETE")
        self.cx.execute("PRAGMA foreign_keys=ON")
        self.cx.executescript(SCHEMA)
        self._migrate_mcp_tokens()
        self._migrate_conversations()
        self._migrate_approvals()
        from core.llm.providers import backfill_key_peer

        backfill_key_peer(self)  # upgraded bots: bind the saved key to its provider
        if self.get_setting("bot_id") is None:
            self.set_setting("bot_id", str(uuid.uuid4()))
            self.set_setting("configured", "0")
            self.set_setting("spend_cap", str(DEFAULT_MONTHLY_CAP_USD))
            self.set_setting("llm_provider", "stub")
            self.set_setting("llm_model", "stub")
        if self.get_setting("access_policy") is None:
            self.set_setting("access_policy", "anyone")  # existing bots: nothing breaks
        if self.get_setting("mcp_enabled") is None:
            self.set_setting("mcp_enabled", "0")
            self.set_setting("mcp_mode", "read_only")
        self.cx.commit()

    def close(self) -> None:
        self.cx.close()

    def core_files(self) -> set[str]:
        return {p.name for p in self.data_dir.iterdir() if p.is_file()}

    def get_setting(self, key: str) -> str | None:
        row = self.cx.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return None if row is None else row["value"]

    def set_setting(self, key: str, value: str) -> None:
        self.cx.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)", (key, value))
        self.cx.commit()

    @property
    def bot_id(self) -> str:
        return self.get_setting("bot_id") or ""

    def is_configured(self) -> bool:
        return self.get_setting("configured") == "1"

    def mark_configured(self) -> None:
        self.set_setting("configured", "1")

    def put_secret(self, name: str, value: str) -> None:
        self.cx.execute(
            "INSERT OR REPLACE INTO secrets(name, blob) VALUES(?,?)",
            (name, self.key.encrypt(value)),
        )
        self.cx.commit()

    def get_secret(self, name: str) -> str | None:
        row = self.cx.execute("SELECT blob FROM secrets WHERE name=?", (name,)).fetchone()
        return None if row is None else self.key.decrypt(row["blob"])

    def smtp_ready(self) -> bool:
        return bool(self.get_secret("SMTP_HOST"))

    def create_admin(self, username: str, password: str, email: str) -> int:
        cur = self.cx.execute(
            "INSERT INTO users(username, password_hash, email, role) VALUES(?,?,?,?)",
            (username, hash_password(password), email, "bot_admin"),
        )
        self.cx.commit()
        self.set_setting("email_allowlist", json.dumps([email]))
        return int(cur.lastrowid)

    # Signed-in users (role "user"): chat and user-level bot pages, never admin.
    def create_user(self, username: str, password: str) -> int:
        cur = self.cx.execute(
            "INSERT INTO users(username, password_hash, email, role) VALUES(?,?,?,?)",
            (username, hash_password(password), "", USER_ROLE),
        )
        self.cx.commit()
        return int(cur.lastrowid)

    def list_users(self) -> list[dict[str, Any]]:
        rows = self.cx.execute(
            "SELECT id, username FROM users WHERE role=? ORDER BY username", (USER_ROLE,)
        )
        return [dict(r) for r in rows]

    def delete_user(self, username: str) -> bool:
        row = self.user_by_name(username)
        if not row or row["role"] != USER_ROLE:
            return False
        self.cx.execute("DELETE FROM sessions WHERE user_id=? AND role=?", (row["id"], USER_ROLE))
        self.cx.execute("DELETE FROM users WHERE id=?", (row["id"],))
        self.cx.commit()
        return True

    def set_password(self, username: str, password: str, *, end_sessions: bool = True) -> bool:
        row = self.user_by_name(username)
        if not row:
            return False
        self.cx.execute(
            "UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), row["id"])
        )
        if end_sessions:
            self.cx.execute(
                "DELETE FROM sessions WHERE user_id=? AND role=?", (row["id"], row["role"])
            )
        self.cx.commit()
        return True

    def end_session(self, sid: str) -> None:
        self.cx.execute("DELETE FROM sessions WHERE id=?", (sid,))
        self.cx.commit()

    def access_policy(self) -> str:
        """``anyone`` (no login, the default and what existing bots migrate to) or
        ``signed_in`` (chat and user-level bot pages need a user or admin session)."""
        return "signed_in" if self.get_setting("access_policy") == "signed_in" else "anyone"

    def user_by_name(self, username: str) -> dict[str, Any] | None:
        row = self.cx.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row) if row else None

    def create_session(self, user_id: int, role: str, ttl: int = 86400) -> str:
        sid = uuid.uuid4().hex
        self.cx.execute(
            "INSERT INTO sessions(id, user_id, role, expires) VALUES(?,?,?,?)",
            (sid, user_id, role, time.time() + ttl),
        )
        self.cx.commit()
        return sid

    def session(self, sid: str) -> dict[str, Any] | None:
        row = self.cx.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if row is None or row["expires"] < time.time():
            return None
        return dict(row)

    def seed_role_skills(self, bot_dir: Path, manifest: dict[str, Any]) -> None:
        role = (bot_dir / manifest["role"]).read_text(encoding="utf-8")
        existing = self.cx.execute("SELECT edited, shipped FROM role_doc WHERE id=1").fetchone()
        if existing is None:
            self.cx.execute(
                "INSERT INTO role_doc(id, text, shipped, edited) VALUES(1,?,?,0)", (role, role)
            )
        elif existing["edited"] == 0 and existing["shipped"] != role:
            self.cx.execute("UPDATE role_doc SET text=?, shipped=? WHERE id=1", (role, role))
        skills_root = bot_dir / manifest["skills"]
        for path in sorted(skills_root.glob("*/SKILL.md")):
            name = path.parent.name
            text = path.read_text(encoding="utf-8")
            row = self.cx.execute(
                "SELECT edited, shipped FROM skills WHERE name=?", (name,)
            ).fetchone()
            if row is None:
                self.cx.execute(
                    "INSERT INTO skills(name, text, shipped, edited) VALUES(?,?,?,0)",
                    (name, text, text),
                )
            elif row["edited"] == 0 and row["shipped"] != text:
                self.cx.execute(
                    "UPDATE skills SET text=?, shipped=? WHERE name=?", (text, text, name)
                )
        theme_path = bot_dir / manifest["theme"]
        if theme_path.is_file() and self.cx.execute("SELECT 1 FROM theme_doc").fetchone() is None:
            self.cx.execute(
                "INSERT INTO theme_doc(id, yaml) VALUES(1,?)",
                (theme_path.read_text(encoding="utf-8"),),
            )
        self.cx.commit()

    def role_text(self) -> str:
        row = self.cx.execute("SELECT text FROM role_doc WHERE id=1").fetchone()
        return "" if row is None else row["text"]

    def set_role(self, text: str) -> None:
        self.cx.execute("UPDATE role_doc SET text=?, edited=1 WHERE id=1", (text,))
        self.cx.commit()

    def skills(self) -> list[dict[str, str]]:
        rows = self.cx.execute("SELECT name, text FROM skills ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def set_skill(self, name: str, text: str) -> None:
        self.cx.execute("UPDATE skills SET text=?, edited=1 WHERE name=?", (text, name))
        self.cx.commit()

    def add_message(
        self, user_key: str, role: str, content: str, conversation_id: str | None = None
    ) -> None:
        self.cx.execute(
            "INSERT INTO messages(user_key, role, content, ts, conversation_id) VALUES(?,?,?,?,?)",
            (user_key, role, content, time.time(), conversation_id),
        )
        if conversation_id:
            self.cx.execute(
                "UPDATE conversations SET updated=? WHERE id=?", (time.time(), conversation_id)
            )
        self.cx.commit()

    def recent_messages(
        self, user_key: str, n: int = 20, conversation_id: str | None = None
    ) -> list[dict[str, Any]]:
        """The model's context: one conversation when given, else the user's thread."""
        if conversation_id:
            return self.conversation_messages(conversation_id, n)
        rows = self.cx.execute(
            "SELECT role, content FROM messages WHERE user_key=? ORDER BY id DESC LIMIT ?",
            (user_key, n),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def add_summary(self, user_key: str, text: str) -> None:
        self.cx.execute(
            "INSERT INTO summaries(user_key, text, ts) VALUES(?,?,?)",
            (user_key, text, time.time()),
        )
        self.cx.commit()

    def summaries(self, user_key: str) -> list[str]:
        rows = self.cx.execute(
            "SELECT text FROM summaries WHERE user_key=? ORDER BY id DESC LIMIT 10", (user_key,)
        ).fetchall()
        return [r["text"] for r in rows]

    def add_lesson(self, user_key: str, text: str) -> None:
        self.cx.execute(
            "INSERT INTO lessons(user_key, text, ts) VALUES(?,?,?)",
            (user_key, text, time.time()),
        )
        self.cx.commit()

    def lessons(self, user_key: str) -> list[str]:
        rows = self.cx.execute(
            "SELECT text FROM lessons WHERE user_key=? ORDER BY id DESC LIMIT 10", (user_key,)
        ).fetchall()
        return [r["text"] for r in rows]

    def set_fact(self, user_key: str, key: str, value: str) -> None:
        self.cx.execute(
            "INSERT OR REPLACE INTO facts(user_key, key, value) VALUES(?,?,?)",
            (user_key, key, value),
        )
        self.cx.commit()

    def facts(self, user_key: str) -> dict[str, str]:
        rows = self.cx.execute(
            "SELECT key, value FROM facts WHERE user_key=?", (user_key,)
        ).fetchall()
        return {r["key"]: r["value"] for r in rows}

    def log(self, actor: str, action: str, detail: str, source: str = "chat") -> None:
        self.cx.execute(
            "INSERT INTO activity(ts, actor, action, detail, source) VALUES(?,?,?,?,?)",
            (time.time(), actor, action, detail, source),
        )
        self.cx.commit()

    def activity(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.cx.execute(
            "SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def count_action(self, action: str, since: float) -> int:
        row = self.cx.execute(
            "SELECT COUNT(*) AS n FROM activity WHERE action=? AND ts>=?", (action, since)
        ).fetchone()
        return int(row["n"])

    def use_nonce(self, nonce: str) -> bool:
        if self.cx.execute("SELECT 1 FROM used_nonces WHERE nonce=?", (nonce,)).fetchone():
            return False
        self.cx.execute("INSERT INTO used_nonces(nonce, ts) VALUES(?,?)", (nonce, time.time()))
        self.cx.commit()
        return True

    def add_note(self, text: str) -> None:
        self.cx.execute("INSERT INTO notes(text, ts) VALUES(?,?)", (text, time.time()))
        self.cx.commit()

    def list_notes(self) -> list[str]:
        rows = self.cx.execute("SELECT text FROM notes ORDER BY id").fetchall()
        return [r["text"] for r in rows]

    def add_spend(self, usd: float) -> None:
        month = time.strftime("%Y-%m")
        self.cx.execute(
            "INSERT INTO spend(month, usd) VALUES(?,?) ON CONFLICT(month) DO UPDATE SET usd=usd+?",
            (month, usd, usd),
        )
        self.cx.commit()

    def spent_usd(self) -> float:
        row = self.cx.execute(
            "SELECT usd FROM spend WHERE month=?", (time.strftime("%Y-%m"),)
        ).fetchone()
        return 0.0 if row is None else float(row["usd"])

    def spend_cap(self) -> float:
        return float(self.get_setting("spend_cap") or DEFAULT_MONTHLY_CAP_USD)

    def cap_reached(self) -> bool:
        return self.spent_usd() >= self.spend_cap()

    def theme_yaml(self) -> str:
        row = self.cx.execute("SELECT yaml FROM theme_doc WHERE id=1").fetchone()
        return "" if row is None else row["yaml"]

    def set_theme(self, yaml_text: str) -> None:
        self.cx.execute("INSERT OR REPLACE INTO theme_doc(id, yaml) VALUES(1,?)", (yaml_text,))
        self.cx.commit()

    def admin_email(self) -> str:
        row = self.cx.execute(
            "SELECT email FROM users WHERE role='bot_admin' ORDER BY id LIMIT 1"
        ).fetchone()
        return "" if row is None else row["email"]

    def allowlist(self) -> list[str]:
        raw = self.get_setting("email_allowlist")
        if not raw:
            email = self.admin_email()
            return [email] if email else []
        return json.loads(raw)

    def mcp_enabled(self) -> bool:
        return self.get_setting("mcp_enabled") == "1"

    def set_mcp_enabled(self, enabled: bool) -> None:
        self.set_setting("mcp_enabled", "1" if enabled else "0")

    def mcp_mode(self) -> str:
        return self.get_setting("mcp_mode") or "read_only"

    def set_mcp_mode(self, mode: str) -> None:
        self.set_setting("mcp_mode", mode)

    def _migrate_mcp_tokens(self) -> None:
        """Add scope + expires to stores created before tokens had them."""
        cols = {r["name"] for r in self.cx.execute("PRAGMA table_info(mcp_tokens)")}
        if "scope" not in cols:
            self.cx.execute("ALTER TABLE mcp_tokens ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
        if "expires" not in cols:
            self.cx.execute("ALTER TABLE mcp_tokens ADD COLUMN expires REAL")
        self.cx.commit()

    def add_mcp_token(
        self,
        tid: str,
        name: str,
        token_hash: str,
        scope: str = "",
        expires: float | None = None,
    ) -> None:
        self.cx.execute(
            "INSERT INTO mcp_tokens(id, name, token_hash, created, revoked, scope, expires) "
            "VALUES(?,?,?,?,0,?,?)",
            (tid, name, token_hash, time.time(), scope, expires),
        )
        self.cx.commit()

    def list_mcp_tokens(self) -> list[dict[str, Any]]:
        rows = self.cx.execute(
            "SELECT id, name, created, revoked, scope, expires FROM mcp_tokens "
            "ORDER BY created DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def mcp_token_rows(self) -> list[dict[str, Any]]:
        """All token rows including hashes. Auth compares in the service layer."""
        rows = self.cx.execute(
            "SELECT id, name, token_hash, revoked, scope, expires FROM mcp_tokens"
        ).fetchall()
        return [dict(r) for r in rows]

    def set_mcp_token_expiry(self, tid: str, expires: float | None) -> bool:
        cur = self.cx.execute("UPDATE mcp_tokens SET expires=? WHERE id=?", (expires, tid))
        self.cx.commit()
        return cur.rowcount > 0

    def set_mcp_token_scope(self, tid: str, scope: str) -> bool:
        cur = self.cx.execute(
            "UPDATE mcp_tokens SET scope=? WHERE id=? AND revoked=0", (scope, tid)
        )
        self.cx.commit()
        return cur.rowcount > 0

    def get_mcp_token(self, tid: str) -> dict[str, Any] | None:
        row = self.cx.execute("SELECT * FROM mcp_tokens WHERE id=?", (tid,)).fetchone()
        return dict(row) if row else None

    def revoke_mcp_token(self, tid: str) -> bool:
        cur = self.cx.execute("UPDATE mcp_tokens SET revoked=1 WHERE id=?", (tid,))
        self.cx.commit()
        return cur.rowcount > 0
