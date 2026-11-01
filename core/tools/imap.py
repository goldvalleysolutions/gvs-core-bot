"""Read-only IMAP connector (stub + live) and the one write Core allows: APPEND to Sent.

Reading never changes the mailbox: the folder is opened with ``EXAMINE`` (read-only),
bodies are fetched with ``BODY.PEEK`` (no ``\\Seen``), and :class:`ReadOnlyClient`
refuses every command that could set flags, delete, copy or move. Sync is incremental
by UID (cursor ``imap.uidvalidity`` / ``imap.last_uid`` in settings), capped per run by
message count and body size. :func:`append_sent` (used by ``email.send``) is separate
and is the only path that writes to the mailbox.

Secrets: ``IMAP_HOST``, ``IMAP_PORT`` (993 = SSL), ``IMAP_USER`` / ``IMAP_PASSWORD``
(fall back to ``SMTP_USER`` / ``SMTP_PASSWORD``: one app password), ``IMAP_SENT``.
"""

from __future__ import annotations

import contextlib
import email
import email.policy
import imaplib
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from core.sdk.connector import Connector

MAX_MESSAGES = 500
MAX_BODY_BYTES = 64_000
WINDOW_DAYS = 7
READ_COMMANDS = frozenset({"SEARCH", "FETCH"})
HEADERS = "FROM TO CC SUBJECT DATE MESSAGE-ID"


class ReadOnlyViolation(RuntimeError):
    """A write command was attempted through the read-only client."""


class ReadOnlyClient:
    """Wraps an ``imaplib`` client; only LOGIN, EXAMINE, UID SEARCH/FETCH (PEEK), LOGOUT."""

    def __init__(self, client: Any) -> None:
        self._c = client

    def login(self, user: str, password: str) -> None:
        self._c.login(user, password)

    def examine(self, folder: str = "INBOX") -> int:
        typ, _ = self._c.select(folder, readonly=True)  # imaplib sends EXAMINE
        if typ != "OK":
            raise imaplib.IMAP4.error(f"cannot open {folder}")
        validity = self._c.untagged_responses.get("UIDVALIDITY", [b"0"])[0]
        return int(validity)

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        cmd = command.upper()
        if cmd not in READ_COMMANDS:
            raise ReadOnlyViolation(f"UID {cmd} is not allowed (read-only)")
        if cmd == "FETCH" and "BODY[" in " ".join(args).upper().replace("BODY.PEEK[", ""):
            raise ReadOnlyViolation("FETCH must use BODY.PEEK (read-only)")
        return self._c.uid(cmd, *args)

    def logout(self) -> None:
        with contextlib.suppress(Exception):  # closing a dead connection is fine
            self._c.logout()

    def __getattr__(self, name: str) -> Any:
        raise ReadOnlyViolation(f"{name} is not allowed (read-only)")


@dataclass
class MailMessage:
    uid: int
    sender: str
    to: str
    subject: str
    date: str
    message_id: str
    size: int
    body: str = ""
    truncated: bool = False

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class SyncResult:
    uidvalidity: int
    last_uid: int
    messages: list[MailMessage] = field(default_factory=list)
    more: bool = False  # the cap stopped this run; call again for the rest


def account(store: Any) -> dict[str, Any]:
    get = store.get_secret
    port = int(get("IMAP_PORT") or "993")
    return {
        "host": get("IMAP_HOST") or "",
        "port": port,
        "user": get("IMAP_USER") or get("SMTP_USER") or "",
        "password": get("IMAP_PASSWORD") or get("SMTP_PASSWORD") or "",
        "sent": get("IMAP_SENT") or "Sent",
    }


def open_client(cfg: dict[str, Any], timeout: float = 15) -> Any:
    """A logged-in raw ``imaplib`` client (SSL on 993, else STARTTLS when offered)."""
    if cfg["port"] == 993:
        client: Any = imaplib.IMAP4_SSL(cfg["host"], cfg["port"], timeout=timeout)
    else:
        client = imaplib.IMAP4(cfg["host"], cfg["port"], timeout=timeout)
        if "STARTTLS" in client.capabilities:
            client.starttls()
    client.login(cfg["user"], cfg["password"])
    return client


def _text(msg: Any, cap: int) -> tuple[str, bool]:
    part = msg.get_body(preferencelist=("plain", "html")) if msg.is_multipart() else msg
    try:
        text = part.get_content() if part is not None else ""
    except Exception:
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace") if part else ""
    text = str(text)
    return (text[:cap], len(text) > cap)


def _parse(uid: int, size: int, raw: bytes, cap: int) -> MailMessage:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    body, cut = _text(msg, cap)
    return MailMessage(
        uid=uid,
        sender=str(msg.get("From", "")),
        to=str(msg.get("To", "")),
        subject=str(msg.get("Subject", "")),
        date=str(msg.get("Date", "")),
        message_id=str(msg.get("Message-ID", "")),
        size=size,
        body=body,
        truncated=cut or size > cap,
    )


def _fetch_items(data: list[Any]) -> list[tuple[int, int, bytes]]:
    out = []
    for item in data:
        if not isinstance(item, tuple):
            continue
        meta = item[0].decode("ascii", "replace").upper()
        words = meta.replace("(", " ").split()
        uid = int(words[words.index("UID") + 1]) if "UID" in words else 0
        size = int(words[words.index("RFC822.SIZE") + 1]) if "RFC822.SIZE" in words else 0
        out.append((uid, size, item[1]))
    return out


class ImapConnector(Connector):
    """``stub`` serves ``fixtures`` (list of raw RFC 822 bytes); ``live`` talks IMAP."""

    name = "imap"

    def __init__(
        self,
        mode: str = "stub",
        cfg: dict[str, Any] | None = None,
        fixtures: list[bytes] | None = None,
        max_messages: int = MAX_MESSAGES,
        max_body: int = MAX_BODY_BYTES,
        window_days: int = WINDOW_DAYS,
        opener: Any = open_client,
    ) -> None:
        if mode not in ("stub", "live"):
            raise ValueError("mode must be stub or live")
        self.mode, self.cfg, self.fixtures = mode, cfg or {}, fixtures or []
        self.max_messages, self.max_body, self.window_days = max_messages, max_body, window_days
        self._opener = opener

    def sync(self, uidvalidity: int = 0, last_uid: int = 0, folder: str = "INBOX") -> SyncResult:
        if self.mode == "stub":
            return self._sync_stub(uidvalidity, last_uid)
        client = ReadOnlyClient(self._opener(self.cfg))
        try:
            validity = client.examine(folder)
            if validity != uidvalidity:
                last_uid = 0  # mailbox was rebuilt: start over
            since = (datetime.now(UTC) - timedelta(days=self.window_days)).strftime("%d-%b-%Y")
            _, data = client.uid("SEARCH", f"UID {last_uid + 1}:*", "SINCE", since)
            uids = sorted(int(u) for u in (data[0] or b"").split() if int(u) > last_uid)
            todo, more = uids[: self.max_messages], len(uids) > self.max_messages
            result = SyncResult(validity, todo[-1] if todo else last_uid, more=more)
            if todo:
                ids = ",".join(str(u) for u in todo)
                part = f"BODY.PEEK[]<0.{self.max_body}>"
                _, rows = client.uid("FETCH", ids, f"(UID RFC822.SIZE {part})")
                for uid, size, raw in _fetch_items(rows):
                    result.messages.append(_parse(uid, size, raw, self.max_body))
            return result
        finally:
            client.logout()

    def _sync_stub(self, uidvalidity: int, last_uid: int) -> SyncResult:
        if uidvalidity != 1:
            last_uid = 0
        rows = [(i + 1, raw) for i, raw in enumerate(self.fixtures) if i + 1 > last_uid]
        todo = rows[: self.max_messages]
        msgs = [_parse(u, len(r), r[: self.max_body], self.max_body) for u, r in todo]
        return SyncResult(1, todo[-1][0] if todo else last_uid, msgs, len(rows) > len(todo))


def sync_store(store: Any, connector: ImapConnector) -> list[MailMessage]:
    """One capped incremental run; saves the UID cursor in settings."""
    res = connector.sync(
        int(store.get_setting("imap.uidvalidity") or 0),
        int(store.get_setting("imap.last_uid") or 0),
    )
    store.set_setting("imap.uidvalidity", str(res.uidvalidity))
    store.set_setting("imap.last_uid", str(res.last_uid))
    return res.messages


def check_login(cfg: dict[str, Any], opener: Any = open_client) -> tuple[bool, str]:
    """IMAP check for setup: log in and EXAMINE INBOX. Never changes anything."""
    if not cfg.get("host"):
        return False, "IMAP: no incoming mail server set."
    try:
        client = ReadOnlyClient(opener(cfg, timeout=10))
        try:
            client.examine("INBOX")
        finally:
            client.logout()
    except imaplib.IMAP4.error:
        return False, "IMAP: sign-in failed. Check the email and app password."
    except OSError as exc:
        return False, f"IMAP: cannot reach {cfg['host']}:{cfg['port']} ({type(exc).__name__})."
    return True, "IMAP: signed in and opened the inbox (read-only)."


def append_sent(cfg: dict[str, Any], raw: bytes, opener: Any = open_client) -> None:
    """Save a sent message to the Sent folder (flag \\Seen). The only IMAP write."""
    client = opener(cfg)
    try:
        when = imaplib.Time2Internaldate(time.time())
        typ, _ = client.append(cfg.get("sent") or "Sent", "(\\Seen)", when, raw)
        if typ != "OK":
            raise imaplib.IMAP4.error("APPEND refused")
    finally:
        with contextlib.suppress(Exception):
            client.logout()
