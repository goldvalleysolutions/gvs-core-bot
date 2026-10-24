"""Manager-facing ticket board at ``/r/front-desk/``. Role-owned SQLite only."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from core.ui.html import esc, page

router = APIRouter()
SLUG = "front-desk"


def _rows(store: Any) -> list[dict[str, Any]]:
    path = Path(store.data_dir) / SLUG / "tickets.db"
    if not path.is_file():
        return []
    cx = sqlite3.connect(path)
    cx.row_factory = sqlite3.Row
    try:
        rows = cx.execute(
            "SELECT ticket_number, unit, summary, priority, status, created_at "
            "FROM tickets ORDER BY id DESC"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        cx.close()
    return [dict(row) for row in rows]


@router.get("/")
def board(request: Request) -> object:
    rows = _rows(request.app.state.store)
    items = []
    for row in rows:
        items.append(
            "<tr>"
            f"<td>{esc(row['ticket_number'])}</td>"
            f"<td>{esc(row['priority'])}</td>"
            f"<td>{esc(row['status'])}</td>"
            f"<td>{esc(row['unit'])}</td>"
            f"<td>{esc(row['summary'])}</td>"
            f"<td>{esc(row['created_at'])}</td>"
            "</tr>"
        )
    table = (
        "<table><thead><tr>"
        "<th>Ticket</th><th>Priority</th><th>Status</th>"
        "<th>Unit</th><th>Summary</th><th>Opened</th>"
        "</tr></thead><tbody>"
        + ("".join(items) or "<tr><td colspan=6>No tickets yet.</td></tr>")
        + "</tbody></table>"
    )
    body = (
        "<div class=panel><h1>Front desk tickets</h1>"
        "<p class=muted>Maple Court demo — fictional units only. "
        "JSON: <a href=/r/front-desk/tickets>/r/front-desk/tickets</a>.</p>"
        f"{table}</div>"
    )
    return page(
        "Front desk tickets",
        body,
        box="Front Desk in a Box",
        nav="<a href=/>Chat</a> <a href=/admin>Admin</a>",
    )


@router.get("/tickets")
def tickets_json(request: Request) -> JSONResponse:
    return JSONResponse({"tickets": _rows(request.app.state.store)})
