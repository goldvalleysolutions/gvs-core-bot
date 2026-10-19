"""Tiny HTML helper. Every page includes the GVS header and footer."""

from __future__ import annotations

import html as html_lib
from typing import Any

from fastapi.responses import HTMLResponse

from core.ui.theme import FOOTER_TEXT


def esc(value: Any) -> str:
    return html_lib.escape("" if value is None else str(value))


def box_name(request: Any) -> str:
    manifest = request.app.state.manifest() if hasattr(request.app.state, "manifest") else None
    return (manifest or {}).get("name") or "Box"


def labeled(
    name: str,
    label: str,
    *,
    kind: str = "text",
    required: bool = False,
    value: str = "",
    extra: str = "",
) -> str:
    req = " required" if required else ""
    val = f" value='{esc(value)}'" if value else ""
    more = f" {extra}" if extra else ""
    return (
        f"<p><label for={esc(name)}>{esc(label)}</label>"
        f"<input id={esc(name)} name={esc(name)} type={kind}{req}{val}{more}></p>"
    )


def page(
    title: str,
    body: str,
    status: int = 200,
    csrf: str | None = None,
    *,
    box: str | None = None,
    card: bool = False,
    nav: str = "",
) -> HTMLResponse:
    brand = esc(box or title)
    inner = f'<div class="card">{body}</div>' if card else body
    klass = " class=auth" if card else ""
    nav_html = f"<nav>{nav}</nav>" if nav else ""
    doc = (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{esc(title)}</title><link rel=stylesheet href=/static/theme.css></head>"
        f"<body{klass}><header class=site><a class=brand href=/>{brand}</a>{nav_html}</header>"
        f"<main>{inner}</main>"
        f"<footer class=site><p>{esc(FOOTER_TEXT)}</p></footer></body></html>"
    )
    resp = HTMLResponse(doc, status_code=status)
    if csrf:
        resp.set_cookie("gvs_csrf", csrf, httponly=True, samesite="lax", path="/")
    return resp


def rejected(request: Any) -> HTMLResponse:
    return page("Rejected", "<h1>Rejected</h1>", status=403, box=box_name(request))


def not_found(request: Any) -> HTMLResponse:
    return page("Not found", "<h1>Not found</h1>", status=404, box=box_name(request))


def server_error(request: Any) -> HTMLResponse:
    return page(
        "Error",
        "<h1>Something went wrong</h1><p class=muted>Please try again.</p>",
        status=500,
        box=box_name(request),
    )


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    return ("•" * 4) + value[-4:] if len(value) > 4 else "••••"
