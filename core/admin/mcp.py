"""Box-admin MCP screen: on/off, mode, token issue/revoke. No GVS-only wording."""

from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.auth import csrf
from core.auth.users import current_actor, require
from core.services import MCP_MODES, issue_token, revoke_token, set_mcp
from core.ui.html import box_name, chrome_nav, esc, labeled, not_found, page, rejected

router = APIRouter()


async def _form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _open(request: Request, action: str = "") -> str:
    return f"<form method=post action={action}>{csrf.field(request)}"


def _nav(gvs: bool) -> str:
    return chrome_nav(gvs=gvs)


def mcp_panel(request: Request) -> str:
    store = request.app.state.store
    enabled = store.mcp_enabled()
    mode = store.mcp_mode()
    options = "".join(
        f"<option value='{m}'{' selected' if m == mode else ''}>{m.replace('_', ' ')}</option>"
        for m in MCP_MODES
    )
    tokens = []
    for row in store.list_mcp_tokens():
        status = "revoked" if row["revoked"] else "active"
        action = f"/admin/mcp/tokens/{esc(row['id'])}/revoke"
        tokens.append(
            f"<li>{esc(row['name'])} ({status}) {_open(request, action)}"
            "<button>Revoke</button></form></li>"
        )
    listed = "".join(tokens) or "<li>None issued</li>"
    return (
        "<p class=muted>Off by default. Tokens are shown once and stored hashed.</p>"
        f"{_open(request, '/admin/mcp')}"
        f"<p><label for=enabled>Enabled</label>"
        f"<input id=enabled name=enabled type=checkbox {'checked' if enabled else ''}></p>"
        f"<p><label for=mode>Mode</label><select id=mode name=mode>{options}</select></p>"
        "<p><button>Save</button></p></form>"
        f"<h2>Tokens</h2><ul>{listed}</ul>"
        f"{_open(request, '/admin/mcp/tokens')}"
        f"{labeled('name', 'Token name')}"
        "<p><button>Issue token</button></p></form>"
    )


@router.get("/admin/mcp")
def mcp_page(request: Request) -> HTMLResponse:
    actor = current_actor(request)
    if not require(actor, "box_admin"):
        return RedirectResponse("/admin/login", status_code=303)  # type: ignore[return-value]
    body = f"<div class=panel><h1>MCP</h1>{mcp_panel(request)}</div>"
    return page(
        "MCP",
        body,
        csrf=csrf.token(request),
        box=box_name(request),
        nav=_nav(actor.is_gvs),
    )


@router.post("/admin/mcp")
async def mcp_save(request: Request) -> Response:
    actor = current_actor(request)
    if not require(actor, "box_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    mode = form.get("mode") or "read_only"
    set_mcp(request.app.state.store, enabled="enabled" in form, mode=mode)
    return RedirectResponse("/admin?tab=mcp", status_code=303)


@router.post("/admin/mcp/tokens")
async def mcp_issue(request: Request) -> Response:
    actor = current_actor(request)
    if not require(actor, "box_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    issued = issue_token(request.app.state.store, form.get("name") or "assistant")
    body = (
        f"<div class=panel><h1>MCP token</h1>"
        f"<p>Shown once. Copy it now.</p>"
        f"<p><code>{esc(issued['token'])}</code></p>"
        "<p><a href=/admin?tab=mcp>Back</a></p></div>"
    )
    return page(
        "MCP token",
        body,
        csrf=csrf.token(request),
        box=box_name(request),
        nav=_nav(actor.is_gvs),
    )


@router.post("/admin/mcp/tokens/{tid}/revoke")
async def mcp_revoke(tid: str, request: Request) -> Response:
    actor = current_actor(request)
    if not require(actor, "box_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    revoke_token(request.app.state.store, tid)
    return RedirectResponse("/admin?tab=mcp", status_code=303)
