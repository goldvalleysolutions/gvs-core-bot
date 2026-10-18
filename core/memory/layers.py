"""Three memory layers: short-term turns, long-term summaries + lessons, user facts."""

from __future__ import annotations

import re

from core.llm.base import Message
from core.store import BoxStore

NAME_RE = re.compile(r"\bI(?:'m| am) ([A-Z][a-zA-Z-]{1,40})\b")


def extract_facts(store: BoxStore, user_key: str, text: str) -> None:
    match = NAME_RE.search(text)
    if match:
        store.set_fact(user_key, "name", match.group(1))


def load_messages(store: BoxStore, user_key: str) -> list[Message]:
    return [Message(m["role"], m["content"]) for m in store.recent_messages(user_key)]


def system_prompt(store: BoxStore, user_key: str, extra: str = "") -> str:
    parts = [store.role_text() or "You are a helpful box."]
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


def save_turn(store: BoxStore, user_key: str, user_text: str, reply: str) -> None:
    store.add_message(user_key, "user", user_text)
    store.add_message(user_key, "assistant", reply)
    extract_facts(store, user_key, user_text)
    store.add_summary(user_key, f"User: {user_text[:240]} | Box: {reply[:240]}")
    if "remember" in user_text.lower():
        store.add_lesson(user_key, user_text[:240])
