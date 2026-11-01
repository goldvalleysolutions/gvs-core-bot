"""max_tokens: shared 1024 default, GVS_LLM_MAX_TOKENS override, validation, and a
warning when a reply stops at the length limit. Mocked HTTP only, no keys."""

from __future__ import annotations

import io
import json
import logging
import urllib.request
from typing import Any

import pytest

from core.llm import DEFAULT_MAX_TOKENS, Message, get_adapter
from core.llm.limits import ENV_VAR, resolve_max_tokens

ADAPTERS = ["anthropic", "openai_compat", "openrouter", "openai", "xai"]


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _fake(monkeypatch: pytest.MonkeyPatch, payload: dict[str, Any]) -> list[dict]:
    bodies: list[dict] = []

    def urlopen(request: urllib.request.Request, timeout: int) -> _Resp:
        bodies.append(json.loads(request.data))
        return _Resp(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return bodies


def _payload(name: str, cut: bool) -> dict[str, Any]:
    if name == "anthropic":
        return {
            "content": [{"type": "text", "text": "SECRET-PART"}],
            "stop_reason": "max_tokens" if cut else "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
    return {
        "choices": [
            {"message": {"content": "SECRET-PART"}, "finish_reason": "length" if cut else "stop"}
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }


def _send(monkeypatch: pytest.MonkeyPatch, name: str, cut: bool = False, **opts: Any):
    bodies = _fake(monkeypatch, _payload(name, cut))
    reply = get_adapter(name, api_key="k", **opts).chat([Message("user", "hi")], [], "m")
    return bodies[0], reply


def test_default_is_1024() -> None:
    assert DEFAULT_MAX_TOKENS == 1024


@pytest.mark.parametrize("name", ADAPTERS)
def test_request_uses_default(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    body, _ = _send(monkeypatch, name)
    assert body["max_tokens"] == 1024


@pytest.mark.parametrize("name", ADAPTERS)
def test_env_override(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(ENV_VAR, "2048")
    body, _ = _send(monkeypatch, name)
    assert body["max_tokens"] == 2048


@pytest.mark.parametrize("name", ADAPTERS)
@pytest.mark.parametrize("bad", ["0", "8193", "-5", "abc", "1.5"])
def test_bad_env_falls_back(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str, bad: str
) -> None:
    monkeypatch.setenv(ENV_VAR, bad)
    with caplog.at_level(logging.WARNING, logger="core.llm.limits"):
        body, _ = _send(monkeypatch, name)
    assert body["max_tokens"] == 1024
    assert ENV_VAR in caplog.text


def test_bounds_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert resolve_max_tokens(1) == 1
    assert resolve_max_tokens(8192) == 8192
    assert resolve_max_tokens(True) == 1024
    assert resolve_max_tokens("") == 1024


@pytest.mark.parametrize("name", ADAPTERS)
def test_length_stop_logs_warning_without_content(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    with caplog.at_level(logging.WARNING):
        _, reply = _send(monkeypatch, name, cut=True)
    assert reply.text == "SECRET-PART"  # user-visible text unchanged
    assert "max_tokens limit (1024)" in caplog.text
    assert "SECRET-PART" not in caplog.text


@pytest.mark.parametrize("name", ADAPTERS)
def test_normal_stop_does_not_warn(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    with caplog.at_level(logging.WARNING):
        _send(monkeypatch, name)
    assert "max_tokens limit" not in caplog.text
