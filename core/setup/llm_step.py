"""Model step: the form, the gated Save, ``/setup/test-model`` and ``/setup/models``.

Test model (JS) posts the provider, model and key with ``fetch`` and gets back a
short-lived HMAC token; the key stays in the browser field and is never echoed back.
Without JS the same button posts the form and the page re-renders with the key in the
password field (same response only) plus the token. Save is rejected server-side
unless the token matches the submitted provider + model + key (stub needs none).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from core.auth import csrf
from core.config.loader import provider_keys_in_env
from core.llm.check import make_token, resolve, save_allowed, test_model
from core.llm.models import list_models
from core.llm.providers import (
    KEY_PEER_SETTING,
    backfill_key_peer,
    default_peer,
    normalize,
    saved_key_for,
)
from core.setup.catalog import model_buttons, model_fields
from core.setup.middleware import SETUP_PATH
from core.ui.html import toast

router = APIRouter()
SETUP_TEST_URL = SETUP_PATH + "/test-model"
SETUP_MODELS_URL = SETUP_PATH + "/models"


def model_form(
    token: str,
    values: dict[str, str] | None = None,
    note: str = "",
    *,
    key_value: str = "",
    model_token: str = "",
    store: object = None,
) -> str:
    """The setup model step. ``values`` re-fill it after a no-JS Test model."""
    v = values or {}
    provider = v.get("provider") or default_peer(store)
    enabled = provider == "stub" or bool(model_token)
    fields = model_fields(
        provider,
        v.get("preset") or "",
        v.get("model") or "",
        v.get("spend_cap") or "25",
        key_value=key_value,
        token=model_token,
        models_url=SETUP_MODELS_URL,
        env_peers=provider_keys_in_env(),
    )
    return (
        f"<form method=post>{token}<input type=hidden name=step value=model>{note}"
        + fields
        + model_buttons("Save and continue", enabled=enabled, test_url=SETUP_TEST_URL)
        + "</form>"
    )


def run_test(store: object, form: dict[str, str]) -> dict[str, object]:
    """Test the submitted combo. Returns ``{ok, message, token}``; never the key."""
    values = resolve(form, store)
    problem = test_model(values)
    if problem:
        return {"ok": False, "message": problem, "token": ""}
    token = make_token(store, values["provider"], values["model"], values["api_key"])
    return {"ok": True, "message": "The model answered. You can save now.", "token": token}


GATE_MESSAGE = "Test the model first. Save unlocks when it answers with these settings."


def save_model(store: object, form: dict[str, str]) -> None:
    """Save the peer id (and the matching legacy preset) plus model, cap and key."""
    values = resolve(form, store)
    backfill_key_peer(store)  # before llm_provider is overwritten
    store.set_setting("llm_provider", values["provider"])
    store.set_setting("llm_preset", values["provider"])
    store.set_setting("llm_model", values["model"])
    if form.get("spend_cap"):
        store.set_setting("spend_cap", form["spend_cap"])
    if (form.get("api_key") or "").strip():
        store.put_secret("LLM_API_KEY", form["api_key"].strip())
        store.set_setting(KEY_PEER_SETTING, values["provider"])


def setup_model_post(store: object, form: dict[str, str], token_field: str) -> str | None:
    """Handle the setup model POST. Returns form HTML to re-show, or ``None`` when saved."""
    values = {**form, "provider": resolve(form, store)["provider"]}
    values["model"] = (form.get("model") or "").strip()
    key = (form.get("api_key") or "").strip()
    if form.get("action") == "test":
        result = run_test(store, form)
        note = toast(str(result["message"]), kind="ok" if result["ok"] else "error")
        tok = str(result["token"])
        return model_form(token_field, values, note, key_value=key, model_token=tok)
    if not save_allowed(store, form, keep_saved=False):
        return model_form(token_field, values, toast(GATE_MESSAGE), key_value=key)
    save_model(store, form)
    return None


async def _json_form(request: Request) -> dict[str, str]:
    from urllib.parse import parse_qs

    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


async def test_json(request: Request) -> Response:
    form = await _json_form(request)
    if not csrf.valid(request, form):
        return JSONResponse({"ok": False, "message": "Reload the page and try again."}, 403)
    return JSONResponse(run_test(request.app.state.store, form))


@router.post(SETUP_TEST_URL)
async def setup_test_model(request: Request) -> Response:
    if request.app.state.is_configured():
        return JSONResponse({"ok": False, "message": "Setup is finished."}, status_code=403)
    return await test_json(request)


async def models_json(request: Request, *, saved_key_ok: bool) -> Response:
    """POST provider (+ optional typed key) → that provider's model list (free listing).

    A saved key is used only for the provider it was saved for (``saved_key_ok`` is the
    signed-in bot admin), so a key is never sent to another vendor.
    """
    form = await _json_form(request)
    if not csrf.valid(request, form):
        return JSONResponse({"models": [], "message": "Reload the page and try again."}, 403)
    store = request.app.state.store
    peer = normalize(form.get("provider"))
    key = (form.get("api_key") or "").strip()
    if not key and saved_key_ok:
        key = saved_key_for(store, peer)
    resp = JSONResponse(list_models(peer, key))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.post(SETUP_MODELS_URL)
async def setup_models(request: Request) -> Response:
    if request.app.state.is_configured():
        return JSONResponse({"models": [], "message": "Setup is finished."}, status_code=403)
    return await models_json(request, saved_key_ok=False)
