"""Setup preselects the first provider with a key (Anthropic when none), and a blank
model on a real provider uses its recommended default, never 'stub'. Stub/fake LLM only."""

from __future__ import annotations

import pytest

from core.config.loader import PROVIDER_KEY_ENV
from tests.e2e.fake_providers import GOOD_KEY
from tests.e2e.test_setup_providers import _test, _to_model_step


@pytest.fixture(autouse=True)
def _no_env_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in PROVIDER_KEY_ENV.values():
        monkeypatch.delenv(var, raising=False)


def test_no_key_preselects_anthropic(page, server, project) -> None:
    _to_model_step(page, server.url)
    assert page.input_value("#provider") == "anthropic"
    assert page.input_value("#model") == "claude-sonnet-5-5"


def test_env_key_preselects_that_provider(page, server, project, monkeypatch) -> None:
    monkeypatch.setenv("XAI_API_KEY", "sk-env-never-shown-77")
    _to_model_step(page, server.url)
    assert page.input_value("#provider") == "xai"
    assert "sk-env-never-shown-77" not in page.content()


def test_blank_model_uses_recommended(page, server, fake, project) -> None:
    _to_model_step(page, server.url)
    page.select_option("#provider", "anthropic")
    page.fill("#api_key", GOOD_KEY)
    page.dispatch_event("#api_key", "change")
    page.fill("#model", "")
    assert "answered" in _test(page)
    assert fake.anthropic_bodies[-1]["model"] == "claude-sonnet-5-5"
    page.click("#save-model")
    page.wait_for_load_state()
    assert server.store.get_setting("llm_model") == "claude-sonnet-5-5"


def test_env_key_hint_follows_provider(page, server, project, monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-env-hint-55")
    _to_model_step(page, server.url)
    hint = page.locator("[data-env-key-hint=anthropic]")
    assert hint.is_visible()
    assert "set on this computer" in hint.inner_text()
    assert "sk-ant-env-hint-55" not in page.content()
    assert page.input_value("#api_key") == ""
    box = hint.bounding_box()
    width = page.evaluate("document.documentElement.clientWidth")
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= width  # fits (mobile 390px)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.select_option("#provider", "openai")
    assert hint.is_hidden()
    page.select_option("#provider", "anthropic")
    assert hint.is_visible()
