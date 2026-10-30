"""Tabbed bot-admin settings form. Values come from the one SQLite store."""

from __future__ import annotations

import time
from typing import Any

from core.sdk.admin_panel import render_panels
from core.setup.catalog import model_buttons, model_fields, smtp_fields
from core.ui.html import esc, labeled, logs_window

ADMIN_TABS = (
    "model",
    "email",
    "look",
    "bot",
    "logs",
    "api",
    "approvals",
    "mcp",
)


ADMIN_TEST_URL = "/admin/test-model"


def tab_button(name: str, label: str, *, active: str) -> str:
    selected = "true" if name == active else "false"
    return (
        f"<button type=button role=tab id=tab-{name} aria-selected={selected} "
        f"aria-controls=panel-{name} data-tab={name}>{label}</button>"
    )


def panel_hidden(name: str, active: str) -> str:
    return "" if name == active else " hidden"


def active_tab(raw: str | None, *, email: bool = True) -> str:
    if raw == "email" and not email:
        return "model"
    return raw if raw in ADMIN_TABS else "model"


def _wizard_fields(wizard: list[dict[str, Any]], store: Any) -> str:
    bits: list[str] = []
    for item in wizard:
        bits.append(f"<h2>{esc(item.get('title') or item['name'])}</h2>")
        fields = item.get("fields") or [{"name": item["name"], "label": item["name"]}]
        for field in fields:
            fname = f"wiz_{field['name']}"
            value = store.get_setting(fname) or field.get("default") or ""
            bits.append(labeled(fname, field.get("label") or field["name"], value=value))
    return "".join(bits)


def _panel_values(panels: list[dict[str, Any]], store: Any) -> dict[str, str]:
    values: dict[str, str] = {}
    for panel in panels:
        for field in panel.get("fields") or []:
            name = field.get("name") or "field"
            key = f"panel_{name}"
            values[key] = store.get_setting(key) or ""
    return values


def _format_ts(raw: Any) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(raw)))
    except (TypeError, ValueError, OverflowError, OSError):
        return str(raw)


def settings_form(
    store: Any,
    *,
    panels: list[dict[str, Any]],
    wizard: list[dict[str, Any]],
    is_gvs: bool,
    form_open: str,
    extra_tabs: str = "",
    extra_panels: str = "",
    active: str = "model",
    email: bool = False,
) -> str:
    """Admin tabs. The Email tab and panel appear only when the bot uses email."""
    provider = store.get_setting("llm_provider") or "stub"
    preset = store.get_setting("llm_preset") or "openrouter"
    model = store.get_setting("llm_model") or "stub"
    cap = store.get_setting("spend_cap") or "25"
    key_saved = bool(store.get_secret("LLM_API_KEY"))
    allow = ", ".join(store.allowlist())
    smtp = {
        name: store.get_secret(name) or ""
        for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_FROM")
    }
    theme = store.theme_yaml()
    rows = [
        {
            "ts": _format_ts(row.get("ts")),
            "action": row.get("action") or "",
            "detail": row.get("detail") or "",
        }
        for row in store.activity()
    ]
    extra = _wizard_fields(wizard, store) + render_panels(
        panels, is_gvs, values=_panel_values(panels, store)
    )
    email_panel = (
        (
            f"<section role=tabpanel id=panel-email aria-labelledby=tab-email"
            f"{panel_hidden('email', active)}>"
            f"{labeled('allowlist', 'Who can receive mail from this bot', value=allow)}"
            f"{smtp_fields(smtp)}<p><button>Save</button></p></section>"
        )
        if email
        else ""
    )
    tabs = (
        "<div class=tabs role=tablist>"
        f"{tab_button('model', 'Model', active=active)}"
        f"{tab_button('email', 'Email', active=active) if email else ''}"
        f"{tab_button('look', 'Look', active=active)}"
        f"{tab_button('bot', 'This bot', active=active)}"
        f"{tab_button('logs', 'Logs', active=active)}"
        f"{extra_tabs}</div>"
    )
    return (
        f"{tabs}{form_open}"
        f"<section role=tabpanel id=panel-model aria-labelledby=tab-model"
        f"{panel_hidden('model', active)}>"
        f"{model_fields(provider, preset, model, cap, key_saved=key_saved)}"
        f"{model_buttons('Save', enabled=True, test_url=ADMIN_TEST_URL, saved_ok=True)}"
        "</section>"
        f"{email_panel}"
        f"<section role=tabpanel id=panel-look aria-labelledby=tab-look"
        f"{panel_hidden('look', active)}>"
        f"<p><label for=theme>Colors and type (advanced)</label>"
        f"<textarea id=theme name=theme rows=6>{esc(theme)}</textarea></p>"
        "<p><button>Save</button></p></section>"
        f"<section role=tabpanel id=panel-bot aria-labelledby=tab-bot"
        f"{panel_hidden('bot', active)}>"
        f"{extra or '<p class=muted>Nothing extra for this bot.</p>'}"
        "<p><button>Save</button></p></section>"
        "</form>"
        f"<section role=tabpanel id=panel-logs aria-labelledby=tab-logs"
        f"{panel_hidden('logs', active)}>"
        f"{logs_window(rows)}</section>"
        f"{extra_panels}"
    )
