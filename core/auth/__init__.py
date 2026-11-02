"""Two admin levels: bot admin (password) and GVS (signed token)."""

from core.auth.token import MAX_TTL_S, TokenError, sign_token, verify_token
from core.auth.users import (
    BOT_ADMIN_ROLE,
    GVS_ROLE,
    ROOT_ROLE,
    ROOT_USERNAME,
    Actor,
    current_actor,
    login_admin,
    login_gvs,
    require,
)

__all__ = [
    "BOT_ADMIN_ROLE",
    "GVS_ROLE",
    "MAX_TTL_S",
    "ROOT_ROLE",
    "ROOT_USERNAME",
    "Actor",
    "TokenError",
    "current_actor",
    "login_admin",
    "login_gvs",
    "require",
    "sign_token",
    "verify_token",
]
