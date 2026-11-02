"""Extension-point contracts: the only core API a bot may use.

A bot image adds files under ``/bot``; the plugin loader (``core.plugins``) reads
``/bot/bot.yaml`` and registers each of these. A change to a contract here needs a
minor (new point) or major (breaking) core version bump.

| Point        | A bot adds               | Contract module            |
|--------------|--------------------------|----------------------------|
| Tools        | ``/bot/tools/*.py``      | ``core.sdk.tool``          |
| Services     | ``/bot/services/*.py``   | ``core.sdk.service``       |
| Jobs         | ``jobs`` in a service    | ``core.sdk.jobs``          |
| Connectors   | ``/bot/connectors/*.py`` | ``core.sdk.connector``     |
| Wizard steps | ``/bot/wizard/*.yaml``   | ``core.sdk.wizard``        |
| Admin panels | ``/bot/admin/*.yaml``    | ``core.sdk.admin_panel``   |
"""

from core.sdk.jobs import Job, JobContext, run_now
from core.sdk.service import public, user_level
from core.sdk.tool import ENTRY_POINT_GROUP, tool

__all__ = [
    "ENTRY_POINT_GROUP",
    "Job",
    "JobContext",
    "public",
    "run_now",
    "tool",
    "user_level",
]
