"""Setup model test and self-test: friendly errors, never a 500, never the key. All mocked."""

from __future__ import annotations

import io
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.llm.check import make_token
from core.llm.providers import normalize
from tests.conftest import SAMPLE_BOT, html_post, make_settings

SECRET = "sk-test-SECRET-do-not-echo-123"  # fake; never sent anywhere (urlopen is mocked)

# (provider, preset, model, host fragment)
PROVIDERS = [
    ("openai_compat", "openrouter", "openai/gpt-4o-mini", "openrouter.ai"),
    ("openai_compat", "openai", "gpt-4o-mini", "api.openai.com"),
    ("openai_compat", "xai", "grok-2", "api.x.ai"),
    ("anthropic", "openrouter", "claude-sonnet-5-5", "api.anthropic.com"),
]
IDS = ["openrouter", "openai", "xai", "anthropic"]


class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def ok_body(url: str) -> bytes:
    if "anthropic" in url:
        return json.dumps({"content": [{"type": "text", "text": "OK"}], "usage": {}}).encode()
    return json.dumps({"choices": [{"message": {"content": "OK"}}], "usage": {}}).encode()


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Default: any real urlopen call fails the test."""
    calls: list[Any] = []

    def refuse(request: Any, timeout: int | None = None) -> Any:
        calls.append(request)
        raise AssertionError(f"unexpected network call to {request.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    return calls


def mock_net(monkeypatch: pytest.MonkeyPatch, mode: str, seen: list[Any] | None = None) -> None:
    def fake(request: urllib.request.Request, timeout: int | None = None) -> FakeResponse:
        if seen is not None:
            seen.append(request)
        url = request.full_url
        if mode == "ok":
            return FakeResponse(ok_body(url))
        if mode in {"401", "403", "404", "500"}:
            raise urllib.error.HTTPError(url, int(mode), "err", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]
        if mode == "connect":
            raise urllib.error.URLError(ConnectionRefusedError("refused"))
        if mode == "timeout":
            raise TimeoutError("timed out")
        if mode == "weird":
            raise RuntimeError(f"boom with {SECRET}")
        raise AssertionError(mode)

    monkeypatch.setattr(urllib.request, "urlopen", fake)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    data = tmp_path / "data"
    data.mkdir()
    c = TestClient(create_app(make_settings(SAMPLE_BOT, data)), follow_redirects=False)
    c.get("/setup")
    html_post(
        c, "/setup", {"step": "bot_admin", "password": "abcdefghijkl", "email": "a@example.com"}
    )
    html_post(c, "/setup", {"step": "access", "access_policy": "anyone"})
    return c


def test_model(c: TestClient, provider: str, preset: str, model: str, key: str = "") -> Any:
    return html_post(
        c,
        "/setup",
        {
            "step": "model",
            "action": "test",
            "provider": provider,
            "preset": preset,
            "model": model,
            "api_key": key,
            "spend_cap": "25",
        },
    )


test_model.__test__ = False  # type: ignore[attr-defined]


def outside_key_field(text: str) -> str:
    """Page text minus the one allowed place: the no-JS key input's own value."""
    return text.replace(f"name=api_key type=password value='{SECRET}'", "")


def assert_friendly(resp: Any, *needles: str) -> None:
    assert resp.status_code in (200, 400), resp.status_code
    assert "toast error" in resp.text
    assert SECRET not in outside_key_field(resp.text)
    for needle in needles:
        assert needle in resp.text


# --- OpenRouter: the four required cases -------------------------------------------------


def test_openrouter_with_key_succeeds(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []
    mock_net(monkeypatch, "ok", seen)
    resp = test_model(client, "openai_compat", "openrouter", "openai/gpt-4o-mini", SECRET)
    assert resp.status_code == 200
    assert "toast ok" in resp.text and "The model answered" in resp.text
    assert SECRET not in outside_key_field(resp.text)
    # Built from the SUBMITTED key and model, not saved settings.
    assert seen[0].full_url == "https://openrouter.ai/api/v1/chat/completions"
    assert seen[0].get_header("Authorization") == f"Bearer {SECRET}"
    assert json.loads(seen[0].data)["model"] == "openai/gpt-4o-mini"
    # Test does not save or advance.
    assert client.app.state.store.get_setting("setup_step") == "model"


def test_openrouter_missing_key_is_friendly(client: TestClient, no_network: list[Any]) -> None:
    resp = test_model(client, "openai_compat", "openrouter", "openai/gpt-4o-mini")
    assert_friendly(resp, "Add your OpenRouter account key")
    assert no_network == []


@pytest.mark.parametrize("code", ["401", "403"])
def test_openrouter_bad_key_is_friendly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    mock_net(monkeypatch, code)
    resp = test_model(client, "openai_compat", "openrouter", "openai/gpt-4o-mini", SECRET)
    assert_friendly(resp, "did not accept that account key", f"HTTP {code}")


@pytest.mark.parametrize("mode", ["connect", "timeout"])
def test_openrouter_network_error_is_friendly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    mock_net(monkeypatch, mode)
    resp = test_model(client, "openai_compat", "openrouter", "openai/gpt-4o-mini", SECRET)
    assert_friendly(resp, "Could not reach OpenRouter")


def test_openrouter_unknown_model_is_friendly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock_net(monkeypatch, "404")
    resp = test_model(client, "openai_compat", "openrouter", "nope/not-a-model", SECRET)
    assert_friendly(resp, "does not know the model", "nope/not-a-model")


def test_unexpected_error_is_friendly_and_scrubbed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    mock_net(monkeypatch, "weird")
    with caplog.at_level(logging.DEBUG):
        resp = test_model(client, "openai_compat", "openrouter", "m/x", SECRET)
    assert_friendly(resp, "Model test failed")
    assert SECRET not in caplog.text


# --- OpenAI, xAI, Anthropic: same path ---------------------------------------------------


@pytest.mark.parametrize(("provider", "preset", "model", "host"), PROVIDERS, ids=IDS)
def test_each_provider_missing_key(
    client: TestClient, no_network: list[Any], provider: str, preset: str, model: str, host: str
) -> None:
    resp = test_model(client, provider, preset, model)
    assert_friendly(resp, "account key")
    assert no_network == []


@pytest.mark.parametrize(("provider", "preset", "model", "host"), PROVIDERS, ids=IDS)
def test_each_provider_bad_key(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    preset: str,
    model: str,
    host: str,
) -> None:
    seen: list[Any] = []
    mock_net(monkeypatch, "401", seen)
    resp = test_model(client, provider, preset, model, SECRET)
    assert_friendly(resp, "did not accept that account key")
    assert host in seen[0].full_url


@pytest.mark.parametrize(("provider", "preset", "model", "host"), PROVIDERS, ids=IDS)
def test_each_provider_ok(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    preset: str,
    model: str,
    host: str,
) -> None:
    seen: list[Any] = []
    mock_net(monkeypatch, "ok", seen)
    resp = test_model(client, provider, preset, model, SECRET)
    assert resp.status_code == 200 and "toast ok" in resp.text
    assert host in seen[0].full_url


# --- Self-test: saved values, the original 500 -------------------------------------------


def _save_model(c: TestClient, provider: str, preset: str, model: str, key: str = "") -> None:
    store = c.app.state.store
    token = make_token(store, normalize(provider, preset), model.strip(), key)
    html_post(
        c,
        "/setup",
        {
            "step": "model",
            "provider": provider,
            "preset": preset,
            "model": model,
            "api_key": key,
            "model_token": token,
        },
    )
    if c.app.state.store.get_setting("setup_step") == "connectors":
        html_post(c, "/setup", {"step": "connectors"})
    page = c.get("/setup")
    if "value=wizard" in page.text:
        html_post(c, "/setup", {"step": "wizard"})


def test_self_test_missing_key_was_500_now_friendly(client: TestClient) -> None:
    _save_model(client, "openai_compat", "openrouter", "openai/gpt-4o-mini")
    resp = html_post(client, "/setup", {"step": "self_test"})
    assert_friendly(resp, "Self-test failed", "Add your OpenRouter account key")
    assert resp.status_code == 400
    assert client.get("/health").json()["setup_complete"] is False


def test_self_test_uses_saved_key_and_preset(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _save_model(client, "openai_compat", "xai", "grok-2", SECRET)
    seen: list[Any] = []
    mock_net(monkeypatch, "ok", seen)
    resp = html_post(client, "/setup", {"step": "self_test"})
    assert resp.status_code == 303
    assert seen[0].full_url.startswith("https://api.x.ai/")
    assert seen[0].get_header("Authorization") == f"Bearer {SECRET}"
    assert client.get("/health").json()["setup_complete"] is True


def test_self_test_bad_key_friendly_and_back(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _save_model(client, "anthropic", "", "claude-sonnet-5-5", SECRET)
    mock_net(monkeypatch, "401")
    resp = html_post(client, "/setup", {"step": "self_test"})
    assert_friendly(resp, "did not accept that account key")
    html_post(client, "/setup", {"step": "self_test", "action": "back"})
    assert client.app.state.store.get_setting("setup_step") == "model"


def test_test_falls_back_to_saved_key(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    store = client.app.state.store
    store.set_setting("llm_provider", "openai")  # a saved key is reused only for its provider
    store.put_secret("LLM_API_KEY", SECRET)
    seen: list[Any] = []
    mock_net(monkeypatch, "ok", seen)
    resp = test_model(client, "openai_compat", "openai", "gpt-4o")
    assert "toast ok" in resp.text
    assert seen[0].get_header("Authorization") == f"Bearer {SECRET}"


# --- Bug 2: typed model id + optional OpenRouter list --------------------------------------


def test_model_is_typed_input_with_suggestions(client: TestClient) -> None:
    page = client.get("/setup").text
    assert "<input id=model name=model type=text list=model-options" in page
    assert "<datalist id=model-options>" in page
    assert "Load models" not in page and "id=load-models" not in page
    assert "data-models-url='/setup/models'" in page


def test_typed_model_id_is_saved(client: TestClient) -> None:
    _save_model(client, "openai_compat", "openrouter", "  meta-llama/llama-3.3-70b-instruct ")
    store = client.app.state.store
    assert store.get_setting("llm_model") == "meta-llama/llama-3.3-70b-instruct"


# --- Retiring-model flag in the picker -----------------------------------------------------


def test_retiring_model_flag_in_picker_value_stays_plain() -> None:
    from core.llm.retiring import RETIRING_MODELS, model_label
    from core.setup.catalog import model_fields

    assert RETIRING_MODELS["claude-sonnet-4-5"] == "2026-11-30"
    assert model_label("claude-sonnet-4-5") == "claude-sonnet-4-5 (retires 2026-11-30)"
    assert model_label("claude-sonnet-5-5") == "claude-sonnet-5-5"
    html = model_fields("anthropic", model="claude-sonnet-5-5")
    flagged = "<option value='claude-sonnet-4-5'>claude-sonnet-4-5 (retires 2026-11-30)</option>"
    assert flagged in html
    assert "<option value='claude-sonnet-5-5' selected>claude-sonnet-5-5</option>" in html
    assert "id=model-retiring>" in html and '"claude-sonnet-4-5":"2026-11-30"' in html
    assert "value='claude-sonnet-4-5 (retires" not in html


def test_saving_retiring_model_stores_plain_id(client: TestClient) -> None:
    _save_model(client, "anthropic", "", "claude-sonnet-4-5", SECRET)
    store = client.app.state.store
    assert store.get_setting("llm_model") == "claude-sonnet-4-5"
    assert "retires" not in store.get_setting("llm_model")
