"""Agent loop: load memory, call the LLM, run allowlisted tools, log every step."""

from __future__ import annotations

import logging
from typing import Any

from core.llm.base import Message, get_adapter
from core.llm.check import chat_message, classify, label
from core.memory.layers import load_messages, save_turn, system_prompt
from core.store import BotStore
from core.tools.registry import Blocked, call, schemas_for

DEFAULT_STEP_LIMIT = 6
log = logging.getLogger("gvs.llm")


def run_turn(
    store: BotStore,
    text: str,
    user_key: str,
    allowed: list[str],
    actor: str = "visitor",
    source: str = "chat",
    read_only: bool = False,
    is_admin: bool = False,
) -> dict[str, Any]:
    """Run one user turn. Returns ``{text, blocked, cap_reached}``.

    An adapter error never raises: the reply is a friendly message, ``error`` is set to
    its kind, and nothing is saved to the transcript or memory (the model said nothing).
    """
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
    try:
        return _turn(
            store, text, user_key, tools, actor, source, provider, model, options, cap_reached
        )
    except Exception as err:
        kind, code = classify(err)
        who = label(provider, store.get_setting("llm_preset") or "openrouter")
        detail = f"kind={kind} type={type(err).__name__}" + (f" http={code}" if code else "")
        log.warning("chat llm error provider=%s %s", provider, detail)
        store.log(actor, "llm_error", f"provider={provider} {detail}", source=source)
        return {
            "text": chat_message(kind, is_admin=is_admin, who=who, code=code),
            "blocked": False,
            "cap_reached": cap_reached,
            "error": kind,
        }


def _turn(
    store: BotStore,
    text: str,
    user_key: str,
    tools: list[str],
    actor: str,
    source: str,
    provider: str,
    model: str,
    options: dict[str, Any],
    cap_reached: bool,
) -> dict[str, Any]:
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
