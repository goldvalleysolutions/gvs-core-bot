"""First-boot ``/setup``: bot admin, LLM, tool credentials, wizard, self-test."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from core.admin.users import POLICIES, policy_fields
from core.auth import csrf
from core.llm.check import resolve, test_model
from core.sdk.wizard import BASE_STEPS as CORE_STEP_NAMES
from core.setup.catalog import DEFAULT_ADMIN_USERNAME
from core.setup.llm_step import model_form, setup_model_post
from core.setup.llm_step import router as llm_router
from core.setup.mail_step import (
    IMAP_SECRETS,
    PENDING_PASSWORD,
    apply_preset,
    connection_test,
    mail_fields,
)
from core.setup.middleware import SETUP_PATH
from core.store.db import MIN_PASSWORD, password_problem
from core.tools.builtins import EMAIL_CONNECTOR, EMAIL_SECRETS, email_enabled
from core.ui.html import CORE_NAME, chrome_nav, esc, labeled, page, rejected, toast

router = APIRouter()
router.include_router(llm_router)

BASE_STEPS: tuple[str, ...] = (
    "Create your admin sign-in",
    "Who can use this bot?",
    "Choose the AI model (the test model needs no account or key)",
)
SELF_TEST_STEP = "Check that everything works"
STEPS = ("bot_admin", "access", "model", "connectors", "wizard", "self_test")
CONNECTOR_LABELS: dict[str, str] = {"smtp": "email (mail server)", "imap": "mail account (IMAP)"}
MAIL_STEP_TITLE = "Connect your email (optional)"
MAIL_CONNECTORS = frozenset({"smtp", "imap"})


def _has_imap(manifest: dict[str, Any] | None) -> bool:
    return "imap" in ((manifest or {}).get("connectors") or {})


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
    if connectors and set(connectors) <= MAIL_CONNECTORS:
        steps.append(MAIL_STEP_TITLE)
    elif connectors:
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
    return (manifest or {}).get("name") or CORE_NAME


def _form_keys(manifest: dict[str, Any] | None, loaded: dict[str, Any] | None) -> list[str]:
    keys = ["bot_admin", "access", "model"]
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


def _admin_form(token: str, *, email: str = "", error: str = "") -> str:
    """Bot admin step. The password needs MIN_PASSWORD characters (inline error if not)."""
    return (
        f"<form method=post>{token}<input type=hidden name=step value=bot_admin>"
        + labeled(
            "username",
            "Username",
            value=DEFAULT_ADMIN_USERNAME,
            readonly=True,
            extra="autocomplete=username",
            hint=("Username is admin for now. Social login is planned later — not in this setup."),
        )
        + labeled(
            "password",
            "Password",
            kind="password",
            required=True,
            extra=f"autocomplete=new-password minlength={MIN_PASSWORD}",
            hint=f"At least {MIN_PASSWORD} characters. You need it to open the admin panel.",
            error=error,
        )
        + labeled(
            "email",
            "Email",
            kind="email",
            required=True,
            value=email or None,
            extra="autocomplete=email",
        )
        + "<p><button>Save and continue</button></p></form>"
    )


@router.get(SETUP_PATH, response_class=HTMLResponse)
def setup_page(
    request: Request,
    mail_values: dict[str, str] | None = None,
    tested: list[tuple[bool, str]] | None = None,
) -> Response:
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
        form = _admin_form(token)
    elif step == "access":
        form = (
            f"<form method=post>{token}<input type=hidden name=step value=access>"
            + policy_fields(store.access_policy())
            + "<p class=muted>The admin panel always needs your admin sign-in. You can change "
            "this later and add user logins in Admin → Users.</p>"
            "<p><button>Save and continue</button></p></form>"
        )
    elif step == "model":
        form = model_form(token, store=store)
    elif step == "connectors":
        fields = []
        entered = bool(tested) and bool(store.get_secret(PENDING_PASSWORD))
        mail_done = False
        for name, conn in setup_connectors(manifest).items():
            secrets = conn["secrets"]
            is_mail = name == "imap" or (
                bool(secrets) and all(item.startswith("SMTP_") for item in secrets)
            )
            if is_mail:
                if mail_done:
                    continue  # IMAP and SMTP share one "Mail account" block
                mail_done = True
                fields.append("<h2>Mail account</h2>")
                fields.append(
                    mail_fields(
                        mail_values,
                        with_imap=_has_imap(manifest),
                        results=tested,
                        entered=entered,
                    )
                )
                continue
            fields.append(f"<h2>{esc(_plain(name).capitalize())}</h2>")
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
    if current == "access" and posted and posted != "access":
        # Compatibility: a client that predates the access step (e.g. a bot's test helper)
        # posts the model step next. Keep the default (Anyone) and carry on.
        store.set_setting("access_policy", store.access_policy())
        _advance(store, "model")
        current = "model"
    manifest = state.manifest()
    title, steps = _title(manifest), setup_steps(manifest)
    if posted and posted != current:
        return _shell(
            request, title, steps, "<p>That step is not next.</p>", status=400, current=current
        )
    if current == "bot_admin":
        # Username stays admin until social login ships. Password: MIN_PASSWORD characters.
        problem = password_problem(form.get("password") or "")
        if problem:
            page = _admin_form(csrf.field(request), email=form.get("email") or "", error=problem)
            return _shell(request, title, steps, page, status=400, current=current)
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
        _advance(store, "access")
    elif current == "access":
        value = form.get("access_policy") or "anyone"
        store.set_setting("access_policy", value if value in POLICIES else "anyone")
        store.log("setup", "access.policy", store.access_policy(), source="setup")
        _advance(store, "model")
    elif current == "model":
        again = setup_model_post(store, form, csrf.field(request))
        if again is not None:
            status = 200 if form.get("action") == "test" else 400
            return _shell(request, title, steps, again, status=status, current=current)
        if setup_connectors(manifest):
            _advance(store, "connectors")
        else:
            _advance(store, "wizard" if state.loaded.get("wizard") else "self_test")
    elif current == "connectors":
        form = apply_preset(form)
        if form.get("SMTP_PASSWORD"):
            # Kept server-side between Test connection and Save; never echoed to the page.
            store.put_secret(PENDING_PASSWORD, form["SMTP_PASSWORD"])
        elif store.get_secret(PENDING_PASSWORD):
            form["SMTP_PASSWORD"] = store.get_secret(PENDING_PASSWORD) or ""
        if form.get("action") == "test_mail":
            tested = connection_test(form, with_imap=_has_imap(manifest))
            store.log("setup", "mail.test", " ".join("pass" if ok else "fail" for ok, _ in tested))
            return setup_page(request, mail_values=form, tested=tested)
        for name in IMAP_SECRETS if _has_imap(manifest) else ():
            if form.get(name):
                store.put_secret(name, form[name])
        for conn in setup_connectors(manifest).values():
            for secret in conn["secrets"]:
                if form.get(secret):
                    store.put_secret(secret, form[secret])
        if store.get_secret(PENDING_PASSWORD):
            store.put_secret(PENDING_PASSWORD, "")  # saved for real above; drop the copy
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
