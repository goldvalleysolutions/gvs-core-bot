"""FastAPI app: one store, thin REST, MCP, setup, admin, chat, /health, OpenAPI."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.admin import GVS_PATHS
from core.admin import router as admin_router
from core.api import router as api_router
from core.auth.users import UID_COOKIE, current_actor
from core.config import ManifestError, Settings, load_manifest, load_settings
from core.llm import stub
from core.loop.stream import sse_response
from core.mcp import mount_mcp
from core.plugins import load_bot
from core.services import ask
from core.setup import SetupRedirectMiddleware
from core.setup import router as setup_router
from core.store import BotStore
from core.tools.builtins import email_enabled, tools_for_bot
from core.ui.chat import chat_window
from core.ui.html import (
    CORE_NAME,
    chrome_nav,
    esc,
    not_found,
    page,
    reference_panel,
    server_error,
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
_BRAND_FILES = frozenset(p.name for p in _BRAND_DIR.iterdir() if p.suffix in _BRAND_TYPES)


def _wants_html(request: Request) -> bool:
    path = request.url.path
    if path.startswith("/api") or path.startswith("/docs") or path.startswith("/mcp"):
        return False
    if path == "/openapi.json":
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
    loaded: dict[str, Any] = {"manifest": None, "routers": [], "wizard": [], "panels": []}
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

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> Any:
        manager = getattr(application.state, "mcp_session_manager", None)
        if manager is not None:
            async with manager.run():
                yield
        else:
            yield

    app = FastAPI(title="gvs-core-bot", version=settings.version, redoc_url=None, lifespan=lifespan)

    def is_configured() -> bool:
        return store.is_configured()

    def manifest() -> dict[str, Any] | None:
        if loaded.get("manifest"):
            return loaded["manifest"]
        if not settings.bot_manifest.exists():
            return None
        return load_manifest(settings.bot_dir, core_version=settings.version)

    app.state.store = store
    app.state.settings = settings
    app.state.loaded = loaded
    app.state.plugin_error = plugin_error
    app.state.is_configured = is_configured
    app.state.manifest = manifest
    app.state.email_enabled = email_enabled(loaded.get("manifest"))
    app.add_middleware(SetupRedirectMiddleware, is_configured=is_configured)
    app.include_router(setup_router)
    app.include_router(admin_router)
    app.include_router(api_router)
    mount_mcp(app, store)
    for prefix, extra in loaded.get("routers") or []:
        app.include_router(extra, prefix=prefix.rstrip("/"))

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

    @app.get("/reference")
    def api_reference(request: Request) -> Response:
        actor = current_actor(request)
        name = (loaded.get("manifest") or {}).get("name") or CORE_NAME
        return page(
            "API",
            "<div class=panel><h1>API</h1>" + reference_panel(app.openapi()) + "</div>",
            bot=name,
            nav=chrome_nav(gvs=bool(actor and actor.is_gvs)),
            layout="wide",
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

    def _chat_page(
        request: Request,
        uid: str,
        *,
        new_uid: bool,
        extra: str = "",
        failed: tuple[str, str] | None = None,
    ) -> Response:
        actor = current_actor(request)
        name = (loaded.get("manifest") or {}).get("name") or CORE_NAME
        html = page(
            name,
            f"<div class='panel chat-panel'><h1>{esc(name)}</h1>"
            f"{extra}{chat_window(store.recent_messages(uid), failed, name)}</div>",
            bot=name,
            nav=chrome_nav(gvs=bool(actor and actor.is_gvs)),
        )
        if new_uid:
            html.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
        return html

    @app.get("/")
    def chat_get(request: Request) -> Response:
        uid, new_uid = _chat_uid(request)
        return _chat_page(request, uid, new_uid=new_uid)

    @app.post("/")
    async def chat_post(request: Request) -> Response:
        raw = (await request.body()).decode()
        form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        text = form.get("text") or ""
        uid, new_uid = _chat_uid(request)
        actor = current_actor(request)
        allowed = json.loads(store.get_setting("tools_allowed") or "[]")
        turn = {
            "user_key": uid,
            "actor": actor.name if actor else "visitor",
            "allowed": allowed,
            "is_admin": bool(actor and actor.is_admin),
        }
        if "text/event-stream" in request.headers.get("accept", ""):
            # bot.js streaming: live activity steps, then the reply (core/loop/stream.py).
            sse = sse_response(lambda emit: ask(store, text, on_event=emit, **turn))
            if new_uid:
                sse.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
            return sse
        result = ask(store, text, **turn)
        if "application/json" in request.headers.get("accept", ""):
            # bot.js fetch: no page reload. An error reply is flagged, never saved.
            data = JSONResponse({"text": result["text"], "error": result.get("error") or ""})
            if new_uid:
                data.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
            return data
        # No-JS: an adapter error is not saved as a model reply; show it once, in the thread.
        failed = (text, result["text"]) if result.get("error") else None
        return _chat_page(request, uid, new_uid=new_uid, failed=failed)

    orig = app.openapi

    def openapi() -> dict[str, Any]:
        schema = orig()
        schema["paths"] = {p: v for p, v in schema["paths"].items() if "/gvs" not in p}
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
    app.state.gvs_paths = GVS_PATHS
    return app


try:
    app = create_app()
except OSError:
    app = FastAPI(title="gvs-core-bot")
