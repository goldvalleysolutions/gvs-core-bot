"""Bot-admin and GVS HTML screens. GVS paths 404 for everyone else."""

from __future__ import annotations

import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.admin.mcp import mcp_panel
from core.admin.settings import (
    active_tab,
    panel_hidden,
    settings_form,
    tab_button,
)
from core.auth import csrf
from core.auth.token import TokenError
from core.auth.users import (
    current_actor,
    login_admin,
    login_gvs,
    require,
    set_session_cookie,
)
from core.llm.check import save_allowed
from core.llm.providers import label as provider_label
from core.llm.providers import saved_peer
from core.setup.catalog import DEFAULT_ADMIN_USERNAME
from core.setup.llm_step import GATE_MESSAGE, save_model, test_json
from core.tools.builtins import email_enabled
from core.ui.html import (
    bot_name,
    chrome_nav,
    esc,
    labeled,
    mask_secret,
    not_found,
    page,
    reference_panel,
    rejected,
    toast,
)
from core.ui.theme import FOOTER_TEXT

router = APIRouter()


async def _form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _nav(gvs: bool) -> str:
    return chrome_nav(gvs=gvs)


def _open(request: Request, action: str = "", extra: str = "") -> str:
    act = f" action={action}" if action else ""
    return f"<form method=post{act}>{csrf.field(request)}{extra}"


def _login_form(request: Request, flash: str = "") -> str:
    note = toast(flash) if flash else ""
    return (
        "<h1>Bot admin login</h1>"
        f"{note}{_open(request)}"
        + labeled(
            "username",
            "Username",
            value=DEFAULT_ADMIN_USERNAME,
            extra="autocomplete=username",
        )
        + labeled(
            "password",
            "Password",
            kind="password",
            extra="autocomplete=current-password",
        )
        + "<p><button>Log in</button></p></form>"
        + "<p class=muted>Social login is planned later. Sign in with the admin "
        "username for now.</p>"
    )


@router.get("/admin/login")
def admin_login_page(request: Request) -> HTMLResponse:
    if current_actor(request):
        return RedirectResponse("/admin", status_code=303)  # type: ignore[return-value]
    return page(
        "Admin login",
        _login_form(request),
        csrf=csrf.token(request),
        bot=bot_name(request),
        card=True,
        nav=_nav(False),
    )


@router.post("/admin/login")
async def admin_login(request: Request) -> Response:
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    sid = login_admin(
        request.app.state.store,
        form.get("username") or DEFAULT_ADMIN_USERNAME,
        form.get("password") or "",
    )
    if not sid:
        return page(
            "Admin login",
            _login_form(request, "Could not sign in. Check the username and password."),
            status=401,
            csrf=csrf.token(request),
            bot=bot_name(request),
            card=True,
            nav=_nav(False),
        )
    resp = RedirectResponse("/admin", status_code=303)
    set_session_cookie(resp, sid)
    return resp


def _approvals_list(request: Request) -> str:
    rows = request.app.state.store.list_approvals("pending")
    items = []
    for row in rows:
        aid = esc(row["id"])
        items.append(
            "<li>"
            f"{esc(row['tool'])} {esc(row['args'])} "
            f"{_open(request, f'/admin/approvals/{aid}/approve')}"
            "<button>Approve</button></form> "
            f"{_open(request, f'/admin/approvals/{aid}/reject')}"
            "<button>Reject</button></form></li>"
        )
    return "".join(items) or "<li>None pending</li>"


def _has_email(request: Request) -> bool:
    try:
        return email_enabled(request.app.state.manifest())
    except Exception:
        return False


@router.get("/admin")
def admin_home(request: Request) -> HTMLResponse:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return RedirectResponse("/admin/login", status_code=303)  # type: ignore[return-value]
    store = request.app.state.store
    key = store.get_secret("LLM_API_KEY")
    allow = ", ".join(store.allowlist())
    loaded = request.app.state.loaded
    has_email = _has_email(request)
    current = active_tab(request.query_params.get("tab"), email=has_email)
    extra_tabs = (
        tab_button("api", "API", active=current)
        + tab_button("approvals", "Approvals", active=current)
        + tab_button("mcp", "MCP", active=current)
    )
    extra_panels = (
        f"<section role=tabpanel id=panel-api aria-labelledby=tab-api"
        f"{panel_hidden('api', current)}>"
        f"{reference_panel(request.app.openapi())}</section>"
        f"<section role=tabpanel id=panel-approvals aria-labelledby=tab-approvals"
        f"{panel_hidden('approvals', current)}>"
        f"<ul>{_approvals_list(request)}</ul></section>"
        f"<section role=tabpanel id=panel-mcp aria-labelledby=tab-mcp"
        f"{panel_hidden('mcp', current)}>"
        f"{mcp_panel(request)}</section>"
    )
    body = (
        f"<div class=panel><h1>{esc(bot_name(request))} settings</h1>"
        + (toast(GATE_MESSAGE) if request.query_params.get("untested") else "")
        + f"<p class=muted>Provider: {esc(provider_label(saved_peer(store)))} · "
        f"model: {esc(store.get_setting('llm_model'))} · "
        f"cap: ${esc(store.spend_cap())} · spent: ${esc(round(store.spent_usd(), 4))}</p>"
        f"<p>API key: {esc(mask_secret(key)) or 'not set'}</p>"
        + (f"<p>Email allowlist: {esc(allow)}</p>" if has_email else "")
        + settings_form(
            store,
            panels=loaded.get("panels") or [],
            wizard=loaded.get("wizard") or [],
            is_gvs=actor.is_gvs,
            form_open=_open(request, "/admin/settings"),
            extra_tabs=extra_tabs,
            extra_panels=extra_panels,
            active=current,
            email=has_email,
        )
        + "</div>"
    )
    return page(
        f"{bot_name(request)} settings",
        body,
        csrf=csrf.token(request),
        bot=bot_name(request),
        nav=_nav(actor.is_gvs),
        layout="wide",
    )


@router.post("/admin/test-model")
async def admin_test_model(request: Request) -> Response:
    if not require(current_actor(request), "bot_admin"):
        return not_found(request)
    return await test_json(request)


@router.post("/admin/settings")
async def admin_save(request: Request) -> Response:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    store = request.app.state.store
    untested = False
    if form.get("provider") or form.get("model") or form.get("api_key"):
        # Model changes need a passing Test model; everything else on the form still saves.
        if save_allowed(store, form, keep_saved=True):
            save_model(store, form)
        else:
            untested = True
    if form.get("spend_cap"):
        store.set_setting("spend_cap", form["spend_cap"])
    if form.get("theme"):
        store.set_theme(form["theme"])
    if _has_email(request):
        if "allowlist" in form:
            emails = [e.strip() for e in form["allowlist"].split(",") if e.strip()]
            store.set_setting("email_allowlist", json.dumps(emails))
        for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"):
            if form.get(name):
                store.put_secret(name, form[name])
    for key, value in form.items():
        if key.startswith("panel_") or key.startswith("wiz_"):
            store.set_setting(key, value)
    if untested:
        return RedirectResponse("/admin?tab=model&untested=1", status_code=303)
    return RedirectResponse("/admin", status_code=303)


@router.get("/admin/approvals")
def approvals_page(request: Request) -> HTMLResponse:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return RedirectResponse("/admin/login", status_code=303)  # type: ignore[return-value]
    pending = _approvals_list(request)
    body = f"<div class=panel><h1>Approvals</h1><ul>{pending}</ul></div>"
    return page(
        "Approvals",
        body,
        csrf=csrf.token(request),
        bot=bot_name(request),
        nav=_nav(actor.is_gvs),
    )


@router.post("/admin/approvals/{aid}/approve")
async def approvals_approve(aid: str, request: Request) -> Response:
    from core.services import approve as do_approve

    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    allowed = json.loads(request.app.state.store.get_setting("tools_allowed") or "[]")
    do_approve(request.app.state.store, aid, actor.name, allowed)
    return RedirectResponse("/admin?tab=approvals", status_code=303)


@router.post("/admin/approvals/{aid}/reject")
async def approvals_reject(aid: str, request: Request) -> Response:
    from core.services import reject as do_reject

    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    do_reject(request.app.state.store, aid, actor.name)
    return RedirectResponse("/admin?tab=approvals", status_code=303)


@router.get("/gvs/login")
def gvs_login(request: Request) -> Response:
    token = request.query_params.get("token")
    if not token:
        return not_found(request)
    try:
        sid = login_gvs(request.app.state.store, token)
    except TokenError:
        return not_found(request)
    resp = RedirectResponse("/gvs/role", status_code=303)
    set_session_cookie(resp, sid)
    return resp


def _gvs(request: Request) -> HTMLResponse | None:
    actor = current_actor(request)
    if not require(actor, "gvs"):
        return not_found(request)
    return None


@router.get("/gvs/role")
def gvs_role(request: Request) -> HTMLResponse:
    denied = _gvs(request)
    if denied:
        return denied
    text = request.app.state.store.role_text()
    return page(
        "Role",
        f"<div class=panel><h1>Role</h1>"
        f"{_open(request)}<p><label for=text>Role</label>"
        f"<textarea id=text name=text rows=16>{esc(text)}</textarea></p>"
        "<p><button>Save</button></p></form></div>",
        csrf=csrf.token(request),
        bot=bot_name(request),
        nav=_nav(True),
    )


@router.post("/gvs/role")
async def gvs_role_save(request: Request) -> Response:
    if _gvs(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    request.app.state.store.set_role(form.get("text") or "")
    request.app.state.store.log("gvs", "role_edit", "role saved", source="gvs")
    return RedirectResponse("/gvs/role", status_code=303)


@router.get("/gvs/skills")
def gvs_skills(request: Request) -> HTMLResponse:
    if _gvs(request):
        return not_found(request)
    blocks = []
    for skill in request.app.state.store.skills():
        hidden = f"<input type=hidden name=name value='{esc(skill['name'])}'>"
        sid = esc(skill["name"])
        blocks.append(
            f"<h2>{sid}</h2>"
            f"{_open(request, extra=hidden)}"
            f"<p><label for=text_{sid}>Skill</label>"
            f"<textarea id=text_{sid} name=text rows=12>{esc(skill['text'])}</textarea></p>"
            "<p><button>Save</button></p></form>"
        )
    return page(
        "Skills",
        f"<div class=panel><h1>Skills</h1>{''.join(blocks)}</div>",
        csrf=csrf.token(request),
        bot=bot_name(request),
        nav=_nav(True),
    )


@router.post("/gvs/skills")
async def gvs_skills_save(request: Request) -> Response:
    if _gvs(request):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    name, text = form.get("name") or "", form.get("text") or ""
    if name:
        request.app.state.store.set_skill(name, text)
        request.app.state.store.log("gvs", "skill_edit", f"name={name}", source="gvs")
    return RedirectResponse("/gvs/skills", status_code=303)


@router.get("/gvs/memory")
def gvs_memory(request: Request) -> HTMLResponse:
    if _gvs(request):
        return not_found(request)
    store = request.app.state.store
    facts = store.facts("visitor")
    return page(
        "Memory",
        f"<div class=panel><h1>Memory</h1><p>Facts: {esc(facts)}</p>"
        f"<p>Summaries: {esc(store.summaries('visitor'))}</p></div>",
        bot=bot_name(request),
        nav=_nav(True),
    )


@router.get("/gvs/activity")
def gvs_activity(request: Request) -> HTMLResponse:
    if _gvs(request):
        return not_found(request)
    rows = "".join(
        f"<li>{esc(r['ts'])} {esc(r['action'])} {esc(r['detail'][:120])}</li>"
        for r in request.app.state.store.activity()
    )
    return page(
        "Activity",
        f"<div class=panel><h1>Activity</h1><ul>{rows}</ul></div>",
        bot=bot_name(request),
        nav=_nav(True),
    )


@router.get("/gvs")
@router.get("/gvs/users")
def gvs_home(request: Request) -> HTMLResponse:
    if _gvs(request):
        return not_found(request)
    return page(
        "GVS",
        f"<div class=panel><h1>GVS</h1><p>{esc(FOOTER_TEXT)}</p></div>",
        bot=bot_name(request),
        nav=_nav(True),
    )
