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
