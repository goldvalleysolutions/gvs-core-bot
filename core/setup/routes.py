"""``/setup`` page (placeholder).

Lists the steps this box needs; forms are not in this build yet.
"""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.sdk.wizard import BASE_STEPS as CORE_STEP_NAMES
from core.setup.middleware import SETUP_PATH
from core.ui.theme import FOOTER_TEXT

router = APIRouter()

BASE_STEPS: tuple[str, ...] = (
    "Create the box-admin login",
    "Pick the LLM provider and model (stub needs no key)",
    "Enter the LLM API key (stored encrypted in /data, write-only)",
)
SELF_TEST_STEP = "Run the self-test"


def setup_steps(manifest: dict[str, Any] | None) -> list[str]:
    """The steps for this box: base steps, one per declared connector, then box steps."""
    steps = list(BASE_STEPS)
    for name, conn in (manifest or {}).get("connectors", {}).items():
        secrets = ", ".join(conn["secrets"]) or "no secrets"
        steps.append(f"Tool credentials for {name}: {secrets}")
    box_steps = [s for s in (manifest or {}).get("wizard", []) if s not in CORE_STEP_NAMES]
    steps += [f"Box step: {s}" for s in box_steps]
    steps.append(SELF_TEST_STEP)
    return steps


@router.get(SETUP_PATH, response_class=HTMLResponse)
def setup_page(request: Request) -> Response:
    state = request.app.state
    if state.is_configured():
        return RedirectResponse("/", status_code=303)
    manifest = state.manifest()
    title = html.escape(manifest["name"] if manifest else "gvs-box-base")
    items = "".join(f"<li>{html.escape(s)}</li>" for s in setup_steps(manifest))
    return HTMLResponse(
        f"<!doctype html><title>Set up {title}</title><h1>Set up {title}</h1>"
        f"<ol>{items}</ol>"
        "<p>Setup forms are not in this build yet; this page lists the steps.</p>"
        "<p>Root (<code>root-gvs</code>) is GVS-only key-pair login; there is no root password.</p>"
        f"<footer>{html.escape(FOOTER_TEXT)}</footer>"
    )
