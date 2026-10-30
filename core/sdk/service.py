"""Service contract: bot add-on routes and background jobs.

A module in ``/bot/services/`` exposes ``router`` (a FastAPI ``APIRouter``, mounted under
``/r/<slug>/``) and/or ``jobs`` (a list of background callables). Enabled with
``services: services/`` in ``bot.yaml``.

**Add-on routes require the bot-admin session by default** (anyone else gets 404). A
route that must be reachable without it, such as a visitor-safe page or a
per-integration inbound webhook, is marked with :func:`public`. A public webhook must
verify its sender's signature itself (for example ``X-Twilio-Signature`` or an HMAC with
a replay window). MCP stays the only general external interface (docs/extending.md).
"""

from collections.abc import Callable
from typing import Any

SERVICES_KEY = "services"
MOUNT_PREFIX = "/r"
PUBLIC_ATTR = "__gvs_public__"


def mount_path(slug: str) -> str:
    return f"{MOUNT_PREFIX}/{slug}/"


def public[F: Callable[..., Any]](fn: F) -> F:
    """Mark an add-on route as reachable without the bot-admin session.

    Put it *under* the route decorator::

        @router.post("/twilio/voice")
        @public
        def voice(request: Request) -> Response: ...
    """
    setattr(fn, PUBLIC_ATTR, True)
    return fn


def is_public(endpoint: Any) -> bool:
    return bool(getattr(endpoint, PUBLIC_ATTR, False))
