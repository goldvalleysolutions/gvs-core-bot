"""Bot-admin and GVS HTML screens. GVS paths 404 for everyone else."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from core.admin.data import data_panel
from core.admin.mcp import mcp_panel
from core.admin.settings import (
    active_tab,
    advanced_on,
    advanced_toggle,
    panel_hidden,
    settings_form,
    tab_button,
)
from core.admin.users import users_panel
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
from core.llm.providers import normalize, saved_key_for, saved_peer
from core.sdk.jobs import parse_schedule
from core.security import client_ip
from core.setup.catalog import DEFAULT_ADMIN_USERNAME
from core.setup.llm_step import GATE_MESSAGE, models_json, save_model, test_json
from core.tools.builtins import email_enabled
from core.ui.html import (
    bot_name,
    chrome_nav,
    esc,
    labeled,
    not_found,
    page,
    rejected,
    toast,
)
from core.ui.theme import FOOTER_TEXT

router = APIRouter()


async def _form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _nav(gvs: bool, current: str = "/admin", pending: int = 0) -> str:
    return chrome_nav(gvs=gvs, current=current, pending=pending)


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
    actor = current_actor(request)
    if actor and actor.is_admin:  # a signed-in *user* still sees the admin login form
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
    store = request.app.state.store
    username = form.get("username") or DEFAULT_ADMIN_USERNAME
    ip = client_ip(request.scope)
    limiter = request.app.state.login_limiter
    wait = limiter.locked_for("admin", username, ip)
    flash = ""
    status = 401
    sid = None
    if wait:
        store.log(username[:40], "login.locked", f"admin ip={ip}", source="auth")
        flash = f"Too many failed attempts. Try again in {max(1, int(wait // 60) + 1)} minutes."
        status = 429
    else:
        sid = login_admin(store, username, form.get("password") or "")
        if sid:
            limiter.succeeded("admin", username, ip)
        else:
            store.log(username[:40], "login.failed", f"admin ip={ip}", source="auth")
            if limiter.failed("admin", username, ip):
                store.log(username[:40], "login.locked", f"admin ip={ip} 15m", source="auth")
                flash, status = "Too many failed attempts. Try again in 15 minutes.", 429
            else:
                flash = "Could not sign in. Check the username and password."
    if not sid:
        return page(
            "Admin login",
            _login_form(request, flash),
            status=status,
            csrf=csrf.token(request),
            bot=bot_name(request),
            card=True,
            nav=_nav(False),
        )
    resp = RedirectResponse("/admin", status_code=303)
    set_session_cookie(resp, sid)
    return resp


def _has_email(request: Request) -> bool:
    try:
        return email_enabled(request.app.state.manifest())
    except Exception:
        return False


def admin_page(
    request: Request,
    *,
    tab: str | None = None,
    issued: dict[str, Any] | None = None,
    typed: dict[str, str] | None = None,
    problem: str = "",
) -> HTMLResponse:
    """The tabbed admin page. ``issued`` (a just-created MCP token) is rendered once."""
    actor = current_actor(request)
    store = request.app.state.store
    loaded = request.app.state.loaded
    has_email = _has_email(request)
    advanced = advanced_on(store)
    current = active_tab(tab, email=has_email, advanced=advanced)
    name = bot_name(request)
    extra_tabs = (
        tab_button("users", "Users", active=current)
        + tab_button("mcp", "MCP", active=current, advanced=advanced)
        + tab_button("data", "Data", active=current, advanced=advanced)
    )
    extra_panels = (
        f"<section role=tabpanel id=panel-users aria-labelledby=tab-users"
        f"{panel_hidden('users', current)}>{users_panel(request)}</section>"
        f"<section role=tabpanel id=panel-mcp aria-labelledby=tab-mcp"
        f"{panel_hidden('mcp', current)}>"
        f"{mcp_panel(request, issued)}</section>"
        f"<section role=tabpanel id=panel-data aria-labelledby=tab-data"
        f"{panel_hidden('data', current)}>{data_panel(request)}</section>"
    )
    body = (
        f"<div class=panel><div class=settings-head><h1>{esc(name)} settings</h1>"
        + advanced_toggle(_open(request, "/admin/advanced"), advanced)
        + "</div>"
        + (toast(GATE_MESSAGE) if request.query_params.get("untested") else "")
        + (toast(problem) if problem else "")
        + f"<p class=muted>Provider: {esc(provider_label(saved_peer(store)))} · "
        f"model: {esc(store.get_setting('llm_model'))} · "
        f"cap: ${esc(store.spend_cap())} · spent: ${esc(round(store.spent_usd(), 4))}</p>"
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
            name=name,
            advanced=advanced,
            jobs=request.app.state.jobs.status(),
            typed=typed,
        )
        + "</div>"
    )
    return page(
        f"{name} settings",
        body,
        csrf=csrf.token(request),
        bot=name,
        nav=_nav(actor.is_gvs, pending=store.pending_total()),
        layout="wide",
    )


@router.get("/admin")
def admin_home(request: Request) -> HTMLResponse:
    if not require(current_actor(request), "bot_admin"):
        return RedirectResponse("/admin/login", status_code=303)  # type: ignore[return-value]
    return admin_page(request, tab=request.query_params.get("tab"))


@router.post("/admin/advanced")
async def admin_advanced(request: Request) -> Response:
    """Persist the Advanced settings checkbox (bot.js posts it with fetch)."""
    if not require(current_actor(request), "bot_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    on = form.get("advanced") == "1"
    request.app.state.store.set_setting("ui_advanced", "1" if on else "0")
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"advanced": on})
    return RedirectResponse("/admin", status_code=303)


@router.get("/admin/api-key")
def admin_api_key(request: Request) -> Response:
    """The saved model key, for the eye toggle. Bot admin only; never logged or cached."""
    if not require(current_actor(request), "bot_admin"):
        return JSONResponse({"key": ""}, status_code=404)
    # Only for the provider the key was saved for, named by the page's selected provider.
    peer = normalize(request.query_params.get("provider") or "")
    key = saved_key_for(request.app.state.store, peer)
    return JSONResponse({"key": key}, headers={"Cache-Control": "no-store"})


@router.post("/admin/models")
async def admin_models(request: Request) -> Response:
    if not require(current_actor(request), "bot_admin"):
        return JSONResponse({"models": []}, status_code=404)
    return await models_json(request, saved_key_ok=True)


@router.post("/admin/test-model")
async def admin_test_model(request: Request) -> Response:
    if not require(current_actor(request), "bot_admin"):
        return not_found(request)
    return await test_json(request)


def schedule_problem(runner: Any, form: dict[str, str]) -> str:
    """Why the time zone or a schedule on ``form`` is bad ("" when all are fine)."""
    tz = (form.get("timezone") or "").strip()
    if tz:
        try:
            ZoneInfo(tz)
        except (ValueError, ZoneInfoNotFoundError):
            return f"Not saved: “{tz}” is not a time zone. Use one like America/New_York."
    for key, val in form.items():
        if not key.startswith("job_schedule_"):
            continue
        name, spec = key.removeprefix("job_schedule_"), val.strip() or "off"
        if name not in runner.jobs:
            return "Not saved: that job no longer exists. Reload the page."
        try:
            parse_schedule(spec)
        except ValueError:
            return f"Not saved: “{spec}” is not a schedule. Use one like daily 07:00, or off."
    return ""


def save_schedules(runner: Any, store: Any, form: dict[str, str]) -> bool:
    """Validate everything first, then save; False (nothing saved) on any bad value."""
    if schedule_problem(runner, form):
        return False
    if "timezone" in form:
        store.set_setting("timezone", (form.get("timezone") or "").strip())
    for key, val in form.items():
        if key.startswith("job_schedule_"):
            runner.set_schedule(key.removeprefix("job_schedule_"), val.strip() or "off")
    return True


@router.post("/admin/settings")
async def admin_save(request: Request) -> Response:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return not_found(request)
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    store = request.app.state.store
    problem = schedule_problem(request.app.state.jobs, form)
    if problem:
        # Validated before any write: a bad value saves nothing; typed values come back.
        return admin_page(request, tab="bot", typed=form, problem=problem)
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
    save_schedules(request.app.state.jobs, store, form)
    if untested:
        return RedirectResponse("/admin?tab=model&untested=1", status_code=303)
    return RedirectResponse("/admin", status_code=303)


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
        nav=_nav(True, "/gvs/role"),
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
        nav=_nav(True, "/gvs/skills"),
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
        nav=_nav(True, "/gvs/memory"),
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
        nav=_nav(True, "/gvs/activity"),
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
        nav=_nav(True, ""),
    )
