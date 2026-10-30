"""Opt-in live smoke: ONE cheap OpenRouter chat through the real UI.

Excluded by default. Run with ``GVS_E2E_LIVE=1`` and ``OPENROUTER_API_KEY`` in the
environment (``pytest tests/e2e -m live``). The key goes straight into the encrypted store;
it is never typed into the page, printed, logged or put in an assertion message.
"""

from __future__ import annotations

import os

import pytest

from core.setup.llm_step import save_model
from tests.e2e.conftest import live_enabled
from tests.e2e.helpers import send

LIVE_MODEL = "openai/gpt-4o-mini"

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not live_enabled(), reason="live smoke is opt-in: set GVS_E2E_LIVE=1"),
]


def test_one_cheap_openrouter_chat(page, ready, project) -> None:
    if project != "desktop":
        pytest.skip("one paid request per run: desktop only")
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        pytest.skip("OPENROUTER_API_KEY not set")
    save_model(ready.store, {"provider": "openrouter", "model": LIVE_MODEL, "api_key": key})
    page.goto(ready.url + "/")
    send(page, "Reply with the single word: pong")
    reply = page.locator(".chat-log li.msg.bot:not(.thinking) .bubble").last
    text = reply.inner_text()
    is_error = "error" in (reply.locator("xpath=..").get_attribute("class") or "")
    leaked = key in page.content()
    del key
    assert not leaked
    assert not is_error, "the live model call failed"
    assert "(stub)" not in text and text.strip()
