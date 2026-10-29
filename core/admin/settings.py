"""Tabbed box-admin settings form. Values come from the one SQLite store."""

from __future__ import annotations

import time
from typing import Any

from core.sdk.admin_panel import render_panels
from core.setup.catalog import model_fields, smtp_fields
from core.ui.html import esc, labeled, logs_window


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
) -> str:
    provider = store.get_setting("llm_provider") or "stub"
    preset = store.get_setting("llm_preset") or "openrouter"
    model = store.get_setting("llm_model") or "stub"
    cap = store.get_setting("spend_cap") or "25"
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
    tabs = (
        "<div class=tabs role=tablist>"
        "<button type=button role=tab id=tab-model aria-selected=true "
        "aria-controls=panel-model data-tab=model>Model</button>"
        "<button type=button role=tab id=tab-email aria-selected=false "
        "aria-controls=panel-email data-tab=email>Email</button>"
        "<button type=button role=tab id=tab-look aria-selected=false "
        "aria-controls=panel-look data-tab=look>Look</button>"
        "<button type=button role=tab id=tab-box aria-selected=false "
        "aria-controls=panel-box data-tab=box>This box</button>"
        "<button type=button role=tab id=tab-logs aria-selected=false "
        "aria-controls=panel-logs data-tab=logs>Logs</button>"
        f"{extra_tabs}</div>"
    )
    return (
        f"{tabs}{form_open}"
        f"<section role=tabpanel id=panel-model aria-labelledby=tab-model>"
        f"{model_fields(provider, preset, model, cap)}"
        "<p><button>Save</button></p></section>"
        f"<section role=tabpanel id=panel-email aria-labelledby=tab-email hidden>"
        f"{labeled('allowlist', 'Who can receive mail from this box', value=allow)}"
        f"{smtp_fields(smtp)}<p><button>Save</button></p></section>"
        f"<section role=tabpanel id=panel-look aria-labelledby=tab-look hidden>"
        f"<p><label for=theme>Colors and type (advanced)</label>"
        f"<textarea id=theme name=theme rows=6>{esc(theme)}</textarea></p>"
        "<p><button>Save</button></p></section>"
        f"<section role=tabpanel id=panel-box aria-labelledby=tab-box hidden>"
        f"{extra or '<p class=muted>Nothing extra for this box.</p>'}"
        "<p><button>Save</button></p></section>"
        "</form>"
        f"<section role=tabpanel id=panel-logs aria-labelledby=tab-logs hidden>"
        f"{logs_window(rows)}</section>"
        f"{extra_panels}"
    )
