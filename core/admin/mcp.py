"""Bot-admin MCP tab: access (off / mode), token table, add / revoke / expiry dialogs.

MCP is the bot's only external interface. A new token's value is shown once, in the
response to its creation (with a ready Claude Desktop snippet), and never stored or
logged: only its SHA-256 is kept.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from core.auth import csrf
from core.auth.users import current_actor, require
from core.services import (
    EXPIRY_DAYS,
    MCP_MODES,
    issue_token,
    revoke_token,
    set_mcp,
    set_token_expiry,
)
from core.services.mcp import (
    set_token_scope_for,
)
from core.ui.html import esc, labeled, not_found, rejected, select_field

router = APIRouter()
MODE_LABELS = {
    "": "Same as bot access",
    "read_only": "Read only",
    "write_with_approval": "Read + write (with approval)",
    "write_without_approval": "Read + write (no approval)",
}
_COPY = "<button type=button class='secondary copy' data-copy={target}>Copy</button>"


async def _form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _open(request: Request, action: str) -> str:
    return f"<form method=post action={action}>{csrf.field(request)}"


def _day(ts: Any) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(float(ts))) if ts else "Never"


def _days_options() -> list[tuple[str, str]]:
    return [(str(d), f"{d} days" if d else "Never expires") for d in EXPIRY_DAYS]


def _status(row: dict[str, Any], now: float) -> str:
    if row["revoked"]:
        return "Revoked"
    if row.get("expires") and float(row["expires"]) <= now:
        return "Expired"
    return "Active"


def _dialog(did: str, title: str, inner: str, *, open_: bool = False) -> str:
    return (
        f"<dialog id={did} class=glass-dialog aria-labelledby={did}-title"
        f"{' open data-autoshow' if open_ else ''}>"
        f"<h2 id={did}-title>{esc(title)}</h2>{inner}</dialog>"
    )


def _close() -> str:
    return "<button type=button class=secondary data-dialog-close>Cancel</button>"


def token_table(request: Request) -> str:
    now = time.time()
    rows: list[str] = []
    dialogs: list[str] = []
    for row in request.app.state.store.list_mcp_tokens():
        tid = esc(row["id"])
        status = _status(row, now)
        live = status != "Revoked"
        actions = (
            f"<button type=button class=secondary data-dialog-open=exp-{tid}>"
            "Adjust expiration</button>"
            f"<button type=button class=secondary data-dialog-open=scope-{tid}>"
            "Adjust scope</button>"
            f"{_open(request, f'/admin/mcp/tokens/{tid}/revoke')}"
            f"<button class='secondary danger' aria-label='Revoke {esc(row['name'])}'>"
            "Revoke</button></form>"
            if live
            else "<span class=muted>None</span>"
        )
        rows.append(
            f"<tr data-token-id={tid}><td>{esc(row['name'])}</td>"
            f"<td>{esc(MODE_LABELS.get(row.get('scope') or '', row.get('scope')))}</td>"
            f"<td>{_day(row['created'])}</td><td>{_day(row.get('expires'))}</td>"
            f"<td>{status}</td><td class=actions>{actions}</td></tr>"
        )
        if live:
            dialogs.append(
                _dialog(
                    f"exp-{tid}",
                    f"Expiration for {row['name']}",
                    _open(request, f"/admin/mcp/tokens/{tid}/expiry")
                    + select_field(f"days-{tid}", "Expires", _days_options(), "90").replace(
                        f"name=days-{tid}", "name=days"
                    )
                    + f"<div class=btn-row>{_close()}<button>Save</button></div></form>",
                )
            )
            dialogs.append(
                _dialog(
                    f"scope-{tid}",
                    f"Scope for {row['name']}",
                    _open(request, f"/admin/mcp/tokens/{tid}/scope")
                    + select_field(
                        f"scope-{tid}",
                        "Scope",
                        [(m, MODE_LABELS[m]) for m in ("", *MCP_MODES)],
                        row.get("scope") or "",
                    ).replace(f"name=scope-{tid}", "name=scope")
                    + f"<div class=btn-row>{_close()}<button>Save</button></div></form>",
                )
            )
    body = "".join(rows) or "<tr><td colspan=6 class=muted>No tokens yet.</td></tr>"
    return (
        "<div class=table-wrap><table class=token-table><caption class=sr-only>MCP tokens"
        "</caption><thead><tr><th scope=col>Name</th><th scope=col>Scope</th>"
        "<th scope=col>Created</th><th scope=col>Expires</th><th scope=col>Status</th>"
        f"<th scope=col>Actions</th></tr></thead><tbody>{body}</tbody></table></div>"
        + "".join(dialogs)
    )


def _slug(request: Request) -> str:
    manifest = request.app.state.manifest() if hasattr(request.app.state, "manifest") else None
    raw = (manifest or {}).get("slug") or (manifest or {}).get("name") or "core-bot"
    return re.sub(r"[^a-z0-9]+", "-", str(raw).lower()).strip("-") or "core-bot"


def claude_config(request: Request, token: str) -> str:
    """Claude Desktop config for this bot (mcp-remote). URL from this request's host."""
    url = f"{request.url.scheme}://{request.url.netloc}/mcp"
    server = {
        "command": "npx",
        "args": ["-y", "mcp-remote", url, "--header", "Authorization:${AUTH_HEADER}"],
        "env": {"AUTH_HEADER": f"Bearer {token}"},
    }
    return json.dumps({"mcpServers": {_slug(request): server}}, indent=2)


def new_token_dialog(request: Request, issued: dict[str, Any]) -> str:
    """One-time reveal. Rendered only in the creation response; nothing here is stored."""
    snippet = claude_config(request, str(issued["token"]))
    return _dialog(
        "new-token",
        "Token created",
        "<p>Copy it now. It is shown once and cannot be shown again.</p>"
        f"<p class=copy-row><code id=new-token-value>{esc(issued['token'])}</code>"
        f"{_COPY.format(target='new-token-value')}</p>"
        "<h3>Connect from Claude Desktop</h3>"
        f"<pre class=snippet><code id=claude-config>{esc(snippet)}</code></pre>"
        f"<p>{_COPY.format(target='claude-config')}</p>"
        "<p class=hint>Paste into ~/Library/Application Support/Claude/"
        "claude_desktop_config.json (macOS). MCP must be On, then restart Claude Desktop."
        "</p><div class=btn-row><button type=button data-dialog-close>Done</button></div>",
        open_=True,
    )


def mcp_panel(request: Request, issued: dict[str, Any] | None = None) -> str:
    store = request.app.state.store
    access = store.mcp_mode() if store.mcp_enabled() else "off"
    choices = [("off", "Off"), *[(m, MODE_LABELS[m]) for m in MCP_MODES]]
    add = _dialog(
        "add-token",
        "Add token",
        _open(request, "/admin/mcp/tokens")
        + labeled(
            "token-name", "Name", required=True, placeholder="e.g. Claude on Mike's Mac"
        ).replace("name=token-name", "name=name")
        + select_field(
            "token-scope", "Scope", [(m, MODE_LABELS[m]) for m in ("", *MCP_MODES)], ""
        ).replace("name=token-scope", "name=scope")
        + select_field("token-days", "Expires", _days_options(), "90").replace(
            "name=token-days", "name=days"
        )
        + f"<div class=btn-row>{_close()}<button>Create token</button></div></form>",
    )
    return (
        "<p class=muted>MCP is how assistants such as Claude connect to this bot. It is the "
        "only external interface. A token's scope can narrow, never widen, the access below."
        "</p>"
        f"{_open(request, '/admin/mcp')}"
        + select_field("access", "Access", choices, access)
        + "<p><button>Save</button></p></form>"
        "<div class=section-head><h2>Tokens</h2>"
        "<button type=button data-dialog-open=add-token>Add token</button></div>"
        + token_table(request)
        + add
        + (new_token_dialog(request, issued) if issued else "")
    )


def _admin(request: Request) -> bool:
    return require(current_actor(request), "bot_admin")


@router.get("/admin/mcp")
def mcp_page(request: Request) -> Response:
    if not _admin(request):
        return RedirectResponse("/admin/login", status_code=303)
    return RedirectResponse("/admin?tab=mcp", status_code=303)


@router.post("/admin/mcp")
async def mcp_save(request: Request) -> Response:
    if not _admin(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    access = form.get("access") or "off"
    if access == "off":
        set_mcp(request.app.state.store, enabled=False)
    elif access in MCP_MODES:
        set_mcp(request.app.state.store, enabled=True, mode=access)
    return RedirectResponse("/admin?tab=mcp", status_code=303)


@router.post("/admin/mcp/tokens")
async def mcp_issue(request: Request) -> Response:
    from core.admin.screens import admin_page  # screens imports this module

    if not _admin(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    scope = form.get("scope") if form.get("scope") in MCP_MODES else ""
    issued = issue_token(
        request.app.state.store,
        (form.get("name") or "assistant").strip()[:80] or "assistant",
        scope,
        form.get("days") or "90",
    )
    resp = admin_page(request, tab="mcp", issued=issued)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.post("/admin/mcp/tokens/{tid}/revoke")
async def mcp_revoke(tid: str, request: Request) -> Response:
    if not _admin(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    revoke_token(request.app.state.store, tid)
    return RedirectResponse("/admin?tab=mcp", status_code=303)


@router.post("/admin/mcp/tokens/{tid}/expiry")
async def mcp_expiry(tid: str, request: Request) -> Response:
    if not _admin(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    set_token_expiry(request.app.state.store, tid, form.get("days") or "0")
    return RedirectResponse("/admin?tab=mcp", status_code=303)


@router.post("/admin/mcp/tokens/{tid}/scope")
async def mcp_scope(tid: str, request: Request) -> Response:
    if not _admin(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    scope = form.get("scope") if form.get("scope") in MCP_MODES else ""
    set_token_scope_for(request.app.state.store, tid, scope or "")
    return RedirectResponse("/admin?tab=mcp", status_code=303)
