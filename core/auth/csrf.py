"""Synchronizer CSRF token for HTML admin and setup forms (plus SameSite=lax)."""

from __future__ import annotations

import hmac
import secrets

from starlette.requests import Request
from starlette.responses import Response

COOKIE = "gvs_csrf"
FIELD = "csrf"


def token(request: Request) -> str:
    existing = getattr(request.state, "csrf", None) or request.cookies.get(COOKIE)
    if existing:
        return existing
    minted = secrets.token_urlsafe(32)
    request.state.csrf = minted
    return minted


def field(request: Request) -> str:
    from core.ui.html import esc

    return f"<input type=hidden name={FIELD} value='{esc(token(request))}'>"


def valid(request: Request, form: dict[str, str]) -> bool:
    cookie = request.cookies.get(COOKIE) or ""
    posted = form.get(FIELD) or ""
    return bool(cookie) and bool(posted) and hmac.compare_digest(cookie, posted)


def set_cookie(request: Request, response: Response) -> None:
    minted = getattr(request.state, "csrf", None)
    if minted:
        response.set_cookie(COOKIE, minted, httponly=True, samesite="lax", path="/")
