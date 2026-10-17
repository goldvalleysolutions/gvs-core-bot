"""Thin REST + OpenAPI adapter. Business logic lives in ``core.services``."""

from core.api.rest import router

__all__ = ["router"]
