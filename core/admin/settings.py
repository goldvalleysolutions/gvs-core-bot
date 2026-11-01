"""Tabbed bot-admin settings form. Values come from the one SQLite store."""

from __future__ import annotations

import time
from typing import Any

from core.llm.providers import effective_model, key_peer, normalize
from core.sdk.admin_panel import render_panels
from core.setup.catalog import model_buttons, model_fields, smtp_fields
from core.ui.approvals import decisions_table
from core.ui.html import esc, labeled, logs_window

ADMIN_TABS = ("model", "email", "bot", "logs", "users", "mcp", "data")
# Shown only when the admin ticks "Advanced settings" (persisted as ``ui_advanced``).
ADVANCED_TABS = frozenset({"logs", "mcp", "data"})
# The Look (theme YAML) tab is parked: code kept, hidden from the strip for now.
SHOW_LOOK = False


ADMIN_TEST_URL = "/admin/test-model"
ADMIN_MODELS_URL = "/admin/models"
ADMIN_KEY_URL = "/admin/api-key"


def tab_button(name: str, label: str, *, active: str, advanced: bool = True) -> str:
    selected = "true" if name == active else "false"
    adv = " data-advanced" if name in ADVANCED_TABS else ""
    hide = " hidden" if name in ADVANCED_TABS and not advanced else ""
    return (
        f"<button type=button role=tab id=tab-{name} aria-selected={selected} "
        f"aria-controls=panel-{name} data-tab={name}{adv}{hide}>{esc(label)}</button>"
    )


def advanced_on(store: Any) -> bool:
    return store.get_setting("ui_advanced") == "1"


def advanced_toggle(form_open: str, on: bool) -> str:
    """The Advanced checkbox. bot.js shows/hides tabs at once and saves via fetch;
    without JS the Apply button posts the same form."""
    checked = " checked" if on else ""
    return (
        f"{form_open}"
        "<label class=adv-toggle><input type=checkbox id=advanced name=advanced value=1"
        f"{checked}> Advanced settings <small class=muted>(Logs, MCP, Data)</small></label>"
        "<noscript><button class=secondary>Apply</button></noscript></form>"
    )


def panel_hidden(name: str, active: str) -> str:
    return "" if name == active else " hidden"


def active_tab(raw: str | None, *, email: bool = True, advanced: bool = True) -> str:
    if raw == "email" and not email:
        return "model"
    if raw in ADVANCED_TABS and not advanced:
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


def jobs_fields(jobs: list[dict[str, Any]], store: Any, typed: dict[str, str] | None = None) -> str:
    """Bot timezone + one schedule field per scheduled job (only when the bot has jobs).

    ``typed`` (a form that was not saved) refills what the admin entered."""
    if not jobs:
        return ""
    typed = typed or {}
    bits = [
        "<h2>Schedules</h2>",
        labeled(
            "timezone",
            "Time zone",
            value=typed.get("timezone", store.get_setting("timezone") or ""),
            placeholder="America/New_York",
            hint="Your time zone, e.g. America/New_York. Blank uses the server's time.",
        ),
    ]
    for job in jobs:
        bits.append(
            labeled(
                f"job_schedule_{job['name']}",
                f"{job['name'].replace('_', ' ').capitalize()} schedule",
                value=typed.get(f"job_schedule_{job['name']}", job.get("schedule") or "off"),
                hint="When it runs, e.g. daily 07:00, or off to run only on demand. "
                "Advanced: a five-field cron line such as 0 9 * * 1-5.",
            )
        )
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
    name: str = "This bot",
    advanced: bool = True,
    jobs: list[dict[str, Any]] | None = None,
    typed: dict[str, str] | None = None,
) -> str:
    """Admin tabs. The Email tab and panel appear only when the bot uses email."""
    provider = store.get_setting("llm_provider") or "stub"
    preset = store.get_setting("llm_preset") or "openrouter"
    model = effective_model(normalize(provider, preset), store.get_setting("llm_model"))
    cap = store.get_setting("spend_cap") or "25"
    key_for = key_peer(store)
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
    extra = (
        _wizard_fields(wizard, store)
        + jobs_fields(jobs or [], store, typed)
        + render_panels(panels, is_gvs, values=_panel_values(panels, store))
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
        "<div class=tabs role=tablist aria-label=Settings>"
        f"{tab_button('model', 'Model', active=active)}"
        f"{tab_button('email', 'Email', active=active) if email else ''}"
        f"{tab_button('look', 'Look', active=active) if SHOW_LOOK else ''}"
        f"{tab_button('bot', name, active=active)}"
        f"{tab_button('logs', 'Logs', active=active, advanced=advanced)}"
        f"{extra_tabs}</div>"
    )
    look_panel = (
        f"<section role=tabpanel id=panel-look aria-labelledby=tab-look"
        f"{panel_hidden('look', active)}>"
        f"<p><label for=theme>Colors and type (advanced)</label>"
        f"<textarea id=theme name=theme rows=6>{esc(theme)}</textarea></p>"
        "<p><button>Save</button></p></section>"
        if SHOW_LOOK
        else ""
    )
    return (
        f"{tabs}{form_open}"
        f"<section role=tabpanel id=panel-model aria-labelledby=tab-model"
        f"{panel_hidden('model', active)}>"
        + model_fields(
            provider,
            preset,
            model,
            cap,
            key_saved=bool(key_for),
            key_for=key_for,
            models_url=ADMIN_MODELS_URL,
            reveal_url=ADMIN_KEY_URL,
        )
        + f"{model_buttons('Save', enabled=True, test_url=ADMIN_TEST_URL, saved_ok=True)}"
        "</section>"
        f"{email_panel}"
        f"{look_panel}"
        f"<section role=tabpanel id=panel-bot aria-labelledby=tab-bot"
        f"{panel_hidden('bot', active)}>"
        f"{extra or '<p class=muted>Nothing extra for this bot.</p>'}"
        "<p><button>Save</button></p></section>"
        "</form>"
        f"<section role=tabpanel id=panel-logs aria-labelledby=tab-logs"
        f"{panel_hidden('logs', active)}>"
        f"{decisions_table(store.decisions())}{logs_window(rows)}</section>"
        f"{extra_panels}"
    )
