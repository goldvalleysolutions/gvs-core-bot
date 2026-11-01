"""Chat paths (run_turn, follow_up): the model and key actually handed to the adapter.

A blank or 'stub' model on a real provider goes out as its recommended model, and a key
saved for one provider is never passed when another provider is the saved one."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from core.llm.base import Reply, Usage
from core.loop import agent
from core.store.db import BotStore

OR_KEY = "sk-or-saved-for-openrouter"
ANT_KEY = "sk-ant-saved-for-anthropic"


class _Fake:
    def __init__(self, seen: list[dict[str, Any]], name: str, options: dict[str, Any]) -> None:
        self.seen, self.adapter, self.options = seen, name, options

    def chat(self, messages: list, tools: list, model: str) -> Reply:
        self.seen.append(
            {"adapter": self.adapter, "key": self.options.get("api_key"), "model": model}
        )
        return Reply(text="ok", tool_calls=[], usage=Usage(1, 1))

    def cost(self, usage: Usage) -> float:
        return 0.0


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(agent, "get_adapter", lambda name, **o: _Fake(calls, name, o))
    return calls


@pytest.fixture
def store(tmp_path: Path) -> BotStore:
    return BotStore(tmp_path)


def _setup(store: BotStore, model: str, key: str, key_for: str) -> None:
    store.set_setting("llm_provider", "anthropic")
    store.set_setting("llm_preset", "anthropic")
    store.set_setting("llm_model", model)
    store.put_secret("LLM_API_KEY", key)
    store.set_setting("llm_key_provider", key_for)


def _turn(store: BotStore) -> None:
    agent.run_turn(store, "hi", "u1", [])


def _follow_up(store: BotStore) -> None:
    owner = "admin:admin"
    conv = store.create_conversation(owner, "t")
    aid = store.add_approval(
        "notes", {}, "admin", summary="add a note", owner=owner, conversation_id=conv
    )
    assert store.decide_approval(aid, "approved", "admin", result="done")
    agent.follow_up(store, aid)


PATHS = [_turn, _follow_up]


@pytest.mark.parametrize("path", PATHS, ids=["run_turn", "follow_up"])
@pytest.mark.parametrize("model", ["", "stub"])
def test_blank_or_stub_model_sent_as_recommended(seen, store, path, model) -> None:
    _setup(store, model, ANT_KEY, "anthropic")
    path(store)
    assert seen, "the adapter was called"
    assert seen[-1] == {"adapter": "anthropic", "key": ANT_KEY, "model": "claude-sonnet-5-5"}


@pytest.mark.parametrize("path", PATHS, ids=["run_turn", "follow_up"])
def test_openrouter_key_never_passed_to_anthropic(seen, store, path) -> None:
    _setup(store, "claude-haiku-5-5", OR_KEY, "openrouter")
    path(store)
    assert seen and all(c["key"] != OR_KEY for c in seen)
    assert seen[-1]["key"] == "" and seen[-1]["model"] == "claude-haiku-5-5"


def test_admin_shows_effective_model(tmp_path: Path) -> None:
    from tests.conftest import SAMPLE_BOT, admin_login, app_client, complete_setup

    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    store.set_setting("llm_provider", "anthropic")
    store.set_setting("llm_model", "stub")
    admin_login(client)
    page = client.get("/admin").text
    assert "id=model name=model type=text list=model-options value='claude-sonnet-5-5'" in page


def test_saving_a_key_records_its_provider(store: BotStore) -> None:
    from core.llm.providers import saved_key_for
    from core.setup.llm_step import save_model

    save_model(store, {"provider": "xai", "model": "grok-mock-1", "api_key": "sk-x-1"})
    assert store.get_setting("llm_key_provider") == "xai"
    assert saved_key_for(store, "xai") == "sk-x-1" and saved_key_for(store, "anthropic") == ""


# Round 3: upgraded bots (no llm_key_provider) keep their key bound to its provider.


def _old_style(tmp_path: Path) -> None:
    """A pre-upgrade store: anthropic provider + key, no recorded key provider."""
    old = BotStore(tmp_path)
    old.set_setting("llm_provider", "anthropic")
    old.set_setting("llm_preset", "anthropic")
    old.set_setting("llm_model", "claude-haiku-5-5")
    old.put_secret("LLM_API_KEY", ANT_KEY)
    old.cx.execute("DELETE FROM settings WHERE key='llm_key_provider'")
    old.cx.commit()


def test_upgrade_backfill_at_startup(tmp_path: Path) -> None:
    _old_style(tmp_path)
    store = BotStore(tmp_path)  # restart = upgrade
    assert store.get_setting("llm_key_provider") == "anthropic"


def test_upgrade_switch_to_stub_and_back_keeps_key(tmp_path: Path) -> None:
    from core.llm.check import resolve
    from core.setup.llm_step import save_model

    _old_style(tmp_path)
    store = BotStore(tmp_path)
    save_model(store, {"provider": "stub", "model": "stub", "api_key": ""})
    assert resolve({"provider": "anthropic", "api_key": ""}, store)["api_key"] == ANT_KEY


def test_save_model_backfills_before_overwrite(tmp_path: Path) -> None:
    from core.llm.providers import saved_key_for
    from core.setup.llm_step import save_model

    store = BotStore(tmp_path)
    _setup(store, "claude-haiku-5-5", ANT_KEY, "anthropic")
    store.cx.execute("DELETE FROM settings WHERE key='llm_key_provider'")
    store.cx.commit()
    save_model(store, {"provider": "stub", "model": "stub", "api_key": ""})
    assert saved_key_for(store, "anthropic") == ANT_KEY


@pytest.mark.parametrize("stored", ["", "stub"])
def test_unchanged_resave_needs_no_retest(tmp_path: Path, stored: str) -> None:
    from core.llm.check import save_allowed

    store = BotStore(tmp_path)
    _setup(store, stored, ANT_KEY, "anthropic")
    form = {"provider": "anthropic", "model": "", "api_key": ""}
    assert save_allowed(store, form, keep_saved=True)
    assert not save_allowed(store, {**form, "model": "claude-opus-5-5"}, keep_saved=True)
