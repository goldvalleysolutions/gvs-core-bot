"""Setup provider default (first provider with a key, Anthropic first) and the
blank-model fallback to each provider's recommended model. No network."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.config.loader import PROVIDER_KEY_ENV, provider_keys_in_env
from core.llm.check import resolve
from core.llm.providers import default_peer, effective_model, recommended_model
from core.setup.llm_step import model_form
from core.store.db import BotStore

REAL = ("anthropic", "openai", "openrouter", "xai")


@pytest.fixture
def store(tmp_path: Path) -> BotStore:
    return BotStore(tmp_path)


@pytest.fixture(autouse=True)
def _no_env_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in PROVIDER_KEY_ENV.values():
        monkeypatch.delenv(var, raising=False)


def test_no_key_defaults_to_anthropic(store: BotStore) -> None:
    assert default_peer(store) == "anthropic"
    assert default_peer(None, set()) == "anthropic"


@pytest.mark.parametrize(
    ("env", "want"),
    [
        ({"XAI_API_KEY": "x"}, "xai"),
        ({"OPENROUTER_API_KEY": "x", "XAI_API_KEY": "x"}, "openrouter"),
        ({"OPENAI_API_KEY": "x", "OPENROUTER_API_KEY": "x"}, "openai"),
        ({"ANTHROPIC_API_KEY": "x", "OPENAI_API_KEY": "x"}, "anthropic"),
        ({"OPENAI_API_KEY": "  "}, "anthropic"),
    ],
)
def test_env_key_picks_provider(
    monkeypatch: pytest.MonkeyPatch, store: BotStore, env: dict[str, str], want: str
) -> None:
    for var, val in env.items():
        monkeypatch.setenv(var, val)
    assert default_peer(store) == want


def test_stored_key_picks_its_provider(store: BotStore) -> None:
    store.set_setting("llm_provider", "openrouter")
    store.put_secret("LLM_API_KEY", "sk-stored")
    assert default_peer(store) == "openrouter"
    assert default_peer(store, {"xai"}) == "openrouter"
    assert default_peer(store, {"anthropic"}) == "anthropic"


def test_env_presence_only() -> None:
    assert provider_keys_in_env({"OPENAI_API_KEY": "sk-1"}) == {"openai"}


def test_setup_form_preselects_and_never_shows_key(
    monkeypatch: pytest.MonkeyPatch, store: BotStore
) -> None:
    html = model_form("", store=store)
    assert "<option value='anthropic' selected" in html.replace('"', "'")
    monkeypatch.setenv("XAI_API_KEY", "sk-secret-value-123")
    html = model_form("", store=store)
    assert "sk-secret-value-123" not in html
    assert "<option value='xai' selected" in html.replace('"', "'")


def test_recommended_anthropic_is_sonnet() -> None:
    assert recommended_model("anthropic") == "claude-sonnet-5-5"


@pytest.mark.parametrize("peer", REAL)
@pytest.mark.parametrize("blank", ["", "  ", None, "stub"])
def test_blank_model_falls_back(peer: str, blank: str | None) -> None:
    assert effective_model(peer, blank) == recommended_model(peer)
    assert effective_model(peer, blank) != "stub"


def test_typed_model_kept_and_stub_stays_stub() -> None:
    assert effective_model("anthropic", "claude-haiku-5-5") == "claude-haiku-5-5"
    assert effective_model("stub", "") == "stub"


@pytest.mark.parametrize("peer", REAL)
def test_resolve_on_fresh_store_never_sends_stub(store: BotStore, peer: str) -> None:
    assert store.get_setting("llm_model") == "stub"  # fresh DB seed
    values = resolve({"provider": peer, "model": "", "api_key": "k"}, store)
    assert values["model"] == recommended_model(peer)


def test_resolve_ignores_other_providers_saved_model(store: BotStore) -> None:
    store.set_setting("llm_provider", "openai")
    store.set_setting("llm_model", "gpt-4o")
    assert resolve({"provider": "anthropic"}, store)["model"] == "claude-sonnet-5-5"
    assert resolve({"provider": "openai"}, store)["model"] == "gpt-4o"


# Round 1: a saved key is only reused for the provider it was saved with.


def _saved(store: BotStore, peer: str = "openrouter", key: str = "sk-or-saved-1") -> None:
    store.set_setting("llm_provider", peer)
    store.set_setting("llm_preset", peer)
    store.put_secret("LLM_API_KEY", key)


def test_saved_key_not_reused_for_other_provider(store: BotStore) -> None:
    _saved(store)
    assert resolve({"provider": "anthropic", "api_key": ""}, store)["api_key"] == ""
    assert resolve({"provider": "openrouter", "api_key": ""}, store)["api_key"] == "sk-or-saved-1"
    assert resolve({"api_key": ""}, store)["api_key"] == "sk-or-saved-1"  # saved provider
    assert resolve({"provider": "anthropic", "api_key": "sk-typed"}, store)["api_key"] == "sk-typed"


def test_switched_provider_blank_key_asks_for_key(
    store: BotStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    import urllib.request

    from core.llm.check import test_model

    _saved(store)
    sent: list[object] = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: sent.append(a))
    msg = test_model(resolve({"provider": "anthropic", "api_key": ""}, store))
    assert msg == "Add your Claude (Anthropic) account key, then test again."
    assert sent == []  # nothing went to Anthropic


def test_saved_key_for(store: BotStore) -> None:
    from core.llm.providers import saved_key_for

    _saved(store, "xai", "sk-x")
    assert saved_key_for(store, "xai") == "sk-x"
    assert saved_key_for(store, "openai") == ""
    assert saved_key_for(store, "stub") == ""
    assert saved_key_for(None, "xai") == ""


def test_env_key_hint_only_for_selected_set_provider(
    monkeypatch: pytest.MonkeyPatch, store: BotStore
) -> None:
    text = "A key for Claude (Anthropic) is set on this computer"
    assert text not in model_form("", store=store)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-never-shown-9")
    html = model_form("", store=store)
    assert text in html
    assert "sk-ant-never-shown-9" not in html
    assert "data-env-key-hint=anthropic>" in html  # selected → visible
    monkeypatch.setenv("XAI_API_KEY", "sk-xai-never-shown-9")
    html = model_form("", store=store)
    assert "data-env-key-hint=xai hidden>" in html
    assert "sk-xai-never-shown-9" not in html
