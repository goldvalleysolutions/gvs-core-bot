"""Setup, Model step, for every provider (provider HTTP faked in-process)."""

from __future__ import annotations

import pytest

from tests.e2e.conftest import ADMIN_PW
from tests.e2e.fake_providers import BAD_KEY, BAD_MODEL, GOOD_KEY, MODELS
from tests.e2e.helpers import model_options, wait_hint, wait_status

KEYED = ("openai", "anthropic", "xai")
WHO = {"openrouter": "OpenRouter", "openai": "OpenAI", "anthropic": "Claude", "xai": "xAI"}


def _to_model_step(page, base: str) -> None:
    page.goto(base + "/setup")
    page.fill("#email", "admin@example.com")
    page.fill("#password", ADMIN_PW)
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("text=Who can use this bot?")  # the access step (Anyone)
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("#provider")


def _save_enabled(page) -> bool:
    return not page.is_disabled("#save-model")


def _test(page) -> str:
    page.click("#test-model")
    return wait_status(page)


def test_stub_needs_no_key_and_saves(page, server, project) -> None:
    _to_model_step(page, server.url)
    page.select_option("#provider", "stub")
    assert page.is_hidden("#api-key-wrap")
    assert "answered" in _test(page)
    assert _save_enabled(page)
    page.click("#save-model")
    page.wait_for_load_state()
    assert server.store.get_setting("llm_provider") == "stub"


@pytest.mark.parametrize("peer", ["openrouter", *KEYED])
def test_provider_gate_errors_eye_and_list(page, server, fake, project, peer) -> None:
    _to_model_step(page, server.url)
    page.select_option("#provider", peer)
    if peer == "openrouter":
        # keyless public list, loaded automatically
        wait_hint(page, rf"Loaded {len(MODELS[peer])} models from OpenRouter")
    else:
        wait_hint(page, f"Add your {WHO[peer]}")
    assert not _save_enabled(page), "Save must stay locked until a test passes"

    # bad key: the list says so, and the test fails with a key error
    page.fill("#api_key", BAD_KEY)
    page.dispatch_event("#api_key", "change")
    if peer != "openrouter":
        assert "did not accept the key" in wait_hint(page, "Could not load")
    assert "did not accept" in _test(page)
    assert not _save_enabled(page)

    # good key: that provider's own list loads automatically
    page.fill("#api_key", GOOD_KEY)
    page.dispatch_event("#api_key", "change")
    wait_hint(page, rf"Loaded {len(MODELS[peer])} models from {WHO[peer]}")
    assert model_options(page)[: len(MODELS[peer])] == MODELS[peer] or set(MODELS[peer]) <= set(
        model_options(page)
    )

    # eye toggle shows exactly what was typed, then hides again
    page.click("[data-password-toggle=api_key]")
    assert page.get_attribute("#api_key", "type") == "text"
    assert page.input_value("#api_key") == GOOD_KEY
    page.click("[data-password-toggle=api_key]")
    assert page.get_attribute("#api_key", "type") == "password"

    # bad model: a model error, Save stays locked
    page.fill("#model", BAD_MODEL)
    assert "does not know the model" in _test(page)
    assert not _save_enabled(page)

    # good model: Save unlocks
    page.select_option("#model-pick", MODELS[peer][1])
    assert "answered" in _test(page)
    assert _save_enabled(page)

    # switching provider clears the typed key and locks Save again
    other = "openai" if peer != "openai" else "xai"
    page.select_option("#provider", other)
    assert page.input_value("#api_key") == ""
    assert not _save_enabled(page)
    wait_hint(page, f"Add your {WHO[other]}")
    assert fake.peers_called().count(other) == 0, "a key must never reach another provider"

    # back, test again, save
    page.select_option("#provider", peer)
    page.fill("#api_key", GOOD_KEY)
    page.dispatch_event("#api_key", "change")
    wait_hint(page, "Loaded")
    page.select_option("#model-pick", MODELS[peer][1])
    assert "answered" in _test(page)
    page.click("#save-model")
    page.wait_for_load_state()
    assert server.store.get_setting("llm_model") == MODELS[peer][1]
    assert server.store.get_secret("LLM_API_KEY") == GOOD_KEY
