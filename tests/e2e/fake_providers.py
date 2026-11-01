"""In-process fake for every model provider's HTTP API (no network, no keys, no cost).

The e2e server runs in this test process, so the fake replaces ``urllib.request.urlopen``
for the core's provider calls. Rules:

* a key starting with ``sk-good`` is accepted; any other key gets HTTP 401;
* the model ``bad-model`` gets HTTP 404 from chat endpoints;
* list endpoints return ``MODELS[peer]``; OpenRouter's list needs no key.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

GOOD_KEY = "sk-good-e2e-0001"
BAD_KEY = "sk-wrong-e2e-0002"
BAD_MODEL = "bad-model"
MODELS = {
    "openrouter": ["openai/gpt-4o-mini", "mock/alpha", "mock/beta"],
    "openai": ["gpt-4o-mini", "gpt-mock-1"],
    "anthropic": ["claude-mock-1", "claude-mock-2"],
    "xai": ["grok-mock-1", "grok-mock-2"],
}
HOSTS = {
    "openrouter.ai": "openrouter",
    "api.openai.com": "openai",
    "api.anthropic.com": "anthropic",
    "api.x.ai": "xai",
}
REPLY = "Mock provider reply."


class _Resp(io.BytesIO):
    status = 200

    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _error(url: str, code: int, body: dict[str, Any]) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url, code, "mock", Message(), io.BytesIO(json.dumps(body).encode())
    )


class FakeProviders:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []  # (peer, path); never the key
        # Optional scripted Anthropic /messages replies (tool_use, then end_turn, ...);
        # every /messages request body is kept for asserts (bodies hold no key).
        self.anthropic_script: list[dict[str, Any]] = []
        self.anthropic_bodies: list[dict[str, Any]] = []

    def urlopen(self, request: Any, timeout: float | None = None) -> _Resp:
        url = request.full_url if hasattr(request, "full_url") else str(request)
        host = url.split("/")[2]
        peer = HOSTS.get(host)
        if peer is None:
            raise urllib.error.URLError(f"e2e: unexpected host {host}")
        path = "/" + url.split("/", 3)[3]
        self.calls.append((peer, path.split("?")[0]))
        headers = {k.lower(): v for k, v in request.header_items()}
        key = headers.get("x-api-key") or headers.get("authorization", "").removeprefix("Bearer ")
        listing = path.split("?")[0].endswith("/models")
        if not (listing and peer == "openrouter" and not key) and not key.startswith("sk-good"):
            raise _error(url, 401, {"error": {"message": "invalid api key"}})
        if listing:
            return _Resp(json.dumps({"data": [{"id": m} for m in MODELS[peer]]}).encode())
        body = json.loads(request.data or b"{}")
        if body.get("model") == BAD_MODEL:
            raise _error(url, 404, {"error": {"message": "model not found"}})
        if peer == "anthropic":
            self.anthropic_bodies.append(body)
        if peer == "anthropic" and self.anthropic_script:
            out = self.anthropic_script.pop(0)
        elif peer == "anthropic":
            out = {"content": [{"type": "text", "text": REPLY}], "usage": {}}
        else:
            out = {"choices": [{"message": {"content": REPLY}}], "usage": {}}
        return _Resp(json.dumps(out).encode())

    def peers_called(self) -> list[str]:
        return [peer for peer, _ in self.calls]


def install(monkeypatch: Any) -> FakeProviders:
    fake = FakeProviders()
    monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
    return fake
