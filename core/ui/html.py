"""Tiny HTML helper. Every page includes the GVS footer."""

from __future__ import annotations

import html as html_lib
from typing import Any

from fastapi.responses import HTMLResponse

from core.ui.theme import FOOTER_TEXT


def esc(value: Any) -> str:
    return html_lib.escape("" if value is None else str(value))


def page(title: str, body: str, status: int = 200, csrf: str | None = None) -> HTMLResponse:
    doc = (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        f"<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{esc(title)}</title><link rel=stylesheet href=/static/theme.css></head>"
        f"<body><main>{body}</main><footer>{esc(FOOTER_TEXT)}</footer></body></html>"
    )
    resp = HTMLResponse(doc, status_code=status)
    if csrf:
        resp.set_cookie("gvs_csrf", csrf, httponly=True, samesite="lax", path="/")
    return resp


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    return ("•" * 4) + value[-4:] if len(value) > 4 else "••••"
