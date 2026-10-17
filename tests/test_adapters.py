"""core/llm: one LLMAdapter interface, stub default, openai_compat presets (mocked HTTP),
anthropic placeholder and spend cap. No network, no keys: CI is stub-only."""

from __future__ import annotations

import io
import json
import urllib.request

import pytest

from core.llm import LLMAdapter, Message, Usage, adapter_names, get_adapter
from core.llm.anthropic import AnthropicAdapter
from core.llm.openai_compat import BASE_URLS, OpenAICompatAdapter
from core.llm.spend import DEFAULT_MONTHLY_CAP_USD, SpendCap


def test_stub_is_default_and_answers() -> None:
    adapter = get_adapter()
    assert adapter.name == "stub"
    assert adapter.chat([Message("user", "hi")], [], "stub").text == "(stub) You said: hi"
    assert adapter.list_models() == ["stub"]
    assert adapter.cost(Usage(100, 100)) == 0.0


@pytest.mark.parametrize("name", adapter_names())
def test_every_adapter_implements_the_interface(name: str) -> None:
    adapter = get_adapter(name)
    assert isinstance(adapter, LLMAdapter)
    assert adapter.name == name


def test_unknown_adapter_fails_clearly() -> None:
    with pytest.raises(ValueError, match="unknown LLM adapter 'gpt'; choose one of stub"):
        get_adapter("gpt")


@pytest.mark.parametrize("vendor", ["openrouter", "openai", "xai"])
def test_openai_compat_presets(vendor: str) -> None:
    assert OpenAICompatAdapter(base_url=vendor).base_url == BASE_URLS[vendor]


def test_openai_compat_custom_and_bad_base_url() -> None:
    assert OpenAICompatAdapter(base_url="http://llm.local/v1/").base_url == "http://llm.local/v1"
    with pytest.raises(ValueError, match="must be http"):
        OpenAICompatAdapter(base_url="file:///etc/passwd")


def test_openai_compat_needs_key_and_model() -> None:
    with pytest.raises(ValueError, match="needs an api_key and a model"):
        OpenAICompatAdapter().chat([Message("user", "hi")], [], "")


def test_openai_compat_request_is_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """No network in CI: urlopen is replaced and the request is inspected."""
    seen: dict[str, object] = {}

    class FakeResponse(io.BytesIO):
        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def fake_urlopen(request: urllib.request.Request, timeout: int) -> FakeResponse:
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        seen["body"] = json.loads(request.data)  # type: ignore[arg-type]
        payload = {
            "choices": [{"message": {"content": "pong"}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 1, "cost": 0.000001},
        }
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    adapter = OpenAICompatAdapter("openrouter", api_key="k", max_tokens=16)
    reply = adapter.chat([Message("user", "ping")], [], "m/x")
    assert reply.text == "pong"
    assert reply.usage == Usage(9, 1, 0.000001)
    assert adapter.cost(reply.usage) == 0.000001
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["auth"] == "Bearer k"
    assert seen["body"] == {
        "model": "m/x",
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "ping"}],
    }


def test_anthropic_needs_key_and_model() -> None:
    with pytest.raises(ValueError, match="needs an api_key and a model"):
        AnthropicAdapter().chat([Message("user", "hi")], [], "m")


def test_anthropic_request_is_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    class FakeResponse(io.BytesIO):
        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def fake_urlopen(request: urllib.request.Request, timeout: int) -> FakeResponse:
        seen["url"] = request.full_url
        seen["key"] = request.get_header("X-api-key") or request.headers.get("x-api-key")
        payload = {
            "content": [{"type": "text", "text": "bonjour"}],
            "usage": {"input_tokens": 3, "output_tokens": 1},
        }
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    adapter = AnthropicAdapter(api_key="k")
    reply = adapter.chat([Message("user", "ping")], [], "claude-sonnet-4-5")
    assert reply.text == "bonjour"
    assert adapter.list_models()
    assert adapter.cost(reply.usage) > 0


def test_spend_cap() -> None:
    cap = SpendCap()
    assert DEFAULT_MONTHLY_CAP_USD == 25.0
    assert cap.monthly_cap_usd == DEFAULT_MONTHLY_CAP_USD
    assert not cap.reached()
    cap.spent_usd = DEFAULT_MONTHLY_CAP_USD
    assert cap.reached()
