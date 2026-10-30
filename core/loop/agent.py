"""Agent loop: load memory, call the LLM, run allowlisted tools, log every step."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from core.llm.base import Message, get_adapter
from core.llm.check import chat_message, classify
from core.llm.providers import adapter_spec, label, saved_peer
from core.memory.layers import load_messages, save_turn, system_prompt
from core.services.actions import queue
from core.store import BotStore
from core.tools.registry import Blocked, call, describe, schemas_for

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
    on_event: Callable[[dict[str, Any]], None] | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    """Run one user turn. Returns ``{text, blocked, cap_reached}``.

    An adapter error never raises: the reply is a friendly message, ``error`` is set to
    its kind, and nothing is saved to the transcript or memory (the model said nothing).
    """
    tools = [n for n in allowed]
    if read_only:
        from core.tools.registry import get_spec

        tools = [n for n in tools if (get_spec(n) and get_spec(n).kind == "read")]
    provider = saved_peer(store)
    model = store.get_setting("llm_model") or "stub"
    cap_reached = store.cap_reached() and provider != "stub"
    if cap_reached:
        store.log(actor, "cap_reached", f"spent={store.spent_usd()}", source=source)
        provider, model = "stub", "stub"
    name, options = adapter_spec(provider, store.get_secret("LLM_API_KEY") or "")
    try:
        return _turn(
            store,
            text,
            user_key,
            tools,
            actor,
            source,
            name,
            model,
            options,
            cap_reached,
            _safe_emit(on_event),
            conversation_id,
        )
    except Exception as err:
        kind, code = classify(err)
        who = label(provider)
        detail = f"kind={kind} type={type(err).__name__}" + (f" http={code}" if code else "")
        log.warning("chat llm error provider=%s %s", provider, detail)
        store.log(actor, "llm_error", f"provider={provider} {detail}", source=source)
        return {
            "text": chat_message(kind, is_admin=is_admin, who=who, code=code),
            "blocked": False,
            "cap_reached": cap_reached,
            "error": kind,
        }


def _safe_emit(
    on_event: Callable[[dict[str, Any]], None] | None,
) -> Callable[[dict[str, Any]], None]:
    """Activity events for live steps. A broken listener never breaks the turn."""

    def emit(event: dict[str, Any]) -> None:
        if on_event is None:
            return
        try:
            on_event(event)
        except Exception:
            log.debug("activity listener failed", exc_info=True)

    return emit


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
    emit: Callable[[dict[str, Any]], None],
    conversation_id: str | None = None,
) -> dict[str, Any]:
    adapter = get_adapter(provider, **options)
    messages = [
        Message("system", system_prompt(store, user_key)),
        *load_messages(store, user_key, conversation_id),
    ]
    messages.append(Message("user", text))
    schemas = schemas_for(tools)
    needs_approval = set(json.loads(store.get_setting("approval_required") or "[]"))
    approvals: list[str] = []
    blocked = False
    reply_text = ""
    for step in range(DEFAULT_STEP_LIMIT):
        emit({"type": "thinking", "label": "Thinking" if step == 0 else "Thinking it over"})
        reply = adapter.chat(messages, schemas, model)
        cost = adapter.cost(reply.usage)
        if cost:
            store.add_spend(cost)
        if not reply.tool_calls:
            reply_text = reply.text
            break
        for item in reply.tool_calls:
            name, args = item.get("name", ""), item.get("args") or {}
            info = describe(name, args)
            if name in needs_approval and name in tools:
                # Not run: queued for a bot admin. The card shows in this conversation.
                queued = queue(
                    store,
                    name,
                    args,
                    actor,
                    source=source,
                    owner=user_key,
                    conversation_id=conversation_id,
                )
                approvals.append(queued["approval_id"])
                emit({"type": "approval", "status": "pending", "id": queued["approval_id"], **info})
                messages.append(Message("assistant", f"tool {name}"))
                messages.append(
                    Message("tool", "Approval requested. A bot admin must approve it first.")
                )
                continue
            emit({"type": "tool", "status": "running", **info})
            status = "done"
            try:
                result = call(name, args, tools, store, actor, source=source)
            except Blocked as exc:
                blocked, status = True, "blocked"
                result = str(exc)
            except Exception as exc:  # tool refused or failed; reply instead of a 500
                status = "failed"
                result = f"error: {exc}"
            emit({"type": "tool", "status": status, **info})
            messages.append(Message("assistant", f"tool {name}"))
            messages.append(Message("tool", result))
        reply_text = reply.text
    else:
        reply_text = reply_text or "(step limit)"
    save_turn(store, user_key, text, reply_text, conversation_id)
    for aid in approvals:  # the card, after the reply, so it survives reload/reopen
        store.add_message(user_key, "approval", aid, conversation_id)
    store.log(actor, "reply", reply_text[:200], source=source)
    return {
        "text": reply_text,
        "blocked": blocked,
        "cap_reached": cap_reached,
        "approvals": approvals,
    }
