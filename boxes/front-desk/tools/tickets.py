"""Role-owned maintenance tickets for Front Desk in a Box.

SQLite lives under ``<data_dir>/front-desk/tickets.db``. The core store
never owns this file. No Temporal — the role store is durable enough
for this slice.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.sdk import tool
from core.tools.registry import registered


def _safety() -> Any:
    """Load sibling safety.py (plugin loader does not treat tools/ as a package)."""
    name = "front_desk_safety"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    path = Path(__file__).resolve().parent / "safety.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load safety.classify")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


SLUG = "front-desk"
DEFAULT_PROPERTY = "Maple Court Apartments"
DEFAULT_ONCALL = "555-0140"
SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY,
    ticket_number TEXT UNIQUE NOT NULL,
    unit TEXT NOT NULL,
    summary TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    entry_permission TEXT,
    safety_reason TEXT,
    handoff INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""


def role_data_dir(store: Any) -> Path:
    root = Path(getattr(store, "data_dir", Path("/data")))
    path = root / SLUG
    path.mkdir(parents=True, exist_ok=True)
    return path


def tickets_db(store: Any) -> Path:
    return role_data_dir(store) / "tickets.db"


def _connect(store: Any) -> sqlite3.Connection:
    cx = sqlite3.connect(tickets_db(store))
    cx.row_factory = sqlite3.Row
    cx.executescript(SCHEMA)
    return cx


def _setting(store: Any, key: str, default: str) -> str:
    if store is None:
        return default
    for candidate in (key, key.replace("wiz_", "panel_")):
        value = (store.get_setting(candidate) or "").strip()
        if value:
            return value
    return default


def property_name(store: Any) -> str:
    return _setting(store, "wiz_property", DEFAULT_PROPERTY)


def oncall_number(store: Any) -> str:
    return _setting(store, "wiz_oncall", DEFAULT_ONCALL)


def list_tickets(store: Any) -> list[dict[str, Any]]:
    if store is None:
        return []
    with _connect(store) as cx:
        rows = cx.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def get_ticket(store: Any, ticket_number: str) -> dict[str, Any] | None:
    if store is None or not ticket_number:
        return None
    with _connect(store) as cx:
        row = cx.execute(
            "SELECT * FROM tickets WHERE ticket_number = ?", (ticket_number.strip().upper(),)
        ).fetchone()
    return dict(row) if row else None


def create_ticket(
    store: Any,
    *,
    summary: str,
    unit: str = "",
    entry_permission: str = "",
    priority: str | None = None,
) -> dict[str, Any]:
    safety = _safety()
    gate = safety.classify(summary)
    chosen = safety.merge_priority(gate["priority"], priority)
    handoff = bool(gate["handoff"] or chosen == safety.EMERGENCY)
    status = "HANDED_OFF" if handoff else "OPEN"
    unit_label = (unit or "").strip() or "unspecified"
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _connect(store) as cx:
        nxt = cx.execute("SELECT COALESCE(MAX(id), 0) + 1 AS n FROM tickets").fetchone()["n"]
        number = f"TKT-{1000 + int(nxt)}"
        cx.execute(
            "INSERT INTO tickets(ticket_number, unit, summary, priority, status, "
            "entry_permission, safety_reason, handoff, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                number,
                unit_label,
                summary.strip(),
                chosen,
                status,
                (entry_permission or "").strip(),
                gate["reason"],
                1 if handoff else 0,
                now,
            ),
        )
        cx.commit()
    return {
        "ticket_number": number,
        "unit": unit_label,
        "summary": summary.strip(),
        "priority": chosen,
        "status": status,
        "entry_permission": (entry_permission or "").strip(),
        "safety_reason": gate["reason"],
        "handoff": handoff,
        "property": property_name(store),
        "oncall": oncall_number(store) if handoff else "",
        "policy": gate["policy"],
        "created_at": now,
    }


def tickets_create(
    store: Any = None,
    summary: str = "",
    unit: str = "",
    entry_permission: str = "",
    priority: str = "",
    actor: str = "",
    **_: Any,
) -> str:
    if store is None:
        return json.dumps({"error": "store unavailable"})
    if not (summary or "").strip():
        return json.dumps({"error": "summary is required"})
    return json.dumps(
        create_ticket(
            store,
            summary=summary,
            unit=unit,
            entry_permission=entry_permission,
            priority=priority or None,
        ),
        sort_keys=True,
    )


def tickets_list(store: Any = None, actor: str = "", **_: Any) -> str:
    return json.dumps({"tickets": list_tickets(store)}, sort_keys=True)


def tickets_get(store: Any = None, ticket_number: str = "", actor: str = "", **_: Any) -> str:
    row = get_ticket(store, ticket_number)
    if row is None:
        return json.dumps({"error": "not found", "ticket_number": ticket_number})
    return json.dumps(row, sort_keys=True)


if "tickets.create" not in registered():
    tool(
        "tickets.create",
        schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "unit": {"type": "string"},
                "entry_permission": {"type": "string"},
                "priority": {"type": "string"},
            },
            "required": ["summary"],
        },
        kind="action",
        expose=["chat", "mcp"],
    )(tickets_create)
if "tickets.list" not in registered():
    tool(
        "tickets.list",
        schema={"type": "object", "properties": {}},
        kind="read",
        expose=["chat", "mcp"],
    )(tickets_list)
if "tickets.get" not in registered():
    tool(
        "tickets.get",
        schema={
            "type": "object",
            "properties": {"ticket_number": {"type": "string"}},
            "required": ["ticket_number"],
        },
        kind="read",
        expose=["chat", "mcp"],
    )(tickets_get)
