"""Admin levels: bot admin (client) and GVS (signed token)."""

ROLES: tuple[str, ...] = ("bot_admin", "gvs")
GVS_PATHS: tuple[str, ...] = (
    "/gvs",
    "/gvs/login",
    "/gvs/role",
    "/gvs/skills",
    "/gvs/memory",
    "/gvs/activity",
    "/gvs/users",
)
