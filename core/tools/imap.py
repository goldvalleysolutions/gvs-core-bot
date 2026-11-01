"""Read-only IMAP connector (stub + live) and the one write Core allows: APPEND to Sent.

Reading never changes the mailbox: the folder is opened with ``EXAMINE`` (read-only),
bodies are fetched with ``BODY.PEEK`` (no ``\\Seen``), and :class:`ReadOnlyClient`
refuses every command that could set flags, delete, copy or move. Sync is incremental
by UID (cursor ``imap.uidvalidity`` / ``imap.last_uid`` in settings), capped per run by
message count and body size. :func:`append_sent` (used by ``email.send``) is separate
and is the only path that writes to the mailbox.

Passwords only travel over TLS: implicit TLS on 993, required STARTTLS on 143 (refused
before LOGIN otherwise), verified certificates, and only public addresses unless
``MAIL_ALLOW_PRIVATE_HOSTS=1`` (see :mod:`core.tools.mailnet`).

Secrets: ``IMAP_HOST``, ``IMAP_PORT`` (993 = SSL), ``IMAP_USER`` / ``IMAP_PASSWORD``
(fall back to ``SMTP_USER`` / ``SMTP_PASSWORD``: one app password), ``IMAP_SENT``.
"""

from __future__ import annotations

import contextlib
import email
import email.policy
import imaplib
import re
import smtplib
import socket
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from core.sdk.connector import Connector
from core.tools import mailnet

MAX_MESSAGES = 500
MAX_BODY_BYTES = 64_000
WINDOW_DAYS = 7
READ_COMMANDS = frozenset({"SEARCH", "FETCH"})
FETCH_ATOMS = frozenset(
    {"UID", "RFC822.SIZE", "FLAGS", "INTERNALDATE", "ENVELOPE", "BODYSTRUCTURE"}
)
# Strict section grammar: [], [HEADER], [TEXT], [n(.n)*], [n.MIME], [n.HEADER|TEXT],
# [HEADER.FIELDS (atoms)], [HEADER.FIELDS.NOT (atoms)]; atoms are [A-Za-z0-9-] only.
_ATOMS = r"\((?:[A-Za-z0-9-]+)(?: [A-Za-z0-9-]+)*\)"
_SECTION = (
    r"(?:"
    r"|(?:\d+(?:\.\d+)*\.)?(?:HEADER|TEXT)"
    r"|\d+(?:\.\d+)*(?:\.MIME)?"
    rf"|(?:\d+(?:\.\d+)*\.)?HEADER\.FIELDS(?:\.NOT)? {_ATOMS}"
    r")"
)
_PEEK = re.compile(
    rf"(?:BODY|BINARY)\.PEEK\[{_SECTION}\](?:<\d+(?:\.\d+)?>)?", re.IGNORECASE | re.ASCII
)
_SEARCH_OK = re.compile(r"[A-Za-z0-9:*,.\- ]+", re.ASCII)  # literal space only, no CR/LF
_CONTROL = ("\r", "\n", "\0")
# Raw clients live here, keyed by an opaque token; the wrapper holds only the token.
_CLIENTS: dict[object, Any] = {}


def quote(name: str) -> str:
    """An IMAP quoted string: ``[Gmail]/Sent Mail`` -> ``"[Gmail]/Sent Mail"``."""
    if any(c in name for c in "\r\n\0"):
        raise ValueError("bad mailbox name")
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def fetch_items_allowed(spec: str) -> bool:
    """Allow-list: UID, RFC822.SIZE, FLAGS, INTERNALDATE, ENVELOPE, BODYSTRUCTURE and
    ``BODY.PEEK[...]`` / ``BINARY.PEEK[...]``. Anything else (RFC822, RFC822.TEXT,
    ``BODY[...]``, ``BINARY[...]``, macros like ALL/FULL) is refused."""
    text = spec.strip()
    if any(c in text for c in _CONTROL):
        return False
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    if not text.strip():
        return False
    rest = _PEEK.sub(" ", text)
    if any(c in rest for c in "()[]<>"):
        return False
    return all(w.isascii() and w.upper() in FETCH_ATOMS for w in rest.split())


class ReadOnlyViolation(RuntimeError):
    """A write command was attempted through the read-only client."""


def _check_uid(command: Any, args: tuple[Any, ...]) -> str:
    """Full UID allow-list: READ_COMMANDS only, SEARCH/FETCH arguments validated."""
    raw = str(command).strip()
    if not raw.isascii():
        raise ReadOnlyViolation("UID command not allowed (read-only)")
    cmd = raw.upper()
    if cmd not in READ_COMMANDS:
        raise ReadOnlyViolation(f"UID {cmd} is not allowed (read-only)")
    if cmd == "SEARCH" and not (args and all(_SEARCH_OK.fullmatch(str(a)) for a in args)):
        raise ReadOnlyViolation("SEARCH arguments not allowed")
    if cmd == "FETCH":
        if len(args) != 2 or not re.fullmatch(r"[0-9:*,]+", str(args[0]), re.ASCII):
            raise ReadOnlyViolation("FETCH needs a UID set and items")
        if not fetch_items_allowed(str(args[1])):
            raise ReadOnlyViolation("FETCH items not allowed (read-only, PEEK only)")
    return cmd


def _dispatch(token: object, op: Any, *args: Any) -> Any:
    """The ONLY code that touches a registered raw client; every check runs here first.

    Order: op allow-list, CR/LF/NUL in any argument, per-op argument rules (UID: the full
    READ_COMMANDS + SEARCH/FETCH validation; EXAMINE: one quoted mailbox, readonly=True;
    LOGIN: two strings; LOGOUT: none). Only then is the raw client looked up.
    """
    # Exact built-in str only (no subclasses, no bytes): a subclass could fake __str__ and
    # pass the checks while imaplib sends its real content. Normalise to plain str and
    # validate + send exactly those values.
    if type(op) is not str or not all(type(a) is str for a in args):
        raise ReadOnlyViolation("arguments must be plain strings")
    op = str.__str__(op)
    args = tuple(str.__str__(a) for a in args)
    if op not in ("login", "examine", "uid", "logout"):
        raise ReadOnlyViolation(f"{op} is not allowed (read-only)")
    for a in args:
        if any(c in str(a) for c in _CONTROL):
            raise ReadOnlyViolation("control characters are not allowed")
    if op == "uid":
        if not args:
            raise ReadOnlyViolation("UID needs a command")
        cmd = _check_uid(args[0], args[1:])
        args = (cmd, *args[1:])
    elif op == "examine":
        if len(args) != 1 or not re.fullmatch(r'"(?:[^"\\]|\\.)*"', str(args[0])):
            raise ReadOnlyViolation("EXAMINE needs one quoted mailbox")
    elif op == "login":
        if len(args) != 2:
            raise ReadOnlyViolation("LOGIN needs a user and a password")
    elif args:
        raise ReadOnlyViolation("LOGOUT takes no arguments")
    client = _CLIENTS.get(token)
    if client is None:
        raise ReadOnlyViolation("client is closed")
    if op == "login":
        return client.login(*args)
    if op == "examine":
        return client.select(args[0], readonly=True), client.untagged_responses
    if op == "uid":
        return client.uid(*args)
    _CLIENTS.pop(token, None)
    return client.logout()


class ReadOnlyClient:
    """Only LOGIN, EXAMINE, UID SEARCH, UID FETCH (allow-listed, PEEK only) and LOGOUT.

    The raw client sits in a module-private registry keyed by an opaque token; this object
    holds only the token (no closure, no attribute reaches the client). Every method,
    including ``_call``, goes through :func:`_dispatch`, which runs the op allow-list and
    the full UID/SEARCH/FETCH checks before the client is touched. Every argument of
    every command is refused if it contains CR, LF or NUL, so nothing can be smuggled as
    an extra command line. This guards against mistakes, not against code running in the
    same process (which could import the module and read the registry).
    """

    __slots__ = ("_token",)

    def __init__(self, client: Any) -> None:
        token = object()
        _CLIENTS[token] = client
        object.__setattr__(self, "_token", token)

    def _call(self, op: str, *args: Any) -> Any:
        return _dispatch(object.__getattribute__(self, "_token"), op, *args)

    def __setattr__(self, name: str, value: Any) -> None:
        raise ReadOnlyViolation("read-only client")

    def login(self, user: str, password: str) -> None:
        self._call("login", user, password)

    def examine(self, folder: str = "INBOX") -> int:
        (typ, _), untagged = self._call("examine", quote(folder))  # imaplib sends EXAMINE
        if typ != "OK":
            raise imaplib.IMAP4.error("cannot open the folder")
        validity = untagged.get("UIDVALIDITY", [b"0"])[0]
        return int(validity)

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        return _dispatch(object.__getattribute__(self, "_token"), "uid", command, *args)

    def logout(self) -> None:
        with contextlib.suppress(Exception):  # closing a dead connection is fine
            self._call("logout")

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


class _PinnedIMAP(imaplib.IMAP4):
    """Connects to the checked IP (no DNS rebinding); TLS still verifies ``host``."""

    def __init__(self, host: str, ip: str, port: int, timeout: float) -> None:
        self._ip = ip
        super().__init__(host, port, timeout=timeout)

    def _create_socket(self, timeout: float | None) -> socket.socket:
        return socket.create_connection((self._ip, self.port), timeout)


class _PinnedIMAPSSL(imaplib.IMAP4_SSL):
    def __init__(self, host: str, ip: str, port: int, timeout: float) -> None:
        self._ip = ip
        super().__init__(host, port, ssl_context=mailnet.ssl_context(), timeout=timeout)

    def _create_socket(self, timeout: float | None) -> socket.socket:
        sock = socket.create_connection((self._ip, self.port), timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


def open_client(cfg: dict[str, Any], timeout: float = 15) -> Any:
    """A logged-in raw ``imaplib`` client over TLS only.

    993: implicit TLS. Any other allowed port: STARTTLS must be offered and succeed before
    LOGIN; otherwise :class:`mailnet.TLSRequired` and the password is never sent.
    """
    host, port = str(cfg["host"]), int(cfg["port"])
    ip = mailnet.resolve(host, port, "imap")
    if port == 993:
        client: Any = _PinnedIMAPSSL(host, ip, port, timeout)
    else:
        client = _PinnedIMAP(host, ip, port, timeout)
        try:
            if "STARTTLS" not in client.capabilities:
                raise mailnet.TLSRequired("the server does not offer STARTTLS")
            typ, _ = client.starttls(ssl_context=mailnet.ssl_context())
            if typ != "OK":
                raise mailnet.TLSRequired("STARTTLS failed")
        except Exception:
            with contextlib.suppress(Exception):
                client.shutdown()
            raise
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
        truncated=cut or size > len(raw),  # bytes on the server vs bytes fetched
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


def plain_error(exc: BaseException) -> str:
    """Plain words for a mail connection failure; never the class name or the address."""
    if isinstance(exc, mailnet.MailTargetRefused):
        return "That server address or port is not allowed. Use the provider's mail server."
    if isinstance(exc, mailnet.TLSRequired) or "ssl" in type(exc).__name__.lower():
        return "The server did not offer a secure (TLS) connection, so no password was sent."
    if isinstance(exc, (imaplib.IMAP4.error, smtplib.SMTPAuthenticationError)):
        return "The server refused the password. Check the email and app password."
    return "Nothing answered at that address and port — check the server and port."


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
    except Exception as exc:
        return False, "IMAP: " + plain_error(exc)
    return True, "IMAP: signed in and opened the inbox (read-only)."


def append_sent(cfg: dict[str, Any], raw: bytes, opener: Any = open_client) -> None:
    """Save a sent message to the Sent folder (flag \\Seen). The only IMAP write."""
    client = opener(cfg)
    try:
        when = imaplib.Time2Internaldate(time.time())
        typ, _ = client.append(quote(cfg.get("sent") or "Sent"), "(\\Seen)", when, raw)
        if typ != "OK":
            raise imaplib.IMAP4.error("APPEND refused")
    finally:
        with contextlib.suppress(Exception):
            client.logout()
