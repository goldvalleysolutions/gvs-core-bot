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
