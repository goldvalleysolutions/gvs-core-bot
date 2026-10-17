"""FastAPI app for the box core.

PR 1 (skeleton) serves ``GET /health`` and the first-boot ``/setup`` placeholder; every
other route redirects to ``/setup`` until ``/data`` holds a configuration. Chat and
admin routes arrive in PR 2.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from core.config import ManifestError, Settings, load_manifest, load_settings
from core.llm import stub
from core.setup import SetupRedirectMiddleware
from core.setup import router as setup_router


def _health(settings: Settings) -> tuple[int, dict[str, Any]]:
    """Build the /health payload: version, image tag, model and connectors."""
    body: dict[str, Any] = {
        "status": "ok",
        "version": settings.version,
        "image_tag": settings.image_tag,
        "box": None,
        "setup_complete": settings.setup_file.is_file(),
        "model": {"provider": stub.ADAPTER_NAME, "status": "ok"},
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
    body["connectors"] = {
        name: {"mode": conn["mode"], "status": "ok"}
        for name, conn in manifest["connectors"].items()
    }
    return 200, body


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the app. Tests pass their own ``Settings``; the image uses env vars."""
    settings = settings or load_settings()
    app = FastAPI(title="gvs-box-base", version=settings.version, docs_url=None, redoc_url=None)

    def is_configured() -> bool:
        return settings.setup_file.is_file()

    def manifest() -> dict[str, Any] | None:
        if not settings.box_manifest.exists():
            return None
        return load_manifest(settings.box_dir, core_version=settings.version)

    app.state.is_configured = is_configured
    app.state.manifest = manifest
    app.add_middleware(SetupRedirectMiddleware, is_configured=is_configured)
    app.include_router(setup_router)

    @app.get("/health")
    def health() -> JSONResponse:
        status, body = _health(settings)
        return JSONResponse(body, status_code=status)

    return app


app = create_app()
