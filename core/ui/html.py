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
    value: str | None = None,
    extra: str = "",
    placeholder: str = "",
    readonly: bool = False,
    hint: str = "",
) -> str:
    req = " required" if required else ""
    val = "" if value is None else f" value='{esc(value)}'"
    more = f" {extra}" if extra else ""
    ro = " readonly" if readonly else ""
    ph = f" placeholder='{esc(placeholder)}'" if placeholder else ""
    note = f"<small class=hint>{esc(hint)}</small>" if hint else ""
    return (
        f"<p><label for={esc(name)}>{esc(label)}</label>"
        f"<input id={esc(name)} name={esc(name)} type={kind}{req}{val}{ro}{ph}{more}>"
        f"{note}</p>"
    )


def select_field(
    name: str,
    label: str,
    options: list[tuple[str, str]] | tuple[tuple[str, str], ...],
    selected: str = "",
    extra: str = "",
) -> str:
    bits: list[str] = []
    for value, text in options:
        mark = " selected" if value == selected else ""
        bits.append(f"<option value='{esc(value)}'{mark}>{esc(text)}</option>")
    more = f" {extra}" if extra else ""
    return (
        f"<p><label for={esc(name)}>{esc(label)}</label>"
        f"<select id={esc(name)} name={esc(name)}{more}>{''.join(bits)}</select></p>"
    )


def toast(message: str, kind: str = "error") -> str:
    return f"<p class='toast {esc(kind)}' role=alert>{esc(message)}</p>"


def chat_thread(messages: list[dict[str, Any]]) -> str:
    if not messages:
        return ""
    items: list[str] = []
    for message in messages:
        role = "you" if message.get("role") == "user" else "box"
        items.append(
            f"<li class={role}><span class=who>{esc(role)}</span> "
            f"{esc(message.get('content') or '')}</li>"
        )
    return f"<ol class=transcript>{''.join(items)}</ol>"


def logs_window(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "<div class=logs tabindex=0><p class=muted>No log entries yet.</p></div>"
    items = "".join(
        f"<li><time>{esc(row.get('ts'))}</time> {esc(row.get('action'))} "
        f"{esc(str(row.get('detail') or '')[:160])}</li>"
        for row in rows
    )
    return f"<div class=logs tabindex=0><ol>{items}</ol></div>"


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
        f"<footer class=site><p>{esc(FOOTER_TEXT)}</p></footer>"
        "<script src=/static/box.js defer></script></body></html>"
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
