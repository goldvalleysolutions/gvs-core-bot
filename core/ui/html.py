"""Tiny HTML helper. Every page includes the GVS header and footer."""

from __future__ import annotations

import html as html_lib
from typing import Any

from fastapi.responses import HTMLResponse

from core.ui.theme import FOOTER_TEXT, GVS_HOME

MARK = "/static/brand/gvs-mark.png"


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


def _header(brand: str, nav_html: str) -> str:
    return (
        "<header class=site><div class=brand-lockup>"
        f"<a class=gvs-mark href='{GVS_HOME}' rel='noopener noreferrer' target=_blank>"
        f"<img src={MARK} alt='Gold Valley Solutions' width=40 height=28></a>"
        "<div class=brand-text><p class=brand-kicker>Gold Valley Solutions</p>"
        f"<a class=brand href=/>{brand}</a></div></div>{nav_html}</header>"
    )


def _footer() -> str:
    return (
        "<footer class=site>"
        f"<a href='{GVS_HOME}' rel='noopener noreferrer' target=_blank>"
        f"<img src={MARK} alt='' width=25 height=18>"
        f"<span>{esc(FOOTER_TEXT)}</span></a></footer>"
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
    layout: str = "",
) -> HTMLResponse:
    brand = esc(box or title)
    inner = f'<div class="card">{body}</div>' if card else body
    classes = [name for name in (("auth" if card else ""), layout) if name]
    klass = f" class='{' '.join(classes)}'" if classes else ""
    nav_html = f"<nav>{nav}</nav>" if nav else ""
    doc = (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{esc(title)}</title>"
        f"<link rel=icon href={MARK} type=image/png>"
        "<link rel=stylesheet href=/static/theme.css></head>"
        f"<body{klass}>{_header(brand, nav_html)}"
        f"<main>{inner}</main>"
        f"{_footer()}"
        "<script src=/static/box.js defer></script></body></html>"
    )
    resp = HTMLResponse(doc, status_code=status)
    if csrf:
        resp.set_cookie("gvs_csrf", csrf, httponly=True, samesite="lax", path="/")
    return resp


def reference_panel(spec: dict[str, Any] | None) -> str:
    cards: list[str] = []
    for path, ops in sorted((spec or {}).get("paths", {}).items()):
        if not path.startswith("/api/") or not isinstance(ops, dict):
            continue
        for method, op in ops.items():
            if method.startswith("x-") or not isinstance(op, dict):
                continue
            summary = op.get("summary") or op.get("operationId") or ""
            cards.append(
                "<article class=api-card>"
                f"<span class=verb>{esc(method.upper())}</span>"
                f"<code>{esc(path)}</code>"
                f"<p class=muted>{esc(summary)}</p></article>"
            )
    listed = "".join(cards) or "<p class=muted>No REST paths published.</p>"
    return (
        "<div class=panel><h1>API</h1>"
        "<p class=muted>REST for this box. Interactive docs stay in this shell.</p>"
        f"<div class=api-grid>{listed}</div>"
        "<details class=api-try><summary>Interactive OpenAPI</summary>"
        "<iframe class=api-docs src=/docs title=OpenAPI></iframe></details>"
        "<p class=muted>Raw spec: <a href=/openapi.json>/openapi.json</a></p></div>"
    )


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
