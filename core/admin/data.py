"""Bot-admin Data tab (Advanced): retention settings and a bot.db size readout."""

from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from core.auth import csrf
from core.auth.users import current_actor, require
from core.store.conversations import RETENTION_DEFAULTS
from core.ui.html import esc, not_found, rejected

router = APIRouter()

FIELDS = (
    ("retention_visitor_days", "Delete visitor chats after this many days without activity"),
    ("retention_admin_days", "Delete admin chats after this many days without activity"),
    ("retention_log_days", "Keep the activity and decision log this many days"),
)
LABELS = {
    "conversations": "Conversations",
    "messages": "Messages",
    "summaries": "Summaries",
    "lessons": "Lessons",
    "facts": "Facts",
    "activity": "Log rows",
}


def human_bytes(n: int) -> str:
    size = float(n)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} bytes"


def _default_text(days: int) -> str:
    if days:
        return f"Default {days} days. 0 keeps forever."
    return "Default 0 (keep forever)."


def data_panel(request: Request) -> str:
    store = request.app.state.store
    stats = store.db_stats()
    fields = "".join(
        f"<p><label for={key}>{esc(label)}</label>"
        f"<input id={key} name={key} type=number min=0 step=1 inputmode=numeric "
        f"value='{store.retention_days(key)}'>"
        f"<small class=muted> {_default_text(RETENTION_DEFAULTS[key])}</small></p>"
        for key, label in FIELDS
    )
    rows = "".join(
        f"<tr><td>{esc(LABELS[t])}</td><td class=num>{n:,}</td></tr>"
        for t, n in stats["counts"].items()
    )
    saved = (
        "<p class='toast ok' role=status>Retention saved.</p>"
        if request.query_params.get("saved")
        else ""
    )
    return (
        f"{saved}<h2>Retention</h2>"
        f"<form method=post action=/admin/retention>{csrf.field(request)}{fields}"
        "<p class=muted>Cleanup runs daily in the bot (at startup, then every 24 hours); "
        "each run is written to the log.</p><p><button>Save retention</button></p></form>"
        f"<h2>Storage</h2><p>bot.db is <strong id=db-size>{esc(human_bytes(stats['bytes']))}"
        "</strong>.</p>"
        f"<div class=table-wrap><table class=db-table id=db-counts><thead><tr><th>Table</th>"
        f"<th class=num>Rows</th></tr></thead><tbody>{rows}</tbody></table></div>"
    )


@router.post("/admin/retention")
async def save_retention(request: Request) -> Response:
    if not require(current_actor(request), "bot_admin"):
        return not_found(request)
    raw = (await request.body()).decode()
    form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
    if not csrf.valid(request, form):
        return rejected(request)
    store = request.app.state.store
    for key, _ in FIELDS:
        value = (form.get(key) or "").strip()
        if value.isdigit():
            store.set_setting(key, str(int(value)))
    return RedirectResponse("/admin?tab=data&saved=1", status_code=303)
