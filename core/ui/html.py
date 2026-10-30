"""Tiny HTML helper. Every page includes the GVS header and footer."""

from __future__ import annotations

import html as html_lib
from typing import Any

from fastapi.responses import HTMLResponse

from core.ui.theme import FOOTER_TEXT, GVS_HOME

MARK = "/static/brand/gvs-mark.png"
_EYE = (
    "<svg class=eye-open xmlns='http://www.w3.org/2000/svg' width=20 height=20 "
    "viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width=2 "
    "aria-hidden=true><path d='M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z'/>"
    "<circle cx=12 cy=12 r=3></circle></svg>"
    "<svg class=eye-off xmlns='http://www.w3.org/2000/svg' width=20 height=20 "
    "viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width=2 "
    "aria-hidden=true><path d='M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-10-8-10-8"
    "a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 10 8 10 8"
    "a18.5 18.5 0 0 1-2.16 3.19M14.12 14.12a3 3 0 1 1-4.24-4.24'/>"
    "<path d='M1 1l22 22'/></svg>"
)
_BURGER = (
    "<svg class=nav-open xmlns='http://www.w3.org/2000/svg' width=24 height=24 "
    "viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width=2 "
    "aria-hidden=true><path d='M4 7h16M4 12h16M4 17h16'/></svg>"
    "<svg class=nav-close xmlns='http://www.w3.org/2000/svg' width=24 height=24 "
    "viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width=2 "
    "aria-hidden=true><path d='M6 6l12 12M18 6L6 18'/></svg>"
)


def esc(value: Any) -> str:
    return html_lib.escape("" if value is None else str(value))


CORE_NAME = "Core Bot"  # core's own name; a bot's ``name`` in bot.yaml overrides it


def bot_name(request: Any) -> str:
    manifest = request.app.state.manifest() if hasattr(request.app.state, "manifest") else None
    return (manifest or {}).get("name") or CORE_NAME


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
    toggle_label: str = "password",
    error: str = "",
) -> str:
    """A labelled input. ``error`` shows a clear inline message under the field (and marks
    the input invalid for assistive tech)."""
    if error:
        extra = f"{extra} aria-invalid=true aria-describedby={esc(name)}-error".strip()
    req = " required" if required else ""
    val = "" if value is None else f" value='{esc(value)}'"
    more = f" {extra}" if extra else ""
    ro = " readonly" if readonly else ""
    ph = f" placeholder='{esc(placeholder)}'" if placeholder else ""
    note = f"<small class=hint>{esc(hint)}</small>" if hint else ""
    control = f"<input id={esc(name)} name={esc(name)} type={kind}{req}{val}{ro}{ph}{more}>"
    if kind == "password":
        control = (
            f"<span class=password-wrap>{control}"
            f"<button type=button class=password-toggle data-password-toggle={esc(name)} "
            f"aria-label='Show {esc(toggle_label)}' data-toggle-label='{esc(toggle_label)}' "
            f"aria-pressed=false>{_EYE}</button></span>"
        )
    bad = (
        f"<small class=field-error id={esc(name)}-error role=alert>{esc(error)}</small>"
        if error
        else ""
    )
    return f"<p><label for={esc(name)}>{esc(label)}</label>{control}{bad}{note}</p>"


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
        role = "you" if message.get("role") == "user" else "bot"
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


def chrome_nav(
    *, gvs: bool = False, current: str = "", pending: int = 0, user: str = "", csrf_field: str = ""
) -> str:
    """Top nav. Chat and Admin are tabs; only ``current`` (a path) is highlighted.

    ``pending`` (admins only) is the pending-approvals badge on Chat. ``user`` (a signed-in
    non-admin) adds a Log out button."""
    items = [("/", "Chat"), ("/admin", "Admin")]
    if gvs:
        items += [
            ("/gvs/role", "Role"),
            ("/gvs/skills", "Skills"),
            ("/gvs/memory", "Memory"),
            ("/gvs/activity", "Activity"),
        ]
    bits: list[str] = []
    for href, name in items:
        on = href == current
        klass = " class='cta current' aria-current=page" if on else ""
        badge = ""
        if href == "/":
            hidden = "" if pending else " hidden"
            badge = (
                f"<span class=chat-badge data-pending={pending}{hidden} "
                f"aria-label='{pending} pending approvals'>{pending}</span>"
            )
        link = f"<a href='{href}'{klass}>{name}</a>"
        bits.append(f"<span class=nav-chat>{link}{badge}</span>" if badge else link)
    if user:
        bits.append(
            f"<form method=post action=/logout class=logout-form>{csrf_field}"
            f"<button class='secondary logout'>Log out {esc(user)}</button></form>"
        )
    return " ".join(bits)


def _header(brand: str, nav: str) -> str:
    links = nav or ""
    return (
        "<header class=site><div class=bar><div class=brand-lockup>"
        f"<a class=gvs-mark href='{GVS_HOME}' rel='noopener noreferrer' target=_blank>"
        f"<img src={MARK} alt='Gold Valley Solutions' width=311 height=220></a>"
        f"<a class=brand href=/>{brand}</a></div>"
        f"<nav class=desktop>{links}</nav>"
        "<button type=button class=nav-toggle id=navToggle aria-label='Open menu' "
        f"aria-expanded=false aria-controls=mobileMenu>{_BURGER}</button>"
        "</div>"
        f"<nav id=mobileMenu class='mobile hidden'><div class=sheet>{links}</div></nav>"
        "</header>"
    )


def _footer() -> str:
    return (
        "<footer class=site>"
        f"<a href='{GVS_HOME}' rel='noopener noreferrer' target=_blank>"
        f"<img src={MARK} alt='Gold Valley Solutions' width=311 height=220>"
        f"<span>{esc(FOOTER_TEXT)}</span></a></footer>"
    )


def page(
    title: str,
    body: str,
    status: int = 200,
    csrf: str | None = None,
    *,
    bot: str | None = None,
    card: bool = False,
    nav: str = "",
    layout: str = "",
) -> HTMLResponse:
    brand = esc(bot or title)
    inner = f'<div class="card">{body}</div>' if card else body
    classes = [name for name in (("auth" if card else ""), layout) if name]
    klass = f" class='{' '.join(classes)}'" if classes else ""
    doc = (
        "<!doctype html><html lang=en><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1,"
        "interactive-widget=resizes-content'>"
        f"<title>{esc(title)}</title>"
        f"<link rel=icon href={MARK} type=image/png>"
        "<link rel=stylesheet href=/static/theme.css></head>"
        f"<body{klass}>{_header(brand, nav)}"
        f"<main>{inner}</main>"
        f"{_footer()}"
        "<script src=/static/bot.js defer></script></body></html>"
    )
    resp = HTMLResponse(doc, status_code=status)
    if csrf:
        resp.set_cookie("gvs_csrf", csrf, httponly=True, samesite="lax", path="/")
    return resp


def rejected(request: Any) -> HTMLResponse:
    return page("Rejected", "<h1>Rejected</h1>", status=403, bot=bot_name(request))


def not_found(request: Any) -> HTMLResponse:
    return page("Not found", "<h1>Not found</h1>", status=404, bot=bot_name(request))


def server_error(request: Any) -> HTMLResponse:
    return page(
        "Error",
        "<h1>Something went wrong</h1><p class=muted>Please try again.</p>",
        status=500,
        bot=bot_name(request),
    )


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    return ("•" * 4) + value[-4:] if len(value) > 4 else "••••"
