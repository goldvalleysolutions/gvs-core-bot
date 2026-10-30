"""Redirect every request to ``/setup`` until first-boot setup is done.

Exempt: ``/health`` (Docker HEALTHCHECK and CI must work on a fresh volume), the
``/setup`` pages themselves, static assets and ``/mcp`` (its own gate). There is
no public REST API or OpenAPI docs.
"""

from __future__ import annotations

from collections.abc import Callable

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.types import ASGIApp

SETUP_PATH = "/setup"
EXEMPT_PATHS: frozenset[str] = frozenset({"/health", SETUP_PATH, "/favicon.ico"})
EXEMPT_PREFIXES: tuple[str, ...] = (SETUP_PATH + "/", "/static/", "/mcp")


def is_exempt(path: str) -> bool:
    return path in EXEMPT_PATHS or path.startswith(EXEMPT_PREFIXES)


class SetupRedirectMiddleware(BaseHTTPMiddleware):
    """``is_configured`` is checked on every request, so finishing setup takes effect at once."""

    def __init__(self, app: ASGIApp, is_configured: Callable[[], bool]) -> None:
        super().__init__(app)
        self.is_configured = is_configured

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not is_exempt(request.url.path) and not self.is_configured():
            return RedirectResponse(SETUP_PATH, status_code=303)
        return await call_next(request)
