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
    except ValueError as err:
        return _scrub(f"The model settings are incomplete: {err}.", api_key)
    except urllib.error.HTTPError as err:
        if err.code in (401, 403):
            return f"{who} did not accept that account key (HTTP {err.code}). Check the key."
        if err.code == 404:
            return f"{who} does not know the model '{model}' (HTTP 404). Pick another model."
        if err.code == 429:
            return f"{who} is rate-limiting or out of credit (HTTP 429). Try again later."
        return f"{who} returned an error (HTTP {err.code}). Try again or pick another model."
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        return f"Could not reach {who}. Check the internet connection and try again."
    except Exception as err:  # setup must never 500 on an adapter error
        return f"Model test failed ({type(err).__name__}). Check the provider, key and model."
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
