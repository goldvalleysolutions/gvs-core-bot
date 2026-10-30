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
    messages: list[dict[str, Any]], failed: tuple[str, str] | None = None, name: str = "Bot"
) -> str:
    """Transcript, the composer form and the templates ``bot.js`` clones."""
    rows = [message_row(m.get("role") or "", m.get("content") or "") for m in messages]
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
        f"<div class=chat>{empty}"
        f"<ol class=chat-log id=chat-log aria-live=polite aria-label='Conversation'>"
        f"{''.join(rows)}</ol>"
        "<form method=post class=composer id=chat-form>"
        "<label for=text class=sr-only>Message</label>"
        "<textarea id=text name=text rows=1 required autofocus "
        "placeholder='Type a message. Enter sends, Shift+Enter adds a line.'></textarea>"
        "<button id=chat-send>Send</button></form>"
        f"<template id=tpl-you>{message_row('user', '')}</template>"
        f"<template id=tpl-bot>{message_row('bot', '')}</template>"
        f"<template id=tpl-thinking>{thinking}</template>"
        "</div>"
    )
