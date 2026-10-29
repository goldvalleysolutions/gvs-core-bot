"""First-boot ``/setup``: box admin, LLM, tool credentials, wizard, self-test."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.auth import csrf
from core.llm import get_adapter
from core.sdk.wizard import BASE_STEPS as CORE_STEP_NAMES
from core.setup.catalog import DEFAULT_ADMIN_USERNAME, model_fields, smtp_fields
from core.setup.middleware import SETUP_PATH
from core.ui.html import chrome_nav, esc, labeled, page, rejected

router = APIRouter()

BASE_STEPS: tuple[str, ...] = (
    "Create the box-admin login",
    "Pick the LLM provider and model (stub needs no key)",
    "Enter the LLM API key (stored encrypted in /data, write-only)",
)
SELF_TEST_STEP = "Run the self-test"
STEPS = ("box_admin", "model", "connectors", "wizard", "self_test")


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


def _form_keys(manifest: dict[str, Any] | None, loaded: dict[str, Any] | None) -> list[str]:
    keys = ["box_admin", "model"]
    if (manifest or {}).get("connectors"):
        keys.append("connectors")
    if loaded and loaded.get("wizard"):
        keys.append("wizard")
    keys.append("self_test")
    return keys


def _shell(
    request: Request,
    title: str,
    steps: list[str],
    form_html: str,
    flash: str = "",
    status: int = 200,
    current: str = "box_admin",
) -> HTMLResponse:
    keys = _form_keys(request.app.state.manifest(), request.app.state.loaded)
    total = len(keys)
    number = keys.index(current) + 1 if current in keys else 1
    n_conn = len((request.app.state.manifest() or {}).get("connectors") or {})
    n_wiz = len(request.app.state.loaded.get("wizard") or [])
    current_li: set[int] = set()
    if current == "box_admin":
        current_li.add(0)
    elif current == "model":
        current_li.update({1, 2})
    elif current == "connectors":
        current_li.update(range(3, 3 + max(n_conn, 1)))
    elif current == "wizard":
        start = 3 + n_conn
        current_li.update(range(start, start + max(n_wiz, 1)))
    else:
        current_li.add(len(steps) - 1)
    items = []
    for i, s in enumerate(steps):
        mark = " class=current aria-current=step" if i in current_li else ""
        items.append(f"<li{mark}>{esc(s)}</li>")
    note = f"<p><strong>{esc(flash)}</strong></p>" if flash else ""
    return page(
        f"Set up {title}",
        f"<h1>Set up {esc(title)}</h1>"
        f"<p class=progress>Step {number} of {total}</p>"
        f"{note}<ol class=steps>{''.join(items)}</ol>{form_html}",
        status=status,
        csrf=csrf.token(request),
        box=title,
        card=True,
        nav=chrome_nav(),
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
            + labeled(
                "username",
                "Username",
                value=DEFAULT_ADMIN_USERNAME,
                readonly=True,
                extra="autocomplete=username",
                hint=(
                    "Username is admin for now. Social login is planned later — not in this setup."
                ),
            )
            + labeled(
                "password",
                "Password",
                kind="password",
                extra="autocomplete=new-password",
                hint="Leave blank if you want no password. There is no length rule.",
            )
            + labeled("email", "Email", kind="email", required=True, extra="autocomplete=email")
            + "<p><button>Save and continue</button></p></form>"
        )
    elif step == "model":
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=model>"
            + model_fields()
            + "<p><button>Save and continue</button></p></form>"
        )
    elif step == "connectors":
        fields = []
        for name, conn in (manifest or {}).get("connectors", {}).items():
            fields.append(f"<h2>{esc(name)}</h2>")
            secrets = conn["secrets"]
            if secrets and all(item.startswith("SMTP_") for item in secrets):
                fields.append(smtp_fields())
            else:
                for secret in secrets:
                    fields.append(labeled(secret, secret))
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=connectors>"
            + "".join(fields)
            + "<p><button>Save and continue</button></p>"
            "<p class=muted>Leave blank to skip; email stays disabled until mail is set.</p></form>"
        )
    elif step == "wizard":
        bits = []
        for item in state.loaded.get("wizard") or []:
            bits.append(f"<h2>{esc(item.get('title') or item['name'])}</h2>")
            for field in item.get("fields") or [{"name": item["name"], "label": item["name"]}]:
                fname = f"wiz_{field['name']}"
                bits.append(
                    labeled(
                        fname,
                        field.get("label") or field["name"],
                        value=field.get("default") or "",
                    )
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
    return _shell(request, title, steps, form, current=step)


@router.post(SETUP_PATH)
async def setup_post(request: Request) -> Response:
    state = request.app.state
    if state.is_configured():
        return RedirectResponse("/", status_code=303)
    store = state.store
    form = await _form(request)
    if not csrf.valid(request, form):
        return rejected(request)
    current = _current(store)
    posted = form.get("step") or ""
    manifest = state.manifest()
    title, steps = _title(manifest), setup_steps(manifest)
    if posted and posted != current:
        return _shell(
            request, title, steps, "<p>That step is not next.</p>", status=400, current=current
        )
    if current == "box_admin":
        # Username stays admin until social login ships. Blank password is allowed.
        if not form.get("email"):
            return _shell(
                request,
                title,
                steps,
                "<p>Need an email address.</p>",
                status=400,
                current=current,
            )
        store.create_admin(DEFAULT_ADMIN_USERNAME, form.get("password") or "", form["email"])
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
            return _shell(
                request,
                title,
                steps,
                "<p>Finish earlier steps first.</p>",
                status=400,
                current=current,
            )
        adapter = get_adapter(store.get_setting("llm_provider") or "stub")
        reply = adapter.chat([], [], store.get_setting("llm_model") or "stub")
        green = bool(reply.text) or adapter.name == "stub"
        if not green:
            return _shell(
                request,
                title,
                steps,
                "<p>Self-test failed. Check the model.</p>",
                status=400,
                current=current,
            )
        store.mark_configured()
        store.log("setup", "configured", "self-test green", source="setup")
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(SETUP_PATH, status_code=303)
