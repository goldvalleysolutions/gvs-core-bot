"""Core built-ins: ``clock.now``, ``notes``, ``email.send`` (SMTP, AC-18)."""

from __future__ import annotations

import contextlib
import smtplib
import time
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

from core.tools.registry import tool

EMAIL_PER_HOUR = 10


@tool(
    "clock.now",
    schema={"type": "object", "properties": {}},
    kind="read",
    expose=["chat", "mcp"],
)
def clock_now(store: Any = None, actor: str = "", **_: Any) -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@tool(
    "notes",
    schema={"type": "object", "properties": {"text": {"type": "string"}}},
    kind="action",
    expose=["chat", "mcp"],
)
def notes(store: Any, text: str | None = None, actor: str = "", **_: Any) -> str:
    if text:
        store.add_note(text)
        return "saved"
    return "\n".join(store.list_notes()) or "(empty)"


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
        "mail_from": store.get_secret("SMTP_FROM") or store.admin_email() or "box@localhost",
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
)
def email_send(
    store: Any,
    to: str,
    subject: str,
    body: str,
    actor: str = "",
    smtp_send: Any = None,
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
        raise EmailRefused(f"send failed: {exc}") from exc
    store.log(actor, "email.send", f"to={to} subject={subject} result=sent", source=source)
    return "sent"


def _smtp_send(cfg: dict[str, str], msg: EmailMessage) -> None:
    port = int(cfg["port"] or "587")
    with smtplib.SMTP(cfg["host"], port, timeout=10) as client:
        client.ehlo()
        if port == 587:
            with contextlib.suppress(smtplib.SMTPException):
                client.starttls()
        if cfg["user"]:
            client.login(cfg["user"], cfg["password"])
        client.send_message(msg)
