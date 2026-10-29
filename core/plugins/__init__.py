"""Plugin loader: reads ``/bot`` and registers role parts through ``core.sdk``."""

from core.plugins.loader import LOAD_ORDER, load_bot

__all__ = ["LOAD_ORDER", "load_bot"]
