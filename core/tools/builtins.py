"""Core built-ins: ``clock.now``, ``notes``, ``email.send`` (SMTP, AC-18).

``email.send`` lives here but is only offered to a bot that declares email
(see :func:`email_enabled`).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

from core.tools.registry import tool

EMAIL_PER_HOUR = 10
EMAIL_TOOL = "email.send"
EMAIL_CONNECTOR = "smtp"
EMAIL_SECRETS: tuple[str, ...] = (
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "SMTP_FROM",
)
EMAIL_UNAVAILABLE = "email is not available for this bot"


def email_enabled(manifest: dict[str, Any] | None) -> bool:
    """True only when the loaded bot declares email.

    A bot declares email with ``email.send`` in ``tools_allowed`` or an ``smtp``
    entry in ``connectors``. Core alone (no bot) has no email: no setup step, no
    admin tab, no tool, no smtp health entry. Every email check uses this helper.
    """
    if not manifest:
        return False
    tools = manifest.get("tools_allowed") or []
    connectors = manifest.get("connectors") or {}
    return EMAIL_TOOL in tools or EMAIL_CONNECTOR in connectors


def tools_for_bot(names: list[str], manifest: dict[str, Any] | None) -> list[str]:
    """Tool names this bot may use: drops ``email.send`` unless email is enabled."""
    keep = email_enabled(manifest)
    return [n for n in names if n != EMAIL_TOOL or keep]


@tool(
    "clock.now",
    schema={"type": "object", "properties": {}},
    kind="read",
    expose=["chat", "mcp"],
    label="Checking the time",
)
def clock_now(store: Any = None, actor: str = "", **_: Any) -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@tool(
    "notes",
    schema={"type": "object", "properties": {"text": {"type": "string"}}},
    kind="action",
    expose=["chat", "mcp"],
    label="Using notes",
    summarize=lambda a: "saving a note" if a.get("text") else "reading saved notes",
)
def notes(store: Any, text: str | None = None, actor: str = "", **_: Any) -> str:
    if text:
        store.add_note(text)
        return "saved"
    return "\n".join(store.list_notes()) or "(empty)"


def _recipients(to: Any) -> str:
    count = len([p for p in str(to or "").replace(";", ",").split(",") if p.strip()])
    return f"to {count} recipient" + ("" if count == 1 else "s")  # never the address


class EmailDisabled(ValueError):
    pass


class EmailRefused(ValueError):
    pass


def _smtp_settings(store: Any) -> dict[str, str]:
    host = store.get_secret("SMTP_HOST") or ""
    if not host:
        raise EmailDisabled("email.send is disabled until SMTP is set on /setup")
    return {
        "host": host,
        "port": store.get_secret("SMTP_PORT") or "587",
        "user": store.get_secret("SMTP_USER") or "",
        "password": store.get_secret("SMTP_PASSWORD") or "",
        "mail_from": store.get_secret("SMTP_FROM") or store.admin_email() or "bot@localhost",
    }


@tool(
    "email.send",
    schema={
        "type": "object",
        "properties": {
            "to": {"type": "string"},
            "subject": {"type": "string"},
            "body": {"type": "string"},
        },
        "required": ["to", "subject", "body"],
    },
    kind="action",
    expose=["chat", "mcp"],
    label="Sending email",
    summarize=lambda a: _recipients(a.get("to")),
)
def email_send(
    store: Any,
    to: str,
    subject: str,
    body: str,
    actor: str = "",
    smtp_send: Any = None,
    append: Any = None,
    source: str = "chat",
    **_: Any,
) -> str:
    cfg = _smtp_settings(store)
    allow = {a.lower() for a in store.allowlist()}
    if to.lower() not in allow:
        store.log(actor, "email.blocked", f"to={to} result=blocked_allowlist", source=source)
        raise EmailRefused("recipient is not on the allowlist")
    if store.count_action("email.send", time.time() - 3600) >= EMAIL_PER_HOUR:
        store.log(actor, "email.limited", f"to={to} result=rate_limited", source=source)
        raise EmailRefused("at most 10 emails per hour")
    msg = EmailMessage()
    msg["From"] = cfg["mail_from"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        (smtp_send or _smtp_send)(cfg, msg)
    except Exception as exc:
        store.log(actor, "email.send", f"to={to} subject={subject} result=error", source=source)
        raise EmailRefused("send failed") from exc
    store.log(actor, "email.send", f"to={to} subject={subject} result=sent", source=source)
    return "sent" + _copy_to_sent(store, msg, actor, source, append)


def _copy_to_sent(store: Any, msg: EmailMessage, actor: str, source: str, append: Any) -> str:
    """APPEND a copy to the IMAP Sent folder when IMAP is set. A failure never unsends."""
    from core.tools import imap

    cfg = imap.account(store)
    if not cfg["host"]:
        return ""
    try:
        (append or imap.append_sent)(cfg, bytes(msg))
    except Exception as exc:
        store.log(actor, "email.sent_copy", f"result=error {type(exc).__name__}", source=source)
        return " (could not save a copy to Sent)"
    store.log(actor, "email.sent_copy", f"folder={cfg['sent']} result=ok", source=source)
    return " (copy saved to Sent)"


def _smtp_send(cfg: dict[str, str], msg: EmailMessage) -> None:
    """Implicit TLS on 465; any other port uses STARTTLS, which must succeed.

    With a user (a password to send) no TLS means refuse before AUTH. Only a relay with
    no sign-in at all may go without STARTTLS when the server does not offer it.
    """
    from core.tools import mailnet

    port = int(cfg["port"] or "587")
    with mailnet.smtp_open(
        cfg["host"], port, 10, require_tls=bool(cfg["user"]), check=False
    ) as client:
        if cfg["user"]:
            client.login(cfg["user"], cfg["password"])
        client.send_message(msg)
