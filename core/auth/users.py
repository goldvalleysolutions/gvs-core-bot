"""Bot-admin password login and session cookies. GVS uses signed tokens, not passwords."""

from __future__ import annotations

from dataclasses import dataclass

from starlette.requests import Request
from starlette.responses import Response

from core.auth.token import verify_token
from core.store import BotStore, verify_password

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
    "current_actor",
    "login_admin",
    "login_gvs",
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


def set_session_cookie(response: Response, sid: str) -> None:
    response.set_cookie(SESSION_COOKIE, sid, httponly=True, samesite="lax", path="/")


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
    user = store.cx.execute("SELECT username FROM users WHERE id=?", (row["user_id"],)).fetchone()
    name = user["username"] if user else "admin"
    return Actor(name=name, role=row["role"], user_id=row["user_id"])


def login_admin(store: BotStore, username: str, password: str) -> str | None:
    user = store.user_by_name(username)
    if user is None or user["role"] != BOT_ADMIN_ROLE:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    store.log(username, "login", "bot_admin", source="auth")
    return store.create_session(int(user["id"]), BOT_ADMIN_ROLE)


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
