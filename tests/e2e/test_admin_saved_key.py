"""Admin, Model tab: a saved key belongs to one provider (fake providers, no network).

Switching to another provider drops the saved-key look and any revealed key, Test model
asks for that provider's key and sends nothing, and a blank model shows the
provider's recommended model in the refreshed list."""

from __future__ import annotations

from tests.e2e.fake_providers import GOOD_KEY
from tests.e2e.helpers import admin_login, wait_status

SAVED_HINT = "A key is saved."


def _saved_openai(server) -> None:
    store = server.store
    store.set_setting("llm_provider", "openai")
    store.set_setting("llm_preset", "openai")
    store.set_setting("llm_model", "gpt-4o-mini")
    store.put_secret("LLM_API_KEY", GOOD_KEY)
    store.set_setting("llm_key_provider", "openai")


def _key_hint(page) -> str:
    return (
        page.locator("#api_key").locator("xpath=ancestor::p[1]").locator("small.hint").inner_text()
    )


def test_switch_provider_blank_key_asks_and_sends_nothing(page, ready, fake, project) -> None:
    _saved_openai(ready)
    admin_login(page, ready.url)
    page.select_option("#provider", "anthropic")
    page.fill("#api_key", "")
    before = len(fake.calls)
    page.click("#test-model")
    assert "Add your Claude (Anthropic) account key" in wait_status(page)
    assert "anthropic" not in [p for p, _ in fake.calls[before:]]
    assert ("anthropic", "/v1/messages") not in fake.calls
    assert fake.anthropic_bodies == []


def test_saved_key_look_follows_provider_and_reveal_is_cleared(page, ready, fake, project) -> None:
    _saved_openai(ready)
    admin_login(page, ready.url)
    key = page.locator("#api_key")
    assert key.get_attribute("placeholder") == "******"
    assert SAVED_HINT in _key_hint(page)
    # reveal the saved key with the eye, then switch provider
    page.click("[data-password-toggle=api_key]")
    page.wait_for_function("() => document.getElementById('api_key').value !== ''")
    assert key.input_value() == GOOD_KEY
    page.select_option("#provider", "anthropic")
    assert key.input_value() == "", "a revealed key must not count as typed for another provider"
    assert key.get_attribute("type") == "password"
    assert (key.get_attribute("placeholder") or "") == ""
    assert key.get_attribute("data-reveal-url") is None
    assert SAVED_HINT not in _key_hint(page)
    # the eye on another provider reveals nothing
    page.click("[data-password-toggle=api_key]")
    page.wait_for_timeout(300)
    assert key.input_value() == ""
    page.click("[data-password-toggle=api_key]")
    # back to the provider the key was saved for: the saved look returns
    page.select_option("#provider", "openai")
    assert key.get_attribute("placeholder") == "******"
    assert SAVED_HINT in _key_hint(page)
    # the endpoint itself refuses another provider
    other = page.request.get(ready.url + "/admin/api-key?provider=anthropic").json()
    assert other == {"key": ""}


def test_blank_model_selects_recommended_in_live_list(page, ready, fake, project) -> None:
    admin_login(page, ready.url)
    page.select_option("#provider", "anthropic")
    page.fill("#model", "")
    page.fill("#api_key", GOOD_KEY)
    page.dispatch_event("#api_key", "change")
    page.wait_for_function("() => /Loaded/.test(document.getElementById('model-hint').textContent)")
    assert page.input_value("#model") == "claude-sonnet-5-5"
    assert page.input_value("#model-pick") == "claude-sonnet-5-5"
