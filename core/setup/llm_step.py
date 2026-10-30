"""Setup model step: the form (typed model id + Test model) and ``/setup/models``."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from core.auth.users import current_actor, require
from core.llm.check import openrouter_models
from core.setup.catalog import model_fields
from core.setup.middleware import SETUP_PATH

router = APIRouter()


def model_form(token: str, values: dict[str, str] | None = None, note: str = "") -> str:
    """The model step form. ``values`` re-fills it after Test model (never the key)."""
    v = values or {}
    fields = model_fields(
        v.get("provider") or "stub",
        v.get("preset") or "openrouter",
        v.get("model") or "stub",
        v.get("spend_cap") or "25",
    )
    return (
        f"<form method=post>{token}<input type=hidden name=step value=model>{note}"
        + fields
        + "<p><button>Save and continue</button> "
        + "<button type=submit name=action value=test class=secondary>Test model</button></p>"
        + "</form>"
    )


@router.get(SETUP_PATH + "/models")
def setup_models(request: Request) -> Response:
    """OpenRouter's public model ids for the datalist. Setup or bot admin only; no key used."""
    state = request.app.state
    if state.is_configured() and not require(current_actor(request), "bot_admin"):
        return JSONResponse({"models": []}, status_code=403)
    return JSONResponse({"models": openrouter_models()})
