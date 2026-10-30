"""Agent loop: load memory, call the LLM, run allowlisted tools, log every step."""

from __future__ import annotations

from typing import Any

from core.llm.base import Message, get_adapter
from core.memory.layers import load_messages, save_turn, system_prompt
from core.store import BotStore
from core.tools.registry import Blocked, call, schemas_for

DEFAULT_STEP_LIMIT = 6


def run_turn(
    store: BotStore,
    text: str,
    user_key: str,
    allowed: list[str],
    actor: str = "visitor",
    source: str = "chat",
    read_only: bool = False,
) -> dict[str, Any]:
    """Run one user turn. Returns ``{text, blocked, cap_reached}``."""
    tools = [n for n in allowed]
    if read_only:
        from core.tools.registry import get_spec

        tools = [n for n in tools if (get_spec(n) and get_spec(n).kind == "read")]
    provider = store.get_setting("llm_provider") or "stub"
    model = store.get_setting("llm_model") or "stub"
    cap_reached = store.cap_reached() and provider != "stub"
    if cap_reached:
        store.log(actor, "cap_reached", f"spent={store.spent_usd()}", source=source)
        provider, model = "stub", "stub"
    options: dict[str, Any] = {}
    if provider == "openai_compat":
        options = {
            "api_key": store.get_secret("LLM_API_KEY") or "",
            "base_url": store.get_setting("llm_preset") or "openrouter",
        }
    elif provider == "anthropic":
        options = {"api_key": store.get_secret("LLM_API_KEY") or ""}
    adapter = get_adapter(provider, **options)
    messages = [Message("system", system_prompt(store, user_key)), *load_messages(store, user_key)]
    messages.append(Message("user", text))
    schemas = schemas_for(tools)
    blocked = False
    reply_text = ""
    for _step in range(DEFAULT_STEP_LIMIT):
        reply = adapter.chat(messages, schemas, model)
        cost = adapter.cost(reply.usage)
        if cost:
            store.add_spend(cost)
        if not reply.tool_calls:
            reply_text = reply.text
            break
        for item in reply.tool_calls:
            name, args = item.get("name", ""), item.get("args") or {}
            try:
                result = call(name, args, tools, store, actor, source=source)
            except Blocked as exc:
                blocked = True
                result = str(exc)
            except Exception as exc:  # tool refused or failed; reply instead of a 500
                result = f"error: {exc}"
            messages.append(Message("assistant", f"tool {name}"))
            messages.append(Message("tool", result))
        reply_text = reply.text
    else:
        reply_text = reply_text or "(step limit)"
    save_turn(store, user_key, text, reply_text)
    store.log(actor, "reply", reply_text[:200], source=source)
    return {"text": reply_text, "blocked": blocked, "cap_reached": cap_reached}
