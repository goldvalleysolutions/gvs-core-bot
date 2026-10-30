"""Three memory layers: short-term turns, long-term summaries + lessons, user facts."""

from __future__ import annotations

import re

from core.llm.base import Message
from core.store import BotStore

NAME_RE = re.compile(r"\bI(?:'m| am) ([A-Z][a-zA-Z-]{1,40})\b")


def extract_facts(store: BotStore, user_key: str, text: str) -> None:
    match = NAME_RE.search(text)
    if match:
        store.set_fact(user_key, "name", match.group(1))


WAITING_REPLY = "I've asked the bot admin to approve this. I'll continue once it's decided."


def load_messages(
    store: BotStore, user_key: str, conversation_id: str | None = None
) -> list[Message]:
    """Transcript context: the open conversation only (memory below stays per user)."""
    rows = store.recent_messages(user_key, conversation_id=conversation_id)
    # Approval cards and the canned "waiting for approval" reply stay out of the context:
    # a live model that sees that line in its history copies it instead of calling the
    # tool again (found in the live pass). The follow-up reply carries the outcome.
    return [
        Message(m["role"], m["content"])
        for m in rows
        if m["role"] in ("user", "assistant") and m["content"] != WAITING_REPLY
    ]


def system_prompt(store: BotStore, user_key: str, extra: str = "") -> str:
    parts = [store.role_text() or "You are a helpful bot."]
    skills = store.skills()
    if skills:
        lines = [f"- {s['name']}: {s['text'].splitlines()[0][:120]}" for s in skills]
        parts.append("Skills:\n" + "\n".join(lines))
    facts = store.facts(user_key)
    if facts:
        parts.append("User facts: " + ", ".join(f"{k}={v}" for k, v in facts.items()))
    summaries = store.summaries(user_key)
    if summaries:
        parts.append("Long-term summaries:\n" + "\n".join(summaries[:5]))
    lessons = store.lessons(user_key)
    if lessons:
        parts.append("Lessons:\n" + "\n".join(lessons[:5]))
    if extra:
        parts.append(extra)
    return "\n\n".join(parts)


def save_turn(
    store: BotStore,
    user_key: str,
    user_text: str,
    reply: str,
    conversation_id: str | None = None,
) -> None:
    store.add_message(user_key, "user", user_text, conversation_id)
    store.add_message(user_key, "assistant", reply, conversation_id)
    extract_facts(store, user_key, user_text)
    if reply != WAITING_REPLY:  # the system prompt's summaries must not teach that line
        store.add_summary(user_key, f"User: {user_text[:240]} | Bot: {reply[:240]}")
    if "remember" in user_text.lower():
        store.add_lesson(user_key, user_text[:240])
