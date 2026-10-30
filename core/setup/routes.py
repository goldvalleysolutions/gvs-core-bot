"""First-boot ``/setup``: bot admin, LLM, tool credentials, wizard, self-test."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.auth import csrf
from core.llm.check import resolve, test_model
from core.sdk.wizard import BASE_STEPS as CORE_STEP_NAMES
from core.setup.catalog import DEFAULT_ADMIN_USERNAME, smtp_fields
from core.setup.llm_step import model_form
from core.setup.llm_step import router as llm_router
from core.setup.middleware import SETUP_PATH
from core.tools.builtins import EMAIL_CONNECTOR, EMAIL_SECRETS, email_enabled
from core.ui.html import chrome_nav, esc, labeled, page, rejected, toast

router = APIRouter()
router.include_router(llm_router)

BASE_STEPS: tuple[str, ...] = (
    "Create your admin sign-in",
    "Choose the AI model (the built-in one needs no account or key)",
)
SELF_TEST_STEP = "Check that everything works"
STEPS = ("bot_admin", "model", "connectors", "wizard", "self_test")
CONNECTOR_LABELS: dict[str, str] = {"smtp": "email (mail server)"}


def _plain(name: str) -> str:
    return CONNECTOR_LABELS.get(name, name.replace("_", " ").replace(".", " ").lower())


def setup_connectors(manifest: dict[str, Any] | None) -> dict[str, Any]:
    """Connectors the setup asks for. The mail server only when the bot uses email.

    A bot that lists ``email.send`` without an ``smtp`` connector still gets the
    mail step; a bot without email (or core alone) never sees it.
    """
    connectors = dict((manifest or {}).get("connectors") or {})
    if not email_enabled(manifest):
        connectors.pop(EMAIL_CONNECTOR, None)
    elif EMAIL_CONNECTOR not in connectors:
        connectors[EMAIL_CONNECTOR] = {"mode": "stub", "secrets": list(EMAIL_SECRETS)}
    return connectors


def setup_steps(manifest: dict[str, Any] | None) -> list[str]:
    """One plain-language line per setup screen, so "Step N of M" matches the list."""
    steps = list(BASE_STEPS)
    connectors = list(setup_connectors(manifest))
    if connectors:
        steps.append("Set up " + ", ".join(_plain(n) for n in connectors) + ", optional")
    bot_steps = [s for s in (manifest or {}).get("wizard", []) if s not in CORE_STEP_NAMES]
    if bot_steps:
        steps.append("Bot settings: " + ", ".join(_plain(s) for s in bot_steps))
    steps.append(SELF_TEST_STEP)
    return steps


async def _form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode()
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _current(store: Any) -> str:
    return store.get_setting("setup_step") or "bot_admin"


def _advance(store: Any, nxt: str) -> None:
    store.set_setting("setup_step", nxt)


def _title(manifest: dict[str, Any] | None) -> str:
    return manifest["name"] if manifest else "gvs-bot-core"


def _form_keys(manifest: dict[str, Any] | None, loaded: dict[str, Any] | None) -> list[str]:
    keys = ["bot_admin", "model"]
    if setup_connectors(manifest):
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
    current: str = "bot_admin",
) -> HTMLResponse:
    keys = _form_keys(request.app.state.manifest(), request.app.state.loaded)
    total = len(keys)
    number = keys.index(current) + 1 if current in keys else 1
    items = []
    for i, s in enumerate(steps):
        mark = " class=current aria-current=step" if i == number - 1 else ""
        items.append(f"<li{mark}>{esc(s)}</li>")
    note = f"<p><strong>{esc(flash)}</strong></p>" if flash else ""
    return page(
        f"Set up {title}",
        f"<h1>Set up {esc(title)}</h1>"
        f"<p class=progress>Step {number} of {total}</p>"
        f"{note}<ol class=steps>{''.join(items)}</ol>{form_html}",
        status=status,
        csrf=csrf.token(request),
        bot=title,
        card=True,
        nav=chrome_nav(),
    )


def _has_admin(store: Any) -> bool:
    row = store.cx.execute("SELECT 1 FROM users WHERE role='bot_admin' LIMIT 1").fetchone()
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
    if step == "connectors" and not setup_connectors(manifest):
        _advance(store, "wizard" if state.loaded.get("wizard") else "self_test")
        return RedirectResponse(SETUP_PATH, status_code=303)
    if step == "wizard" and not (state.loaded.get("wizard") or []):
        _advance(store, "self_test")
        return RedirectResponse(SETUP_PATH, status_code=303)
    if step == "bot_admin":
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=bot_admin>"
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
        form = model_form(token)
    elif step == "connectors":
        fields = []
        for name, conn in setup_connectors(manifest).items():
            fields.append(f"<h2>{esc(_plain(name).capitalize())}</h2>")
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
            + (
                "<p class=muted>Leave blank to skip; email stays disabled until mail is set.</p>"
                if email_enabled(manifest)
                else "<p class=muted>Leave blank to skip.</p>"
            )
            + "</form>"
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
            "<p>We check that the AI model answers and each connection is set up.</p>"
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
    if current == "bot_admin":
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
    elif current == "model" and form.get("action") == "test":
        problem = test_model(resolve(form, store))
        note = (
            toast(problem)
            if problem
            else toast("The model answered. Save and continue when ready.", kind="ok")
        )
        values = {**form, "model": (form.get("model") or "").strip()}
        return _shell(
            request, title, steps, model_form(csrf.field(request), values, note), current=current
        )
    elif current == "model":
        store.set_setting("llm_provider", form.get("provider") or "stub")
        store.set_setting("llm_preset", form.get("preset") or "openrouter")
        store.set_setting("llm_model", (form.get("model") or "").strip() or "stub")
        store.set_setting("spend_cap", form.get("spend_cap") or "25")
        if form.get("api_key"):
            store.put_secret("LLM_API_KEY", form["api_key"])
        if setup_connectors(manifest):
            _advance(store, "connectors")
        else:
            _advance(store, "wizard" if state.loaded.get("wizard") else "self_test")
    elif current == "connectors":
        for conn in setup_connectors(manifest).values():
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
    elif current == "self_test" and form.get("action") == "back":
        _advance(store, "model")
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
        problem = test_model(resolve({}, store))
        if problem:
            return _shell(
                request,
                title,
                steps,
                toast(f"Self-test failed: {problem}")
                + "<p>Go back to the model step or fix the key, then run the self-test again.</p>"
                + f"<form method=post>{csrf.field(request)}"
                "<input type=hidden name=step value=self_test>"
                "<p><button>Run self-test</button> <button type=submit name=action "
                "value=back class=secondary>Change the model</button></p></form>",
                status=400,
                current=current,
            )
        store.mark_configured()
        store.log("setup", "configured", "self-test green", source="setup")
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(SETUP_PATH, status_code=303)
