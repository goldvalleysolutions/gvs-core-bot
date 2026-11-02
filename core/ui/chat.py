"""Chat window markup: bot on the left (GVS mark), user on the right (user icon).

The same ``<template>`` rows are cloned by ``bot.js`` for fetch-sent turns, so the
server and the browser render identical bubbles. Without JS the form posts normally.
"""

from __future__ import annotations

from typing import Any

from core.ui.html import esc

BOT_AVATAR = "<img class=avatar src=/static/brand/gvs-mark.png alt='' width=32 height=32>"
USER_AVATAR = (
    "<span class='avatar user-avatar' aria-hidden=true>"
    "<svg viewBox='0 0 24 24' width=20 height=20 fill=none stroke=currentColor stroke-width=2 "
    "stroke-linecap=round stroke-linejoin=round><circle cx=12 cy=8 r=4></circle>"
    "<path d='M4 21c0-4 4-6 8-6s8 2 8 6'></path></svg></span>"
)


def message_row(role: str, text: str, *, error: bool = False) -> str:
    """One chat row. ``role`` is ``user`` or anything else (the bot)."""
    if role == "user":
        return (
            "<li class='msg you'>"
            f"<div class=bubble><span class=sr-only>You said: </span>{esc(text)}</div>"
            f"{USER_AVATAR}</li>"
        )
    klass = "msg bot error" if error else "msg bot"
    alert = " role=alert" if error else ""
    return (
        f"<li class='{klass}'{alert}>{BOT_AVATAR}"
        f"<div class=bubble><span class=sr-only>Bot said: </span>{esc(text)}</div></li>"
    )


def chat_window(
    messages: list[dict[str, Any]],
    failed: tuple[str, str] | None = None,
    name: str = "Bot",
    conversation: str = "",
    card: Any = None,
    read_only: bool = False,
) -> str:
    """Transcript, the composer form and the templates ``bot.js`` clones.

    ``read_only`` (an admin reviewing someone else's conversation for a pending approval)
    drops the composer: the admin can approve or deny, never chat into that thread.

    ``card(approval_id)`` renders an approval row (``role == "approval"``) as its card.
    """
    rows = [
        (card(m.get("content") or "") if card else "")
        if m.get("role") == "approval"
        else message_row(m.get("role") or "", m.get("content") or "")
        for m in messages
    ]
    if failed:  # an adapter error: shown once, never saved as a model reply
        rows.append(message_row("user", failed[0]))
        rows.append(message_row("bot", failed[1], error=True))
    empty = "" if rows else f"<p class='muted chat-empty'>Say hello to {esc(name)}.</p>"
    thinking = (
        f"<li class='msg bot thinking' aria-live=polite>{BOT_AVATAR}"
        "<div class=bubble><span class=sr-only>Bot is thinking</span>"
        "<span class=dots aria-hidden=true><i></i><i></i><i></i></span>"
        "<span class=thinking-label></span>"
        "<ol class=activity aria-label='What the bot is doing'></ol></div></li>"
    )
    return (
        f"<div class=chat><div class=chat-scroll id=chat-scroll>{empty}"
        f"<ol class=chat-log id=chat-log aria-live=polite aria-label='Conversation'>"
        f"{''.join(rows)}</ol></div>"
        "<button type=button class='jump-latest' id=jump-latest hidden>"
        "Jump to latest ↓</button>"
        + (
            "<p class='muted review-note' id=review-note>Read-only: you can approve or deny "
            "here, but not reply in this conversation.</p>"
            if read_only
            else "<form method=post class=composer id=chat-form>"
            f"<input type=hidden name=conversation id=conversation value='{esc(conversation)}'>"
            "<label for=text class=sr-only>Message</label>"
            "<textarea id=text name=text rows=1 required autofocus "
            "placeholder='Type a message…' aria-describedby=compose-hint></textarea>"
            "<span id=compose-hint class=sr-only>Enter sends, Shift+Enter adds a line.</span>"
            "<button id=chat-send>Send</button></form>"
        )
        + ""
        f"<template id=tpl-you>{message_row('user', '')}</template>"
        f"<template id=tpl-bot>{message_row('bot', '')}</template>"
        f"<template id=tpl-thinking>{thinking}</template>"
        "</div>"
    )


def _date(ts: float) -> str:
    import time

    return time.strftime("%b %d", time.localtime(ts)).replace(" 0", " ")


def _pending_mark(n: int) -> str:
    if not n:
        return ""
    word = "approval" if n == 1 else "approvals"
    return (
        f"<span class=pending-mark title='{n} pending {word}'>"
        f"<span aria-hidden=true>{n}</span><span class=sr-only>, {n} pending {word}</span></span>"
    )


def chat_sidebar(
    convs: list[dict[str, Any]],
    current: str,
    csrf_field: str,
    pending: dict[str, int] | None = None,
    review: list[dict[str, Any]] | None = None,
) -> str:
    """History sidebar: New chat, past conversations, delete with a glass confirm.

    ``pending`` marks conversations with pending approvals; ``review`` (admins only) is the
    *Needs approval* group: other people's conversations (and MCP) waiting on a decision.
    """
    pending = pending or {}
    items: list[str] = []
    dialogs: list[str] = []
    for conv in convs:
        cid = esc(conv["id"])
        title = esc(conv["title"])
        here = " aria-current=page" if conv["id"] == current else ""
        items.append(
            f"<li class=conv data-id={cid}><a href='/?c={cid}'{here}>"
            f"<span class=conv-title>{title}</span>{_pending_mark(pending.get(conv['id'], 0))}"
            f"<small class=conv-date>{esc(_date(conv['updated']))}</small></a>"
            f"<button type=button class=conv-del data-dialog-open=del-{cid} "
            f"aria-label='Delete {title}' title=Delete>"
            "<svg viewBox='0 0 24 24' width=16 height=16 fill=none stroke=currentColor "
            "stroke-width=2 stroke-linecap=round aria-hidden=true><path d='M4 7h16M9 7V4h6v3"
            "M6 7l1 13h10l1-13'/></svg></button></li>"
        )
        dialogs.append(
            f"<dialog id=del-{cid} class=glass-dialog aria-labelledby=del-{cid}-t>"
            f"<h2 id=del-{cid}-t>Delete this chat?</h2>"
            f"<p class=muted>“{title}” and its messages will be removed. This can't be undone.</p>"
            f"<form method=post action=/chat/delete>{csrf_field}"
            f"<input type=hidden name=conversation value={cid}>"
            "<div class=btn-row><button class=danger>Delete</button>"
            "<button type=button class=secondary data-dialog-close>Cancel</button></div>"
            "</form></dialog>"
        )
    listing = (
        f"<ul class=conv-list id=conv-list>{''.join(items)}</ul>"
        if items
        else "<ul class=conv-list id=conv-list></ul>"
        "<p class='muted conv-none'>No past chats yet.</p>"
    )
    group = ""
    if review:
        rows = "".join(
            f"<li class='conv review' data-id={esc(r['id'])}>"
            f"<a href='/?review={esc(r['id'])}'"
            f"{' aria-current=page' if r['id'] == current else ''}>"
            f"<span class=conv-title>{esc(r['title'])}</span>{_pending_mark(int(r['n']))}</a></li>"
            for r in review
        )
        group = (
            "<h2 class='side-h needs-h' id=needs-approval-h>Needs approval</h2>"
            f"<ul class='conv-list needs-approval' id=needs-approval "
            f"aria-labelledby=needs-approval-h>{rows}</ul>"
        )
    return (
        "<aside class=chat-side id=chat-side aria-label='Chat history'>"
        "<a class='btn new-chat' href='/?new=1'>+ New chat</a>"
        f"{group}<h2 class=side-h>History</h2>{listing}</aside>{''.join(dialogs)}"
    )
