"""Admin UI: box-admin settings plus GVS-only screens (404 to everyone else)."""

from core.admin.roles import GVS_PATHS, ROLES
from core.admin.screens import router

__all__ = ["GVS_PATHS", "ROLES", "router"]
