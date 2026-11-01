"""Model providers as peers: OpenRouter, OpenAI, Anthropic (Claude), xAI (Grok), test stub.

Two adapters sit behind them: ``openai_compat`` (OpenRouter, OpenAI and xAI share the
OpenAI wire format, picked by ``base_url``) and ``anthropic`` (Claude's own Messages API),
plus ``stub``. That split is an implementation detail; the UI and the saved
``llm_provider`` setting use the peer id. Old settings (``llm_provider=openai_compat`` +
``llm_preset=<vendor>``) are read as the matching peer, so nothing needs migrating by hand.
"""

from __future__ import annotations

from typing import Any

from core.llm.anthropic import CURATED_MODELS as ANTHROPIC_MODELS
from core.llm.openai_compat import BASE_URLS
from core.llm.openai_compat import CURATED_MODELS as COMPAT_MODELS

PEERS: tuple[tuple[str, str], ...] = (
    ("openrouter", "OpenRouter"),
    ("openai", "OpenAI"),
    ("anthropic", "Anthropic (Claude)"),
    ("xai", "xAI (Grok)"),
    ("stub", "Test model (stub, for testing only, no key)"),
)
PEER_IDS: tuple[str, ...] = tuple(p for p, _ in PEERS)
COMPAT_PEERS: tuple[str, ...] = tuple(BASE_URLS)  # openrouter, openai, xai
SHORT_LABELS = {"openrouter": "OpenRouter", "openai": "OpenAI", "xai": "xAI"}
SHORT_LABELS.update({"anthropic": "Claude (Anthropic)", "stub": "the test model"})


def normalize(provider: str | None, preset: str | None = None) -> str:
    """Peer id for a saved or submitted provider. ``openai_compat`` + preset → the preset."""
    provider = (provider or "").strip()
    if provider == "openai_compat":
        return preset if preset in COMPAT_PEERS else "openrouter"
    return provider if provider in PEER_IDS else "stub"


def saved_peer(store: Any) -> str:
    return normalize(store.get_setting("llm_provider"), store.get_setting("llm_preset"))


KEY_PEER_SETTING = "llm_key_provider"


def key_peer(store: Any) -> str:
    """The provider the saved key was saved for (older bots: the saved provider)."""
    if store is None or not store.get_secret("LLM_API_KEY"):
        return ""
    saved_for = store.get_setting(KEY_PEER_SETTING)
    return normalize(saved_for) if saved_for else saved_peer(store)


def backfill_key_peer(store: Any) -> None:
    """Upgraded bots: record which provider the saved key belongs to (once), from the
    saved provider, before anything can overwrite ``llm_provider``."""
    if store.get_setting(KEY_PEER_SETTING) or not store.get_secret("LLM_API_KEY"):
        return
    peer = saved_peer(store)
    if peer != "stub":
        store.set_setting(KEY_PEER_SETTING, peer)


def saved_key_for(store: Any, peer: str) -> str:
    """The saved key, only for the provider it was saved for (never sent to another)."""
    if store is None or peer == "stub" or peer != key_peer(store):
        return ""
    return store.get_secret("LLM_API_KEY") or ""


def adapter_spec(peer: str, api_key: str = "") -> tuple[str, dict[str, Any]]:
    """``(adapter name, options)`` for ``get_adapter``."""
    if peer in COMPAT_PEERS:
        return "openai_compat", {"base_url": peer, "api_key": api_key}
    if peer == "anthropic":
        return "anthropic", {"api_key": api_key}
    return "stub", {}


def suggestions(peer: str) -> list[str]:
    if peer in COMPAT_PEERS:
        return list(COMPAT_MODELS[peer])
    if peer == "anthropic":
        return list(ANTHROPIC_MODELS)
    return ["stub"]


# Setup preselects the first of these with a key (env or saved); none → Anthropic.
DEFAULT_PEER_ORDER: tuple[str, ...] = ("anthropic", "openai", "openrouter", "xai")


def recommended_model(peer: str) -> str:
    """The provider's recommended default: the first curated id (Anthropic: Sonnet)."""
    return suggestions(peer)[0]


def effective_model(peer: str, model: str | None) -> str:
    """Blank (or ``stub``) model on a real provider → its recommended default.

    ``stub`` is never sent to a real provider.
    """
    if peer == "stub":
        return "stub"
    model = (model or "").strip()
    return model if model and model != "stub" else recommended_model(peer)


def default_peer(store: Any, env_peers: set[str] | None = None) -> str:
    """First peer in ``DEFAULT_PEER_ORDER`` with a key in env or the store, else Anthropic."""
    if env_peers is None:
        from core.config.loader import provider_keys_in_env

        env_peers = provider_keys_in_env()
    have = set(env_peers)
    if key_peer(store):
        have.add(key_peer(store))
    return next((p for p in DEFAULT_PEER_ORDER if p in have), "anthropic")


def label(peer: str) -> str:
    return SHORT_LABELS.get(peer, "the AI service")
