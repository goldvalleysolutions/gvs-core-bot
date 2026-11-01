"""Mail account step: provider presets, IMAP + SMTP fields, and a no-send connection test.

Generic: any bot that declares email gets the SMTP half; a bot that also declares an
``imap`` connector gets the IMAP half. One app password serves both (``SMTP_PASSWORD``;
IMAP falls back to it). The test logs in to IMAP (EXAMINE INBOX, read-only) and to SMTP
(EHLO, STARTTLS/SSL, AUTH) and never sends mail.
"""

from __future__ import annotations

import smtplib
from typing import Any

from core.setup.catalog import smtp_fields
from core.tools import imap
from core.ui.html import esc, labeled, select_field

PRESETS: dict[str, dict[str, str]] = {
    "gmail": {
        "label": "Gmail / Google Workspace",
        "IMAP_HOST": "imap.gmail.com",
        "IMAP_PORT": "993",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "587",
        "IMAP_SENT": "[Gmail]/Sent Mail",
    },
    "zoho": {
        "label": "Zoho Mail",
        "IMAP_HOST": "imap.zoho.com",
        "IMAP_PORT": "993",
        "SMTP_HOST": "smtp.zoho.com",
        "SMTP_PORT": "587",
        "IMAP_SENT": "Sent",
    },
    "m365": {
        "label": "Outlook / Microsoft 365",
        "IMAP_HOST": "outlook.office365.com",
        "IMAP_PORT": "993",
        "SMTP_HOST": "smtp.office365.com",
        "SMTP_PORT": "587",
        "IMAP_SENT": "Sent Items",
    },
    "custom": {"label": "Other (enter servers)"},
}
IMAP_SECRETS = ("IMAP_HOST", "IMAP_PORT", "IMAP_SENT")
SMTP_SECRETS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
HELP = (
    "Use an app password, not your normal password (Gmail and Microsoft 365 need 2-step "
    "sign-in on first). Some Microsoft 365 tenants turn IMAP off; ask your admin."
)


def apply_preset(form: dict[str, str]) -> dict[str, str]:
    """Blank server fields take the chosen preset's values; typed values always win."""
    out = dict(form)
    for key, value in PRESETS.get(form.get("mail_preset") or "custom", {}).items():
        if key != "label" and not out.get(key):
            out[key] = value
    return out


def mail_fields(
    values: dict[str, str] | None = None,
    *,
    with_imap: bool,
    results: list[tuple[bool, str]] | None = None,
) -> str:
    values = values or {}
    preset = values.get("mail_preset") or "custom"
    bits = [
        select_field(
            "mail_preset", "Mail provider", [(k, v["label"]) for k, v in PRESETS.items()], preset
        ),
        f"<p class=muted>{esc(HELP)}</p>",
        smtp_fields(values),
    ]
    if with_imap:
        bits += [
            labeled(
                "IMAP_HOST",
                "Incoming mail server (IMAP)",
                value=values.get("IMAP_HOST") or "",
                placeholder="imap.example.com",
                hint="Leave blank to use the provider's server.",
            ),
            labeled("IMAP_PORT", "IMAP port", value=values.get("IMAP_PORT") or "993"),
            labeled(
                "IMAP_SENT",
                "Sent folder",
                value=values.get("IMAP_SENT") or "",
                placeholder="Sent",
                hint="Sent mail is copied here. The inbox is only read, never changed.",
            ),
        ]
    if results:
        items = "".join(
            f"<li class={'ok' if ok else 'error'}>{'PASS' if ok else 'FAIL'}: {esc(msg)}</li>"
            for ok, msg in results
        )
        bits.append(f"<ul id=mail-test-result role=status aria-live=polite>{items}</ul>")
    bits.append(
        "<p><button type=submit name=action value=test_mail class=secondary id=test-mail>"
        "Test connection</button></p>"
    )
    return "".join(bits)


def smtp_check(cfg: dict[str, str], timeout: float = 10) -> tuple[bool, str]:
    """EHLO + STARTTLS (when offered, required on 587) or SSL (465) + AUTH. Sends nothing."""
    host, port = cfg.get("SMTP_HOST") or "", int(cfg.get("SMTP_PORT") or "587")
    if not host:
        return False, "SMTP: no outgoing mail server set."
    try:
        cls = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
        with cls(host, port, timeout=timeout) as client:
            client.ehlo()
            if port != 465 and client.has_extn("starttls"):
                client.starttls()
                client.ehlo()
            elif port == 587:
                return False, "SMTP: the server does not offer STARTTLS on 587."
            if not client.has_extn("auth"):
                return True, "SMTP: connected (the server asked for no sign-in)."
            client.login(cfg.get("SMTP_USER") or "", cfg.get("SMTP_PASSWORD") or "")
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP: sign-in failed. Check the email and app password."
    except (OSError, smtplib.SMTPException) as exc:
        return False, f"SMTP: cannot connect to {host}:{port} ({type(exc).__name__})."
    return True, "SMTP: connected and signed in (no mail sent)."


def connection_test(
    values: dict[str, str], *, with_imap: bool, opener: Any = imap.open_client
) -> list[tuple[bool, str]]:
    results = []
    if with_imap:
        cfg = {
            "host": values.get("IMAP_HOST") or "",
            "port": int(values.get("IMAP_PORT") or "993"),
            "user": values.get("SMTP_USER") or "",
            "password": values.get("SMTP_PASSWORD") or "",
        }
        results.append(imap.check_login(cfg, opener))
    results.append(smtp_check(values))
    return results
