"""First-boot ``/setup``: box admin, LLM, tool credentials, wizard, self-test."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.auth import csrf
from core.llm import get_adapter
from core.sdk.wizard import BASE_STEPS as CORE_STEP_NAMES
from core.setup.middleware import SETUP_PATH
from core.ui.html import esc, page

router = APIRouter()

BASE_STEPS: tuple[str, ...] = (
    "Create the box-admin login",
    "Pick the LLM provider and model (stub needs no key)",
    "Enter the LLM API key (stored encrypted in /data, write-only)",
)
SELF_TEST_STEP = "Run the self-test"
STEPS = ("box_admin", "model", "connectors", "wizard", "self_test")
REJECTED = page("Rejected", "<h1>Rejected</h1>", status=403)


def setup_steps(manifest: dict[str, Any] | None) -> list[str]:
    steps = list(BASE_STEPS)
    for name, conn in (manifest or {}).get("connectors", {}).items():
        secrets = ", ".join(conn["secrets"]) or "no secrets"
        steps.append(f"Tool credentials for {name}: {secrets}")
    box_steps = [s for s in (manifest or {}).get("wizard", []) if s not in CORE_STEP_NAMES]
    steps += [f"Box step: {s}" for s in box_steps]
    steps.append(SELF_TEST_STEP)
    return steps


async def _form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _current(store: Any) -> str:
    return store.get_setting("setup_step") or "box_admin"


def _advance(store: Any, nxt: str) -> None:
    store.set_setting("setup_step", nxt)


def _title(manifest: dict[str, Any] | None) -> str:
    return manifest["name"] if manifest else "gvs-box-base"


def _shell(
    request: Request,
    title: str,
    steps: list[str],
    form_html: str,
    flash: str = "",
    status: int = 200,
) -> HTMLResponse:
    items = "".join(f"<li>{esc(s)}</li>" for s in steps)
    note = f"<p><strong>{esc(flash)}</strong></p>" if flash else ""
    return page(
        f"Set up {title}",
        f"<h1>Set up {esc(title)}</h1>{note}<ol>{items}</ol>{form_html}",
        status=status,
        csrf=csrf.token(request),
    )


def _has_admin(store: Any) -> bool:
    row = store.cx.execute("SELECT 1 FROM users WHERE role='box_admin' LIMIT 1").fetchone()
    return row is not None


@router.get(SETUP_PATH, response_class=HTMLResponse)
def setup_page(request: Request) -> Response:
    state = request.app.state
    if state.is_configured():
        return RedirectResponse("/", status_code=303)
    manifest = state.manifest()
    title = _title(manifest)
    store = state.store
    step = _current(store)
    steps = setup_steps(manifest)
    token = csrf.field(request)
    if step == "wizard" and not (state.loaded.get("wizard") or []):
        _advance(store, "self_test")
        return RedirectResponse(SETUP_PATH, status_code=303)
    if step == "box_admin":
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=box_admin>"
            "<p>Username <input name=username required></p>"
            "<p>Password <input type=password name=password required minlength=8></p>"
            "<p>Email <input type=email name=email required></p>"
            "<p><button>Save and continue</button></p></form>"
        )
    elif step == "model":
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=model>"
            "<p>Provider <select name=provider>"
            "<option value=stub selected>stub</option>"
            "<option value=openai_compat>openai_compat</option>"
            "<option value=anthropic>anthropic</option></select></p>"
            "<p>Preset (openai_compat) <select name=preset>"
            "<option>openrouter</option><option>openai</option><option>xai</option></select></p>"
            "<p>Model <input name=model value=stub></p>"
            "<p>API key <input type=password name=api_key></p>"
            "<p>Monthly spend cap (USD) <input name=spend_cap value=25></p>"
            "<p><button>Save and continue</button></p></form>"
        )
    elif step == "connectors":
        fields = []
        for name, conn in (manifest or {}).get("connectors", {}).items():
            fields.append(f"<h2>{esc(name)}</h2>")
            for secret in conn["secrets"]:
                fields.append(f"<p>{esc(secret)} <input name='{esc(secret)}'></p>")
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=connectors>"
            + "".join(fields)
            + "<p><button>Save and continue</button></p>"
            "<p>Leave blank to skip; email stays disabled until SMTP is set.</p></form>"
        )
    elif step == "wizard":
        bits = []
        for item in state.loaded.get("wizard") or []:
            bits.append(f"<h2>{esc(item.get('title') or item['name'])}</h2>")
            for field in item.get("fields") or [{"name": item["name"], "label": item["name"]}]:
                bits.append(
                    f"<p>{esc(field.get('label') or field['name'])} "
                    f"<input name='wiz_{esc(field['name'])}'></p>"
                )
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=wizard>"
            + "".join(bits)
            + "<p><button>Save and continue</button></p></form>"
        )
    else:
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=self_test>"
            "<p>Self-test: stub model plus each connector.</p>"
            "<p><button>Run self-test</button></p></form>"
        )
    return _shell(request, title, steps, form)


@router.post(SETUP_PATH)
async def setup_post(request: Request) -> Response:
    state = request.app.state
    if state.is_configured():
        return RedirectResponse("/", status_code=303)
    store = state.store
    form = await _form(request)
    if not csrf.valid(request, form):
        return REJECTED
    current = _current(store)
    posted = form.get("step") or ""
    manifest = state.manifest()
    title, steps = _title(manifest), setup_steps(manifest)
    if posted and posted != current:
        return _shell(request, title, steps, "<p>That step is not next.</p>", status=400)
    if current == "box_admin":
        if len(form.get("password") or "") < 8 or not form.get("email"):
            return _shell(
                request, title, steps, "<p>Need username, password, email.</p>", status=400
            )
        store.create_admin(form.get("username") or "admin", form["password"], form["email"])
        _advance(store, "model")
    elif current == "model":
        store.set_setting("llm_provider", form.get("provider") or "stub")
        store.set_setting("llm_preset", form.get("preset") or "openrouter")
        store.set_setting("llm_model", form.get("model") or "stub")
        store.set_setting("spend_cap", form.get("spend_cap") or "25")
        if form.get("api_key"):
            store.put_secret("LLM_API_KEY", form["api_key"])
        _advance(store, "connectors")
    elif current == "connectors":
        for conn in (manifest or {}).get("connectors", {}).values():
            for secret in conn["secrets"]:
                if form.get(secret):
                    store.put_secret(secret, form[secret])
        extra = state.loaded.get("wizard") or []
        _advance(store, "wizard" if extra else "self_test")
    elif current == "wizard":
        for key, value in form.items():
            if key.startswith("wiz_"):
                store.set_setting(key, value)
        _advance(store, "self_test")
    elif current == "self_test":
        if not _has_admin(store) or not store.get_setting("llm_provider"):
            return _shell(request, title, steps, "<p>Finish earlier steps first.</p>", status=400)
        adapter = get_adapter(store.get_setting("llm_provider") or "stub")
        reply = adapter.chat([], [], store.get_setting("llm_model") or "stub")
        green = bool(reply.text) or adapter.name == "stub"
        if not green:
            return _shell(
                request, title, steps, "<p>Self-test failed. Check the model.</p>", status=400
            )
        store.mark_configured()
        store.log("setup", "configured", "self-test green", source="setup")
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(SETUP_PATH, status_code=303)
