"""Plugin loader: reads ``/box`` and registers role parts through ``core.sdk``."""

from core.plugins.loader import LOAD_ORDER, load_box

__all__ = ["LOAD_ORDER", "load_box"]
