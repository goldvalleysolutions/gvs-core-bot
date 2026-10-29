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
from core.mcp import mount_mcp
from core.plugins import load_box
from core.services import ask
from core.setup import SetupRedirectMiddleware
from core.setup import router as setup_router
from core.store import BoxStore
from core.ui.html import chat_thread, esc, labeled, not_found, page, reference_panel, server_error
from core.ui.theme import theme_css

_UI_DIR = Path(__file__).resolve().parent / "ui"
_FONTS_DIR = _UI_DIR / "fonts"
_FONT_FILES = frozenset(p.name for p in _FONTS_DIR.glob("*.woff2"))
_BOX_JS = _UI_DIR / "box.js"
_BRAND_DIR = _UI_DIR / "brand"
_BRAND_TYPES = {".png": "image/png", ".svg": "image/svg+xml", ".webp": "image/webp"}
_BRAND_FILES = frozenset(p.name for p in _BRAND_DIR.iterdir() if p.suffix in _BRAND_TYPES)


def _wants_html(request: Request) -> bool:
    path = request.url.path
    if path.startswith("/api") or path.startswith("/docs") or path.startswith("/mcp"):
        return False
    if path == "/openapi.json":
        return False
    return "text/html" in (request.headers.get("accept") or "").lower()


def _health(settings: Settings, store: BoxStore | None) -> tuple[int, dict[str, Any]]:
    configured = bool(store and store.is_configured())
    body: dict[str, Any] = {
        "status": "ok",
        "version": settings.version,
        "image_tag": settings.image_tag,
        "box": None,
        "setup_complete": configured,
        "model": {
            "provider": (store.get_setting("llm_provider") if store else None) or stub.ADAPTER_NAME,
            "status": "ok",
        },
        "connectors": {},
    }
    if not settings.box_manifest.exists():
        return 200, body
    try:
        manifest = load_manifest(settings.box_dir, core_version=settings.version)
    except ManifestError as exc:
        body["status"] = "error"
        body["error"] = str(exc)
        return 503, body
    body["box"] = {
        "slug": manifest["slug"],
        "version": manifest["version"],
        "core": manifest["core"],
    }
    smtp_status = "ok" if store and store.smtp_ready() else "not_configured"
    body["connectors"] = {
        name: {"mode": conn["mode"], "status": smtp_status if name == "smtp" else "ok"}
        for name, conn in manifest["connectors"].items()
    }
    return 200, body


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = BoxStore(settings.data_dir)
    loaded: dict[str, Any] = {"manifest": None, "routers": [], "wizard": [], "panels": []}
    plugin_error: str | None = None
    if settings.box_manifest.exists():
        try:
            loaded = load_box(settings.box_dir, settings.version)
            store.seed_role_skills(settings.box_dir, loaded["manifest"])
            store.set_setting("tools_allowed", json.dumps(loaded["manifest"]["tools_allowed"]))
        except ManifestError as exc:
            plugin_error = str(exc)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> Any:
        manager = getattr(application.state, "mcp_session_manager", None)
        if manager is not None:
            async with manager.run():
                yield
        else:
            yield

    app = FastAPI(title="gvs-box-base", version=settings.version, redoc_url=None, lifespan=lifespan)

    def is_configured() -> bool:
        return store.is_configured()

    def manifest() -> dict[str, Any] | None:
        if loaded.get("manifest"):
            return loaded["manifest"]
        if not settings.box_manifest.exists():
            return None
        return load_manifest(settings.box_dir, core_version=settings.version)

    app.state.store = store
    app.state.settings = settings
    app.state.loaded = loaded
    app.state.plugin_error = plugin_error
    app.state.is_configured = is_configured
    app.state.manifest = manifest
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

    @app.get("/static/box.js")
    def box_js() -> Response:
        return FileResponse(_BOX_JS, media_type="text/javascript")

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
        name = (loaded.get("manifest") or {}).get("name") or "Box"
        links = "<a href=/>Chat</a> <a href=/admin>Admin</a> <a href=/reference>API</a>"
        if actor and actor.is_gvs:
            links = (
                "<a href=/>Chat</a> <a href=/admin>Admin</a> "
                "<a href=/gvs/role>Role</a> <a href=/reference>API</a>"
            )
        return page(
            "API",
            reference_panel(app.openapi()),
            box=name,
            nav=links,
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

    def _chat_page(request: Request, uid: str, *, new_uid: bool, extra: str = "") -> Response:
        actor = current_actor(request)
        name = (loaded.get("manifest") or {}).get("name") or "Box"
        links = "<a href=/admin>Admin</a> <a href=/reference>API</a>"
        if actor and actor.is_gvs:
            links = "<a href=/admin>Admin</a> <a href=/gvs/role>Role</a> <a href=/reference>API</a>"
        html = page(
            name,
            f"<div class=panel><h1>{esc(name)}</h1>"
            f"{extra}{chat_thread(store.recent_messages(uid))}"
            "<form method=post>"
            f"{labeled('text', 'Message', extra='autofocus')}"
            "<p><button>Send</button></p></form></div>",
            box=name,
            nav=links,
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
        ask(
            store,
            text,
            user_key=uid,
            actor=actor.name if actor else "visitor",
            allowed=allowed,
        )
        return _chat_page(request, uid, new_uid=new_uid)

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
    app = FastAPI(title="gvs-box-base")
