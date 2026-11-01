"""Anthropic tool use end to end (fake api.anthropic.com): tool_use, then end_turn."""

from __future__ import annotations

from tests.e2e.fake_providers import GOOD_KEY
from tests.e2e.helpers import send

ANSWER = "It is 12:00 UTC by the clock tool."


def test_anthropic_tool_use_round_trip(page, ready, fake, project) -> None:
    store = ready.store
    store.set_setting("llm_provider", "anthropic")
    store.set_setting("llm_model", "claude-mock-1")
    store.put_secret("LLM_API_KEY", GOOD_KEY)
    fake.anthropic_script[:] = [
        {
            "stop_reason": "tool_use",
            "content": [
                {"type": "text", "text": "Checking the clock."},
                {"type": "tool_use", "id": "toolu_e2e_1", "name": "clock__now", "input": {}},
            ],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
        {
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": ANSWER}],
            "usage": {"input_tokens": 20, "output_tokens": 8},
        },
    ]
    page.goto(ready.url + "/")
    send(page, "What time is it? Use your tool.")
    bot = page.locator(".chat-log li.msg.bot:not(.thinking)").last
    assert ANSWER in bot.inner_text()
    page.wait_for_selector("text=Show steps (1)")

    first, second = fake.anthropic_bodies[-2:]
    assert "clock__now" in [t["name"] for t in first["tools"]]
    assistant, result = second["messages"][-2], second["messages"][-1]
    assert [b["id"] for b in assistant["content"] if b["type"] == "tool_use"] == ["toolu_e2e_1"]
    tr = [b for b in result["content"] if b["type"] == "tool_result"]
    assert result["role"] == "user" and len(tr) == 1
    assert tr[0]["tool_use_id"] == "toolu_e2e_1"
    assert tr[0]["content"]
