"""Admin → Users: who can use this bot (policy), and signed-in user accounts."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from core.auth import csrf
from core.auth.users import current_actor, require
from core.store.db import MIN_PASSWORD, password_problem
from core.ui.html import esc, labeled, not_found, rejected, toast

router = APIRouter()

POLICIES = {
    "anyone": ("Anyone", "No login needed to chat or use the bot's pages."),
    "signed_in": (
        "Signed-in users only",
        "People sign in with a login you create here before they can chat.",
    ),
}
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.@-]{2,64}$")
PASSWORD_ERROR = password_problem("")
FLASH = {
    "added": ("User added.", "ok"),
    "reset": ("Password reset. Their old sessions were signed out.", "ok"),
    "removed": ("User removed.", "ok"),
    "policy": ("Access policy saved.", "ok"),
    "bad_name": ("Usernames are 2-64 letters, digits or . _ @ -.", "error"),
    "taken": ("That username is already taken.", "error"),
    "missing": ("No such user.", "error"),
}


def policy_fields(current: str) -> str:
    """The two radio choices (setup step and the Users tab)."""
    bits = []
    for value, (label, hint) in POLICIES.items():
        checked = " checked" if value == current else ""
        bits.append(
            f"<label class=choice><input type=radio name=access_policy value={value}"
            f" id=policy-{value}{checked}> <span><strong>{label}</strong>"
            f"<small class=muted>{hint}</small></span></label>"
        )
    return (
        "<fieldset class=policy><legend>Who can use this bot?</legend>"
        + "".join(bits)
        + "</fieldset>"
    )


def users_panel(request: Request) -> str:
    store = request.app.state.store
    field = csrf.field(request)
    code = request.query_params.get("users") or ""
    target = request.query_params.get("for") or ""
    short = PASSWORD_ERROR if code == "short" else ""
    flash = None if short else FLASH.get(code)
    note = toast(*flash) if flash else ""
    rows = []
    dialogs = []
    for user in store.list_users():
        name = esc(user["username"])
        uid = int(user["id"])
        bad = short if target == user["username"] else ""
        aria = f" aria-invalid=true aria-describedby=reset-{uid}-error" if bad else ""
        err = (
            f"<small class=field-error id=reset-{uid}-error role=alert>{esc(bad)}</small>"
            if bad
            else ""
        )
        rows.append(
            f"<li class=user-row data-user={name}><span class=user-name>{name}</span>"
            f"<form method=post action=/admin/users class='inline-form user-reset'>{field}"
            f"<input type=hidden name=action value=reset><input type=hidden name=username "
            f"value={name}><label class=sr-only for=reset-{uid}>New password for {name}</label>"
            f"<input type=password id=reset-{uid} name=password autocomplete=new-password "
            f"placeholder='New password' minlength={MIN_PASSWORD} required{aria}>"
            f"<button class=secondary>Reset password</button>{err}</form>"
            f"<button type=button class=danger data-dialog-open=rm-{uid}>Remove</button></li>"
        )
        dialogs.append(
            f"<dialog id=rm-{uid} class=glass-dialog aria-labelledby=rm-{uid}-t>"
            f"<h2 id=rm-{uid}-t>Remove {name}?</h2>"
            "<p class=muted>They are signed out and can no longer sign in.</p>"
            f"<form method=post action=/admin/users>{field}"
            f"<input type=hidden name=action value=remove>"
            f"<input type=hidden name=username value={name}>"
            "<div class=btn-row><button class=danger>Remove</button>"
            "<button type=button class=secondary data-dialog-close>Cancel</button></div>"
            "</form></dialog>"
        )
    listing = (
        f"<ul class=user-list id=users aria-label=Users>{''.join(rows)}</ul>"
        if rows
        else "<p class=muted id=users-none>No users yet.</p>"
    )
    return (
        f"{note}<form method=post action=/admin/users id=policy-form>{field}"
        "<input type=hidden name=action value=policy>"
        f"{policy_fields(store.access_policy())}<p><button>Save access</button></p></form>"
        "<p class=muted>The admin panel always needs the admin sign-in, whatever you pick.</p>"
        f"<h2>Users</h2>{listing}{''.join(dialogs)}"
        f"<h3>Add a user</h3><form method=post action=/admin/users id=add-user>{field}"
        "<input type=hidden name=action value=add>"
        + labeled("new_username", "Username", extra="autocomplete=off required")
        + labeled(
            "new_password",
            "Password",
            kind="password",
            extra=f"autocomplete=new-password minlength={MIN_PASSWORD} required",
            hint=f"At least {MIN_PASSWORD} characters.",
            error=short if target == "add" else "",
        )
        + "<p><button>Add user</button></p></form>"
    )


def _back(code: str, target: str = "") -> Response:
    extra = f"&for={quote(target)}" if target else ""
    return RedirectResponse(f"/admin?tab=users&users={code}{extra}", status_code=303)


@router.post("/admin/users")
async def users_post(request: Request) -> Response:
    actor = current_actor(request)
    if not require(actor, "bot_admin"):
        return not_found(request)
    raw = (await request.body()).decode()
    form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
    if not csrf.valid(request, form):
        return rejected(request)
    store = request.app.state.store
    who = actor.name if actor else "admin"
    action = form.get("action")
    if action == "policy":
        value = form.get("access_policy")
        if value not in POLICIES:
            return _back("policy")
        store.set_setting("access_policy", value)
        store.log(who, "access.policy", value, source="admin")
        return _back("policy")
    if action == "add":
        name = (form.get("new_username") or "").strip()
        password = form.get("new_password") or ""
        if not USERNAME_RE.match(name):
            return _back("bad_name")
        if password_problem(password):
            return _back("short", "add")
        if store.user_by_name(name):
            return _back("taken")
        store.create_user(name, password)
        store.log(who, "user.added", name, source="admin")
        return _back("added")
    name = form.get("username") or ""
    if action == "reset":
        password = form.get("password") or ""
        if password_problem(password):
            return _back("short", name)
        row = store.user_by_name(name)
        if not row or row["role"] != "user":
            return _back("missing")
        store.set_password(name, password)
        store.log(who, "user.password_reset", name, source="admin")
        return _back("reset")
    if action == "remove":
        if not store.delete_user(name):
            return _back("missing")
        store.log(who, "user.removed", name, source="admin")
        return _back("removed")
    return _back("missing")
