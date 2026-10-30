"""Admin UI: bot-admin settings plus GVS-only screens (404 to everyone else)."""

from fastapi import APIRouter

from core.admin.data import router as data_router
from core.admin.mcp import router as mcp_router
from core.admin.roles import GVS_PATHS, ROLES
from core.admin.screens import router as screens_router
from core.admin.users import router as users_router

router = APIRouter()
router.include_router(screens_router)
router.include_router(mcp_router)
router.include_router(data_router)
router.include_router(users_router)

__all__ = ["GVS_PATHS", "ROLES", "router"]
