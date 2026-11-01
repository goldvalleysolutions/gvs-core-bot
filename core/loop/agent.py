"""Agent loop: load memory, call the LLM, run allowlisted tools, log every step."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from core.llm.base import Message, get_adapter
from core.llm.check import chat_message, classify
from core.llm.providers import (
    adapter_spec,
    effective_model,
    label,
    saved_key_for,
    saved_peer,
)
from core.memory.layers import WAITING_REPLY, load_messages, save_turn, system_prompt
from core.services.actions import queue
from core.store import BotStore
from core.tools.registry import Blocked, call, describe, get_spec, schemas_for
from core.tools.untrusted import tag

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
        tools = [n for n in tools if (get_spec(n) and get_spec(n).kind == "read")]
    provider = saved_peer(store)
    model = effective_model(provider, store.get_setting("llm_model"))
    cap_reached = store.cap_reached() and provider != "stub"
    if cap_reached:
        store.log(actor, "cap_reached", f"spent={store.spent_usd()}", source=source)
        provider, model = "stub", "stub"
    name, options = adapter_spec(provider, saved_key_for(store, provider))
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


def _is_action(name: str) -> bool:
    spec = get_spec(name)
    return spec is None or spec.kind == "action"


def _is_untrusted(name: str) -> bool:
    spec = get_spec(name)
    return bool(spec and spec.untrusted)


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
    tainted = False  # an untrusted result is in context: actions need the owner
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
        queued_only = True
        results: list[Message] = []
        for item in reply.tool_calls:
            name, args = item.get("name", ""), item.get("args") or {}
            info = describe(name, args)
            gated = tainted and name in tools and _is_action(name)
            if gated:
                store.log(actor, "safety.untrusted_gate", f"tool={name} queued", source=source)
            if (name in needs_approval or gated) and name in tools:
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
                results.append(
                    Message(
                        "tool",
                        "Approval requested. A bot admin must approve it first.",
                        tool_call_id=str(item.get("id") or ""),
                    )
                )
                continue
            queued_only = False
            emit({"type": "tool", "status": "running", **info})
            status = "done"
            # Taint before it runs: even its error text is outside content.
            tainted = tainted or (name in tools and _is_untrusted(name))
            try:
                result = call(name, args, tools, store, actor, source=source)
            except Blocked as exc:
                blocked, status = True, "blocked"
                result = str(exc)
            except Exception as exc:  # tool refused or failed; reply instead of a 500
                status = "failed"
                result = f"error: {exc}"
                if _is_untrusted(name):
                    result = tag(result, name)
            emit({"type": "tool", "status": status, **info})
            results.append(Message("tool", result, tool_call_id=str(item.get("id") or "")))
        # One assistant turn holding the reply text and every call, then one result per
        # call, so adapters can pair results with calls (Anthropic tool_use_id).
        messages.append(Message("assistant", reply.text, tool_calls=tuple(reply.tool_calls)))
        messages.extend(results)
        reply_text = reply.text
        if queued_only:
            # Everything asked for waits on a bot admin: end the turn here (no extra model
            # call). The model replies again once the card is decided (``follow_up``).
            reply_text = reply.text or WAITING_REPLY
            break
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


FOLLOW_UP_LIMIT = 2000


def follow_up(store: BotStore, aid: str) -> str:
    """After a decision, the chat continues: the model gets the outcome and replies once.

    Only for approvals that came from a chat conversation. No tools are offered (one
    short message, never another action). The reply is saved in that conversation after
    the card and on the approval row. Any model error is logged and gives no reply; the
    decision itself already happened. Respects the spend cap like a normal turn.
    """
    row = store.get_approval(aid)
    if not row or row["status"] not in ("approved", "denied") or row.get("followup"):
        return ""
    conv, owner = row.get("conversation_id"), row.get("owner") or ""
    if not conv or not owner:
        return ""
    who = row.get("decided_by") or "the bot admin"
    what = row.get("summary") or row["tool"]
    if row["status"] == "approved":
        outcome = (
            f"The bot admin ({who}) approved '{what}' and it ran. "
            f"Result: {str(row.get('result') or '')[:FOLLOW_UP_LIMIT]}"
        )
    else:
        reason = f" Reason: {row['reason']}" if row.get("reason") else ""
        outcome = (
            f"DECLINED BY THE ADMIN: the bot admin ({who}) declined '{what}', so it did not "
            f"run. The tool works; the admin chose not to allow it.{reason}"
        )
    provider = saved_peer(store)
    model = effective_model(provider, store.get_setting("llm_model"))
    if store.cap_reached() and provider != "stub":
        provider, model = "stub", "stub"
    name, options = adapter_spec(provider, saved_key_for(store, provider))
    if row["status"] == "approved":
        instruction = (
            "An action you requested was just approved by the bot admin and ran. Tell the "
            "user the outcome in one or two short sentences."
        )
    else:
        instruction = (
            "An action you requested was just declined by the bot admin. In one or two "
            "short sentences, tell the user plainly that the admin declined it, so it was "
            "not done. Do not say the tool is unavailable, broken or failed, and do not "
            "offer to try it again."
        )
    messages = [
        Message("system", system_prompt(store, owner, instruction)),
        *load_messages(store, owner, conv),
        Message("assistant", f"tool {row['tool']}"),
        Message("tool", outcome),
    ]
    try:
        adapter = get_adapter(name, **options)
        reply = adapter.chat(messages, [], model)
        cost = adapter.cost(reply.usage)
        if cost:
            store.add_spend(cost)
    except Exception as err:
        kind, code = classify(err)
        detail = f"kind={kind} type={type(err).__name__}" + (f" http={code}" if code else "")
        log.warning("approval follow-up failed provider=%s %s", provider, detail)
        store.log("bot", "llm_error", f"follow-up provider={provider} {detail}", source="chat")
        return ""
    text = (reply.text or "").strip()
    if not text:
        return ""
    store.add_message(owner, "assistant", text, conv)
    store.set_followup(aid, text)
    store.log("bot", "approval.followup", f"id={aid} {text[:200]}", source="chat")
    return text
