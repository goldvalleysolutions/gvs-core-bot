"""Admin levels: box admin (client) and GVS (signed token)."""

ROLES: tuple[str, ...] = ("box_admin", "gvs")
GVS_PATHS: tuple[str, ...] = (
    "/gvs",
    "/gvs/login",
    "/gvs/role",
    "/gvs/skills",
    "/gvs/memory",
    "/gvs/activity",
    "/gvs/users",
)
