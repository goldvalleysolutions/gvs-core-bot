"""Build an adapter from setup/admin values and test it with friendly, key-free errors.

Used by ``/setup`` (Test model, self-test) so an adapter error never becomes a 500.
Messages never contain the API key. OpenRouter's public model list is fetched here too.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from core.llm.base import LLMAdapter, Message, get_adapter

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
MODELS_TIMEOUT_S = 10
PROVIDER_LABELS = {
    "openrouter": "OpenRouter",
    "openai": "OpenAI",
    "xai": "xAI",
    "anthropic": "Claude (Anthropic)",
}


def resolve(form: dict[str, str], store: Any) -> dict[str, str]:
    """Submitted provider/preset/key/model, each falling back to the saved value when blank."""
    return {
        "provider": form.get("provider") or store.get_setting("llm_provider") or "stub",
        "preset": form.get("preset") or store.get_setting("llm_preset") or "openrouter",
        "model": (form.get("model") or "").strip() or store.get_setting("llm_model") or "",
        "api_key": (form.get("api_key") or "").strip() or store.get_secret("LLM_API_KEY") or "",
    }


def build_adapter(provider: str, preset: str = "openrouter", api_key: str = "") -> LLMAdapter:
    if provider == "openai_compat":
        return get_adapter(provider, base_url=preset or "openrouter", api_key=api_key)
    if provider == "anthropic":
        return get_adapter(provider, api_key=api_key)
    return get_adapter(provider)


def _label(provider: str, preset: str) -> str:
    if provider == "anthropic":
        return PROVIDER_LABELS["anthropic"]
    return PROVIDER_LABELS.get(preset, "the chat service")


def _scrub(text: str, api_key: str) -> str:
    return text.replace(api_key, "[key]") if api_key else text


def classify(err: BaseException) -> tuple[str, int | None]:
    """Map an adapter exception to ``(kind, http_code)``. Kinds: config, auth, model,
    rate_limit, http, network, unexpected."""
    if isinstance(err, urllib.error.HTTPError):
        code = err.code
        if code in (401, 403):
            return "auth", code
        if code == 404:
            return "model", code
        if code == 429:
            return "rate_limit", code
        return "http", code
    if isinstance(err, ValueError):
        return "config", None
    if isinstance(err, urllib.error.URLError | TimeoutError | ConnectionError | OSError):
        return "network", None
    return "unexpected", None


def setup_message(err: BaseException, who: str, model: str, api_key: str = "") -> str:
    kind, code = classify(err)
    if kind == "config":
        return _scrub(f"The model settings are incomplete: {err}.", api_key)
    if kind == "auth":
        return f"{who} did not accept that account key (HTTP {code}). Check the key."
    if kind == "model":
        return f"{who} does not know the model '{model}' (HTTP 404). Pick another model."
    if kind == "rate_limit":
        return f"{who} is rate-limiting or out of credit (HTTP 429). Try again later."
    if kind == "http":
        return f"{who} returned an error (HTTP {code}). Try again or pick another model."
    if kind == "network":
        return f"Could not reach {who}. Check the internet connection and try again."
    return f"Model test failed ({type(err).__name__}). Check the provider, key and model."


_CHAT_USER = {
    "config": "The bot's AI service isn't set up yet, so it can't answer right now.",
    "auth": "The bot's AI service didn't accept its key, so it can't answer right now.",
    "model": "The bot's AI service doesn't recognise the model it is set to use.",
    "rate_limit": "The bot's AI service is busy or out of credit. Please try again later.",
    "http": "The bot's AI service returned an error. Please try again in a moment.",
    "network": "The bot couldn't reach its AI service. Please try again in a moment.",
    "unexpected": "Something went wrong while the bot was answering. Please try again.",
}
_CHAT_ADMIN = {
    "config": "An admin can add the key and model in Admin → Model.",
    "auth": "An admin can fix the key in Admin → Model.",
    "model": "An admin can pick another model in Admin → Model.",
    "rate_limit": "An admin can check the account's credit or limits, or switch model in "
    "Admin → Model.",
    "http": "If it keeps happening, an admin can check the provider in Admin → Model.",
    "network": "If it keeps happening, an admin can check the provider in Admin → Model.",
    "unexpected": "If it keeps happening, an admin can check Admin → Model and the logs.",
}


def chat_message(
    kind: str, *, is_admin: bool = False, who: str = "", code: int | None = None
) -> str:
    """Plain-words chat reply for an adapter error. Admins also get where to fix it."""
    text = _CHAT_USER.get(kind, _CHAT_USER["unexpected"])
    if is_admin:
        detail = f" ({who}" + (f", HTTP {code}" if code else "") + ")" if who else ""
        text = f"{text}{detail} {_CHAT_ADMIN.get(kind, _CHAT_ADMIN['unexpected'])}"
    return text


def label(provider: str, preset: str) -> str:
    return _label(provider, preset)


def test_model(values: dict[str, str]) -> str | None:
    """Return ``None`` when the model answers, else a friendly message (never the key)."""
    provider, preset = values.get("provider") or "stub", values.get("preset") or "openrouter"
    model, api_key = values.get("model") or "", values.get("api_key") or ""
    who = _label(provider, preset)
    if provider == "stub":
        return None
    if not api_key:
        return f"Add your {who} account key, then test again."
    if not model:
        return "Choose or type a model id, then test again."
    try:
        adapter = build_adapter(provider, preset, api_key)
        reply = adapter.chat([Message("user", "Reply with OK.")], [], model)
    except Exception as err:  # setup must never 500 on an adapter error
        return setup_message(err, who, model, api_key)
    if provider != "stub" and not (reply.text or reply.tool_calls):
        return f"{who} answered with an empty reply. Try another model."
    return None


def openrouter_models() -> list[str]:
    """OpenRouter's free public model list (no key). Empty list on any failure."""
    request = urllib.request.Request(OPENROUTER_MODELS_URL, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=MODELS_TIMEOUT_S) as resp:  # noqa: S310
            data = json.load(resp)
        return sorted({str(m["id"]) for m in data.get("data", []) if m.get("id")})
    except Exception:  # degrade to the typed / suggested list
        return []
