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


RETIRING_ID = "claude-sonnet-4-5"
RETIRING_LABEL = "claude-sonnet-4-5 (retires 2026-11-30)"


def _retiring_option(page) -> dict:
    page.wait_for_function(
        "id => !!document.querySelector(`#model-pick option[value='${id}']`)", arg=RETIRING_ID
    )
    return page.eval_on_selector(
        f"#model-pick option[value='{RETIRING_ID}']",
        "o => ({value: o.value, text: o.textContent,"
        " list: (document.querySelector("
        " `#model-options option[value='${o.value}']`) || {}).label})",
    )


def test_retiring_model_label_survives_provider_switch(page, server, fake, project) -> None:
    """No key, stub LLM: the retiring flag shows on first render and after bot.js reloads."""
    _to_model_step(page, server.url)
    page.select_option("#provider", "anthropic")
    wait_hint(page, "Add your Claude")
    first = _retiring_option(page)
    assert first == {"value": RETIRING_ID, "text": RETIRING_LABEL, "list": RETIRING_LABEL}

    page.select_option("#provider", "openai")
    wait_hint(page, "Add your OpenAI")
    assert RETIRING_ID not in model_options(page)
    page.select_option("#provider", "anthropic")
    wait_hint(page, "Add your Claude")
    again = _retiring_option(page)
    assert again == {"value": RETIRING_ID, "text": RETIRING_LABEL, "list": RETIRING_LABEL}
    assert fake.peers_called().count("anthropic") == 0, "no key: no provider call"


HINT = "This model retires on 2026-11-30. Consider claude-sonnet-5-5."


def _hint(page) -> dict:
    return page.eval_on_selector(
        "#model-retiring-hint",
        "n => ({text: n.textContent, visible: !n.hidden && n.offsetParent !== null,"
        " fits: n.scrollWidth <= n.clientWidth + 1})",
    )


def test_retiring_hint_shows_full_date(page, server, fake, project) -> None:
    """At 390px the closed select truncates the label; the hint carries the full date."""
    _to_model_step(page, server.url)
    page.select_option("#provider", "anthropic")
    wait_hint(page, "Add your Claude")
    page.select_option("#model-pick", RETIRING_ID)
    got = _hint(page)
    assert got["text"] == HINT and got["visible"], got
    page.locator("#model-retiring-hint").scroll_into_view_if_needed()
    page.screenshot(path=f"tests/e2e/artifacts/retiring-hint-{project}.png")

    page.select_option("#model-pick", "claude-sonnet-5-5")
    assert not _hint(page)["visible"]
    page.fill("#model", RETIRING_ID)
    assert _hint(page)["visible"], "typed id shows the hint"

    page.select_option("#model-pick", RETIRING_ID)
    page.select_option("#provider", "openai")
    wait_hint(page, "Add your OpenAI")
    assert not _hint(page)["visible"]
    page.select_option("#provider", "anthropic")
    wait_hint(page, "Add your Claude")
    page.select_option("#model-pick", RETIRING_ID)
    got = _hint(page)
    assert got["text"] == HINT and got["visible"], got
    assert fake.peers_called().count("anthropic") == 0
