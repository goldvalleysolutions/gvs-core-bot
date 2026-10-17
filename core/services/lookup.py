"""Search skills/role and list notes — shared by REST (and later MCP)."""

from __future__ import annotations

from typing import Any

from core.store import BoxStore


def search(store: BoxStore, query: str) -> list[dict[str, str]]:
    q = query.lower()
    hits: list[dict[str, str]] = []
    role = store.role_text()
    if q and q in role.lower():
        hits.append({"kind": "role", "text": role[:400]})
    for skill in store.skills():
        if q in skill["name"].lower() or q in skill["text"].lower():
            hits.append({"kind": "skill", "name": skill["name"], "text": skill["text"][:400]})
    return hits


def list_items(store: BoxStore, collection: str = "notes") -> list[Any]:
    if collection == "notes":
        return store.list_notes()
    if collection == "skills":
        return [s["name"] for s in store.skills()]
    return []
