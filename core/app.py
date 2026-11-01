"""FastAPI app: one store, thin REST, MCP, setup, admin, chat, /health, OpenAPI."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.admin import GVS_PATHS
from core.admin import router as admin_router
from core.auth import csrf
from core.auth.limits import DEFAULT_CHAT_PER_MIN, LoginLimiter, RateLimiter
from core.auth.users import (
    SESSION_COOKIE,
    UID_COOKIE,
    access_allowed,
    current_actor,
    login_user,
    require,
    set_session_cookie,
)
from core.config import ManifestError, Settings, load_manifest, load_settings
from core.jobs import JobRunner
from core.llm import stub
from core.loop.agent import follow_up
from core.loop.stream import sse_response
from core.mcp import mount_mcp
from core.plugins import load_bot
from core.sdk.service import is_public, is_user_level
from core.security import SecurityHeadersMiddleware, client_ip
from core.services import ask
from core.services.actions import approve, deny
from core.setup import SetupRedirectMiddleware
from core.setup import router as setup_router
from core.store import BotStore
from core.store.conversations import ADMIN_PREFIX
from core.tools.builtins import email_enabled, tools_for_bot
from core.ui.approvals import approval_card
from core.ui.chat import chat_sidebar, chat_window, message_row
from core.ui.html import (
    CORE_NAME,
    chrome_nav,
    esc,
    labeled,
    not_found,
    page,
    rejected,
    server_error,
    toast,
)
from core.ui.theme import theme_css

_UI_DIR = Path(__file__).resolve().parent / "ui"
_FONTS_DIR = _UI_DIR / "fonts"
_FONT_FILES = frozenset(p.name for p in _FONTS_DIR.glob("*.woff2"))
_BOT_JS = _UI_DIR / "bot.js"
_BRAND_DIR = _UI_DIR / "brand"
_BRAND_TYPES = {
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
RETENTION_EVERY_S = 86400.0
log = logging.getLogger("gvs.retention")
_BRAND_FILES = frozenset(p.name for p in _BRAND_DIR.iterdir() if p.suffix in _BRAND_TYPES)


USER_PREFIX = "user:"
RATE_MESSAGE = "You're sending messages too quickly. Please wait a minute and try again."


def login_required(request: Request) -> StarletteHTTPException:
    """Logged out under *Signed-in users only*: browsers go to /login, the rest get 401."""
    if request.method == "GET" and "text/html" in (request.headers.get("accept") or ""):
        nxt = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return StarletteHTTPException(
            status_code=303, headers={"Location": "/login?" + urlencode({"next": nxt})}
        )
    return StarletteHTTPException(status_code=401, detail="Sign in to use this bot.")


def _addon_guard(request: Request) -> None:
    """Bot add-on routes (``/r/<slug>/``): admin by default, ``@user_level`` follows the
    access policy, ``@public`` is always open (signed webhooks)."""
    endpoint = request.scope.get("endpoint")
    if is_public(endpoint):
        return
    if is_user_level(endpoint):
        if access_allowed(request):
            return
        raise login_required(request)
    if not require(current_actor(request), "bot_admin"):
        raise StarletteHTTPException(status_code=404)


def _wants_html(request: Request) -> bool:
    path = request.url.path
    if path.startswith("/mcp"):
        return False
    return "text/html" in (request.headers.get("accept") or "").lower()


def _health(settings: Settings, store: BotStore | None) -> tuple[int, dict[str, Any]]:
    configured = bool(store and store.is_configured())
    body: dict[str, Any] = {
        "status": "ok",
        "version": settings.version,
        "image_tag": settings.image_tag,
        "bot": None,
        "setup_complete": configured,
        "model": {
            "provider": (store.get_setting("llm_provider") if store else None) or stub.ADAPTER_NAME,
            "status": "ok",
        },
        "connectors": {},
    }
    if not settings.bot_manifest.exists():
        return 200, body
    try:
        manifest = load_manifest(settings.bot_dir, core_version=settings.version)
    except ManifestError as exc:
        body["status"] = "error"
        body["error"] = str(exc)
        return 503, body
    body["bot"] = {
        "slug": manifest["slug"],
        "version": manifest["version"],
        "core": manifest["core"],
    }
    smtp_status = "ok" if store and store.smtp_ready() else "not_configured"
    has_email = email_enabled(manifest)
    body["connectors"] = {
        name: {"mode": conn["mode"], "status": smtp_status if name == "smtp" else "ok"}
        for name, conn in manifest["connectors"].items()
        if name != "smtp" or has_email
    }
    return 200, body


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = BotStore(settings.data_dir)
    loaded: dict[str, Any] = {
        "manifest": None,
        "routers": [],
        "jobs": [],
        "wizard": [],
        "panels": [],
    }
    plugin_error: str | None = None
    if settings.bot_manifest.exists():
        try:
            loaded = load_bot(settings.bot_dir, settings.version)
            store.seed_role_skills(settings.bot_dir, loaded["manifest"])
        except ManifestError as exc:
            plugin_error = str(exc)
    # Tools this bot may use. email.send only when the bot declares email; core
    # alone (or a bot that failed to load) keeps no stale email.send in the store.
    if loaded.get("manifest"):
        names = list(loaded["manifest"]["tools_allowed"])
    else:
        raw = store.get_setting("tools_allowed") or "[]"
        names = json.loads(raw) if raw.startswith("[") else [n for n in raw.split(",") if n]
    store.set_setting("tools_allowed", json.dumps(tools_for_bot(names, loaded.get("manifest"))))
    # Chat actions that wait for a bot admin's Approve (core/services/actions.py).
    gated = (loaded.get("manifest") or {}).get("approval_required") or []
    store.set_setting("approval_required", json.dumps(list(gated)))

    jobs = JobRunner(store, loaded.get("jobs") or [])

    async def retention_loop() -> None:
        # In-process daily cleanup: once at startup, then every 24 h. Each run is logged.
        while True:
            try:
                store.run_retention()
            except Exception:  # never take the app down over housekeeping
                log.exception("retention cleanup failed")
            await asyncio.sleep(RETENTION_EVERY_S)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> Any:
        task = asyncio.create_task(retention_loop())
        try:
            await jobs.start()
            manager = getattr(application.state, "mcp_session_manager", None)
            if manager is not None:
                async with manager.run():
                    yield
            else:
                yield
        finally:
            task.cancel()
            await jobs.stop()

    app = FastAPI(
        title="gvs-core-bot",
        version=settings.version,
        # No public REST API: MCP is the only external interface (docs/extending.md).
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    def is_configured() -> bool:
        return store.is_configured()

    def manifest() -> dict[str, Any] | None:
        if loaded.get("manifest"):
            return loaded["manifest"]
        if not settings.bot_manifest.exists():
            return None
        return load_manifest(settings.bot_dir, core_version=settings.version)

    app.state.store = store
    app.state.jobs = jobs
    app.state.settings = settings
    app.state.loaded = loaded
    app.state.plugin_error = plugin_error
    app.state.is_configured = is_configured
    app.state.manifest = manifest
    app.state.email_enabled = email_enabled(loaded.get("manifest"))
    app.state.login_limiter = LoginLimiter()
    app.state.chat_limiter = RateLimiter()
    app.add_middleware(SetupRedirectMiddleware, is_configured=is_configured)
    app.add_middleware(SecurityHeadersMiddleware)  # outermost: every response
    app.include_router(setup_router)
    app.include_router(admin_router)
    mount_mcp(app, store)
    for prefix, extra in loaded.get("routers") or []:
        # Bot add-on routes need the bot-admin session unless marked @public.
        app.include_router(extra, prefix=prefix.rstrip("/"), dependencies=[Depends(_addon_guard)])

    if plugin_error:

        @app.middleware("http")
        async def refuse_bad_pin(request: Request, call_next):  # type: ignore[no-untyped-def]
            path = request.url.path
            if path == "/health" or path.startswith("/static/"):
                return await call_next(request)
            return JSONResponse({"status": "error", "error": plugin_error}, status_code=503)

    @app.get("/health")
    def health() -> JSONResponse:
        if plugin_error:
            return JSONResponse({"status": "error", "error": plugin_error}, status_code=503)
        status, body = _health(settings, store)
        return JSONResponse(body, status_code=status)

    @app.get("/static/theme.css")
    def css() -> Response:
        return Response(theme_css(store.theme_yaml()), media_type="text/css")

    @app.get("/static/bot.js")
    def bot_js() -> Response:
        return FileResponse(_BOT_JS, media_type="text/javascript")

    @app.get("/static/fonts/{name}")
    def font(name: str) -> Response:
        if name not in _FONT_FILES:
            return Response(status_code=404)
        return FileResponse(
            _FONTS_DIR / name,
            media_type="font/woff2",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.get("/static/brand/{name}")
    def brand_asset(name: str) -> Response:
        if name not in _BRAND_FILES:
            return Response(status_code=404)
        path = _BRAND_DIR / name
        return FileResponse(
            path,
            media_type=_BRAND_TYPES[path.suffix.lower()],
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_errors(request: Request, exc: StarletteHTTPException) -> Response:
        if _wants_html(request):
            if exc.status_code == 404:
                return not_found(request)
            if exc.status_code >= 500:
                return server_error(request)
        return await http_exception_handler(request, exc)

    def _chat_uid(request: Request) -> tuple[str, bool]:
        existing = request.cookies.get(UID_COOKIE)
        if existing:
            return existing, False
        # New HTML browser gets its own transcript. Cookieless API stays on
        # visitor_key() → "visitor" (AC-4 / test_memory_layers).
        return uuid4().hex, True

    def _owner(request: Request, uid: str) -> str:
        """Who owns the chats: the signed-in admin user, else this browser's gvs_uid."""
        actor = current_actor(request)
        if actor and actor.is_admin:
            return f"{ADMIN_PREFIX}{actor.name}"
        if actor and actor.is_user:
            return f"{USER_PREFIX}{actor.name}"  # per user, on any device
        return uid

    def _gate(request: Request) -> None:
        if not access_allowed(request):
            raise login_required(request)

    def _nav(request: Request, actor: Any) -> str:
        return chrome_nav(
            gvs=bool(actor and actor.is_gvs),
            current="/",
            pending=store.pending_total() if actor and actor.is_admin else 0,
            user=actor.name if actor and actor.is_user else "",
            csrf_field=csrf.field(request),
        )

    def _chat_page(
        request: Request,
        uid: str,
        *,
        new_uid: bool,
        conversation: str = "",
        failed: tuple[str, str] | None = None,
        review: str = "",
        messages: list[dict[str, Any]] | None = None,
    ) -> Response:
        actor = current_actor(request)
        owner = _owner(request, uid)
        name = (loaded.get("manifest") or {}).get("name") or CORE_NAME
        if messages is None:
            messages = store.conversation_messages(conversation) if conversation else []
        review_title = ""
        if review == "mcp":
            review_title = "MCP requests"
        elif review:
            review_title = (store.conversation_by_id(review) or {}).get("title") or ""
        can_decide = bool(actor and actor.is_admin)
        side = chat_sidebar(
            store.list_conversations(owner),
            review or conversation,
            csrf.field(request),
            pending=store.pending_counts(),
            review=store.needs_approval(owner) if can_decide else None,
        )

        def card(aid: str) -> str:
            row = store.get_approval(aid)
            if not row:
                return ""
            return approval_card(row, can_decide=can_decide, csrf_field=csrf.field(request))

        html = page(
            name,
            f"<div class=chat-shell>{side}<div class='panel chat-panel'>"
            "<div class=chat-head><button type=button class='secondary side-toggle' "
            "aria-controls=chat-side aria-expanded=false>History</button>"
            f"<h1>{esc(name)}</h1></div>"
            + (f"<p class='muted review-head'>Reviewing: {esc(review_title)}</p>" if review else "")
            + f"{chat_window(messages, failed, name, conversation, card, read_only=bool(review))}"
            "</div></div>",
            csrf=csrf.token(request),
            bot=name,
            nav=_nav(request, actor),
            layout="chat-page",
        )
        if new_uid:
            html.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
        return html

    @app.get("/")
    def chat_get(request: Request, c: str = "", new: str = "", review: str = "") -> Response:
        _gate(request)
        uid, new_uid = _chat_uid(request)
        owner = _owner(request, uid)
        if review:
            # Admin review of someone else's conversation (or MCP requests) with pending
            # approvals: read-only apart from Approve / Deny.
            actor = current_actor(request)
            if not (actor and actor.is_admin):
                raise StarletteHTTPException(status_code=404)
            if review == "mcp":
                rows = [{"role": "approval", "content": r["id"]} for r in store.loose_pending()]
                return _chat_page(request, uid, new_uid=new_uid, review="mcp", messages=rows)
            conv = store.conversation_by_id(review)
            if not conv:
                raise StarletteHTTPException(status_code=404)
            if conv["owner"] == owner:
                return RedirectResponse(f"/?c={review}", status_code=303)
            return _chat_page(request, uid, new_uid=new_uid, conversation=review, review=review)
        if c:
            if not store.get_conversation(owner, c):
                raise StarletteHTTPException(status_code=404)
            return _chat_page(request, uid, new_uid=new_uid, conversation=c)
        latest = None if new else store.latest_conversation(owner)
        cid = latest["id"] if latest else ""
        return _chat_page(request, uid, new_uid=new_uid, conversation=cid)

    def _card_json(request: Request, row: dict[str, Any]) -> JSONResponse:
        actor = current_actor(request)
        html = approval_card(
            row, can_decide=bool(actor and actor.is_admin), csrf_field=csrf.field(request)
        )
        follow = row.get("followup") or ""
        body: dict[str, Any] = {
            "status": row["status"],
            "html": html,
            "followup_html": message_row("bot", follow) if follow else "",
        }
        if actor and actor.is_admin:
            body["pending"] = store.pending_total()  # the Chat tab badge
            # The sidebar marker / Needs approval item for this card's conversation.
            cid = row.get("conversation_id") or ""
            body["conversation"] = cid or "mcp"
            body["conv_pending"] = (
                store.pending_counts().get(cid, 0) if cid else len(store.loose_pending())
            )
        return JSONResponse(body)

    @app.get("/chat/approvals/{aid}")
    def approval_get(aid: str, request: Request) -> Response:
        """One card, for its conversation's owner or a bot admin (the chat page's poll)."""
        _gate(request)
        uid, _ = _chat_uid(request)
        row = store.get_approval(aid)
        actor = current_actor(request)
        if not row or (not (actor and actor.is_admin) and row.get("owner") != _owner(request, uid)):
            raise StarletteHTTPException(status_code=404)
        return _card_json(request, row)

    @app.post("/chat/approvals/{aid}")
    async def approval_decide(aid: str, request: Request) -> Response:
        """Approve (the action runs) or deny (refused). Bot admin only; CSRF required."""
        actor = current_actor(request)
        if not require(actor, "bot_admin"):
            raise StarletteHTTPException(status_code=404)
        raw = (await request.body()).decode()
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        if not csrf.valid(request, form):
            raise StarletteHTTPException(status_code=403)
        row = store.get_approval(aid)
        if not row:
            raise StarletteHTTPException(status_code=404)
        who = actor.name if actor else "admin"
        allowed = json.loads(store.get_setting("tools_allowed") or "[]")
        if row["status"] == "pending":
            if form.get("decision") == "approve":
                approve(store, aid, who, allowed, source="chat" if row.get("owner") else "admin")
            elif form.get("decision") == "deny":
                deny(store, aid, who, form.get("reason") or "")
            else:
                raise StarletteHTTPException(status_code=400)
            await asyncio.to_thread(
                follow_up, store, aid
            )  # the chat continues: the model replies to the outcome
        row = store.get_approval(aid) or row
        if "application/json" in request.headers.get("accept", ""):
            return _card_json(request, row)
        if form.get("back") == "logs":
            return RedirectResponse("/admin", status_code=303)
        conv = row.get("conversation_id")
        if not conv:
            return RedirectResponse("/?review=mcp", status_code=303)
        mine = store.get_conversation(f"{ADMIN_PREFIX}{who}", conv)
        return RedirectResponse(f"/?c={conv}" if mine else f"/?review={conv}", status_code=303)

    @app.post("/chat/delete")
    async def chat_delete(request: Request) -> Response:
        raw = (await request.body()).decode()
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        if not csrf.valid(request, form):
            raise StarletteHTTPException(status_code=403)
        _gate(request)
        uid, _ = _chat_uid(request)
        if not store.delete_conversation(_owner(request, uid), form.get("conversation") or ""):
            raise StarletteHTTPException(status_code=404)
        return RedirectResponse("/?new=1", status_code=303)

    @app.post("/")
    async def chat_post(request: Request) -> Response:
        raw = (await request.body()).decode()
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        text = form.get("text") or ""
        _gate(request)
        uid, new_uid = _chat_uid(request)
        actor = current_actor(request)
        owner = _owner(request, uid)
        if not (actor and actor.is_admin) and not _rate_ok(request, owner):
            store.log(owner[:40], "chat.rate_limited", f"ip={client_ip(request.scope)}")
            return _rate_limited(request, uid, new_uid, text)
        cid = form.get("conversation") or ""
        if cid and not store.get_conversation(owner, cid):
            raise StarletteHTTPException(status_code=404)
        if not cid and text.strip():
            cid = store.create_conversation(owner, text)
        allowed = json.loads(store.get_setting("tools_allowed") or "[]")
        turn = {
            "user_key": owner,
            "actor": actor.name if actor else "visitor",
            "allowed": allowed,
            "is_admin": bool(actor and actor.is_admin),
            "conversation_id": cid or None,
        }
        if "text/event-stream" in request.headers.get("accept", ""):
            # bot.js streaming: live activity steps, then the reply (core/loop/stream.py).
            sse = sse_response(lambda emit: ask(store, text, on_event=emit, **turn))
            sse.headers["X-Conversation-Id"] = cid
            if new_uid:
                sse.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
            return sse
        result = ask(store, text, **turn)
        if "application/json" in request.headers.get("accept", ""):
            # bot.js fetch: no page reload. An error reply is flagged, never saved.
            data = JSONResponse(
                {
                    "text": result["text"],
                    "error": result.get("error") or "",
                    "blocked": bool(result.get("blocked")),
                    "cap_reached": bool(result.get("cap_reached")),
                    "conversation": cid,
                }
            )
            if new_uid:
                data.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
            return data
        # No-JS: an adapter error is not saved as a model reply; show it once, in the thread.
        failed = (text, result["text"]) if result.get("error") else None
        return _chat_page(request, uid, new_uid=new_uid, conversation=cid, failed=failed)

    def _rate_ok(request: Request, owner: str) -> bool:
        """Visitor / user chat rate: per gvs_uid (or user) and, 3x looser, per IP."""
        raw = store.get_setting("chat_rate_per_min")
        limit = int(raw) if raw and raw.isdigit() else DEFAULT_CHAT_PER_MIN
        limiter: RateLimiter = app.state.chat_limiter
        ip = client_ip(request.scope)
        return limiter.allow(f"who:{owner}", limit) and limiter.allow(f"ip:{ip}", limit * 3)

    def _rate_limited(request: Request, uid: str, new_uid: bool, text: str) -> Response:
        accept = request.headers.get("accept", "")
        if "text/event-stream" in accept:
            resp: Response = sse_response(lambda emit: {"text": RATE_MESSAGE, "error": "rate"})
        elif "application/json" in accept:
            resp = JSONResponse({"text": RATE_MESSAGE, "error": "rate"}, status_code=429)
        else:
            resp = _chat_page(request, uid, new_uid=False, failed=(text, RATE_MESSAGE))
            resp.status_code = 429
        resp.headers["Retry-After"] = "60"
        if new_uid:
            resp.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
        return resp

    def _login_page(request: Request, flash: str = "", status: int = 200) -> Response:
        name = (loaded.get("manifest") or {}).get("name") or CORE_NAME
        nxt = request.query_params.get("next") or ""
        body = (
            f"<h1>Sign in to {esc(name)}</h1>"
            + (toast(flash) if flash else "")
            + f"<form method=post action=/login>{csrf.field(request)}"
            f"<input type=hidden name=next value='{esc(nxt)}'>"
            + labeled("username", "Username", extra="autocomplete=username required")
            + labeled(
                "password", "Password", kind="password", extra="autocomplete=current-password"
            )
            + "<p><button>Sign in</button></p></form>"
            "<p class=muted>Bot admin? <a href=/admin/login>Sign in to the admin panel</a>.</p>"
        )
        return page(
            "Sign in",
            body,
            status=status,
            csrf=csrf.token(request),
            bot=name,
            card=True,
            nav=chrome_nav(current=""),
        )

    @app.get("/login")
    def user_login_page(request: Request) -> Response:
        actor = current_actor(request)
        if actor:
            return RedirectResponse("/admin" if actor.is_admin else "/", status_code=303)
        return _login_page(request)

    @app.post("/login")
    async def user_login(request: Request) -> Response:
        raw = (await request.body()).decode()
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        if not csrf.valid(request, form):
            return rejected(request)
        username = (form.get("username") or "").strip()
        ip = client_ip(request.scope)
        limiter: LoginLimiter = app.state.login_limiter
        wait = limiter.locked_for("user", username, ip)
        if wait:
            store.log(username[:40] or "?", "login.locked", f"user ip={ip}", source="auth")
            minutes = max(1, int(wait // 60) + 1)
            return _login_page(
                request, f"Too many failed attempts. Try again in {minutes} minutes.", 429
            )
        sid = login_user(store, username, form.get("password") or "")
        if not sid:
            locked = limiter.failed("user", username, ip)
            store.log(username[:40] or "?", "login.failed", f"user ip={ip}", source="auth")
            if locked:
                store.log(username[:40] or "?", "login.locked", f"user ip={ip} 15m", source="auth")
                return _login_page(
                    request, "Too many failed attempts. Try again in 15 minutes.", 429
                )
            return _login_page(request, "Could not sign in. Check the username and password.", 401)
        limiter.succeeded("user", username, ip)
        nxt = form.get("next") or "/"
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"
        resp = RedirectResponse(nxt, status_code=303)
        set_session_cookie(resp, sid)
        return resp

    @app.post("/logout")
    async def logout(request: Request) -> Response:
        raw = (await request.body()).decode()
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        if not csrf.valid(request, form):
            return rejected(request)
        sid = request.cookies.get(SESSION_COOKIE)
        if sid:
            store.end_session(sid)
        dest = "/login" if store.access_policy() == "signed_in" else "/"
        resp = RedirectResponse(dest, status_code=303)
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    app.state.gvs_paths = GVS_PATHS
    return app


try:
    app = create_app()
except OSError:
    app = FastAPI(title="gvs-core-bot")
