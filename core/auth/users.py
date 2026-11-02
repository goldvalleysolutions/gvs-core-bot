"""Bot-admin password login and session cookies. GVS uses signed tokens, not passwords."""

from __future__ import annotations

from dataclasses import dataclass

from starlette.requests import Request
from starlette.responses import Response

from core.auth.token import verify_token
from core.store import BotStore, needs_rehash, verify_password
from core.store.db import USER_ROLE

BOT_ADMIN_ROLE = "bot_admin"
GVS_ROLE = "gvs"
SESSION_COOKIE = "gvs_sid"
UID_COOKIE = "gvs_uid"

# Kept for the two-level model; never placed in client HTML or JSON.
ROOT_USERNAME = "gvs"
ROOT_ROLE = GVS_ROLE

__all__ = [
    "BOT_ADMIN_ROLE",
    "GVS_ROLE",
    "ROOT_ROLE",
    "ROOT_USERNAME",
    "SESSION_COOKIE",
    "Actor",
    "access_allowed",
    "current_actor",
    "login_admin",
    "login_gvs",
    "login_user",
    "require",
    "set_session_cookie",
    "visitor_key",
]


@dataclass(frozen=True)
class Actor:
    name: str
    role: str
    user_id: int | None = None

    @property
    def is_gvs(self) -> bool:
        return self.role == GVS_ROLE

    @property
    def is_admin(self) -> bool:
        return self.role in {BOT_ADMIN_ROLE, GVS_ROLE}

    @property
    def is_user(self) -> bool:
        """A signed-in non-admin user (chat + user-level bot pages, never admin)."""
        return self.role == USER_ROLE


SESSION_MAX_AGE = 86400


def set_session_cookie(response: Response, sid: str) -> None:
    # ``Secure`` is added by the security middleware when served over HTTPS.
    response.set_cookie(
        SESSION_COOKIE, sid, httponly=True, samesite="lax", path="/", max_age=SESSION_MAX_AGE
    )


def visitor_key(request: Request) -> str:
    return request.cookies.get(UID_COOKIE) or "visitor"


def current_actor(request: Request) -> Actor | None:
    store: BotStore = request.app.state.store
    sid = request.cookies.get(SESSION_COOKIE)
    if not sid:
        return None
    row = store.session(sid)
    if row is None:
        return None
    if row["role"] == GVS_ROLE:
        return Actor(name="gvs", role=GVS_ROLE, user_id=row["user_id"])
    user = store.cx.execute(
        "SELECT username, role FROM users WHERE id=?", (row["user_id"],)
    ).fetchone()
    if user is None or user["role"] != row["role"]:
        return None  # removed user (or role changed): the session is dead
    name = user["username"]
    return Actor(name=name, role=row["role"], user_id=row["user_id"])


def _password_ok(store: BotStore, user: dict, password: str) -> bool:
    if not verify_password(password, user["password_hash"]):
        return False
    if needs_rehash(user["password_hash"]):  # transparent upgrade to the current rounds
        store.set_password(user["username"], password, end_sessions=False)
        store.log(user["username"], "auth.rehash", "password hash upgraded", source="auth")
    return True


def login_admin(store: BotStore, username: str, password: str) -> str | None:
    user = store.user_by_name(username)
    if user is None or user["role"] != BOT_ADMIN_ROLE:
        return None
    if not _password_ok(store, user, password):
        return None
    store.log(username, "login", "bot_admin", source="auth")
    return store.create_session(int(user["id"]), BOT_ADMIN_ROLE)


def login_user(store: BotStore, username: str, password: str) -> str | None:
    """A signed-in user (role ``user``). Admins sign in at /admin/login."""
    user = store.user_by_name(username)
    if user is None or user["role"] != USER_ROLE:
        return None
    if not _password_ok(store, user, password):
        return None
    store.log(username, "login", "user", source="auth")
    return store.create_session(int(user["id"]), USER_ROLE)


def access_allowed(request: Request) -> bool:
    """Chat and user-level bot pages: anyone, or any signed-in user/admin (policy)."""
    store: BotStore = request.app.state.store
    if store.access_policy() == "anyone":
        return True
    return current_actor(request) is not None


def login_gvs(store: BotStore, token: str) -> str:
    verify_token(token, store)
    return store.create_session(0, GVS_ROLE, ttl=MAX_GVS_SESSION)


def require(actor: Actor | None, level: str) -> bool:
    """``level`` is ``bot_admin`` or ``gvs``. GVS sees every bot-admin screen."""
    if actor is None:
        return False
    if level == BOT_ADMIN_ROLE:
        return actor.is_admin
    if level == GVS_ROLE:
        return actor.is_gvs
    return False


MAX_GVS_SESSION = 8 * 3600
