"""Service contract: bot add-on routes and background jobs.

A module in ``/bot/services/`` exposes ``router`` (a FastAPI ``APIRouter``, mounted under
``/r/<slug>/``) and/or ``jobs`` (a list of ``core.sdk.jobs.Job``, scheduled or on
demand; see that module). Enabled with
``services: services/`` in ``bot.yaml``.

Three access levels for add-on routes:

* **admin** (the default, nothing to mark): bot admin / GVS session only; anyone else
  gets 404. Use it for admin-only bot pages.
* **user** (:func:`user_level`): pages for the bot's users, such as a ticket board or a
  manual search. They follow the bot's *Who can use this bot?* policy: open to anyone
  when no login is required, otherwise a signed-in user (or admin) only; logged-out
  browsers are sent to ``/login``.
* **public** (:func:`public`): always reachable, whatever the policy. Only for machine
  endpoints such as a per-integration inbound webhook, which must verify its sender's
  signature itself (for example ``X-Twilio-Signature`` or an HMAC with a replay window).

MCP stays the only general external interface (docs/extending.md).
"""

from collections.abc import Callable
from typing import Any

SERVICES_KEY = "services"
MOUNT_PREFIX = "/r"
PUBLIC_ATTR = "__gvs_public__"
USER_ATTR = "__gvs_user_level__"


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


def user_level[F: Callable[..., Any]](fn: F) -> F:
    """Mark an add-on route as a user page: it follows the bot's access policy.

    Put it *under* the route decorator::

        @router.get("/board")
        @user_level
        def board(request: Request) -> Response: ...
    """
    setattr(fn, USER_ATTR, True)
    return fn


def is_user_level(endpoint: Any) -> bool:
    return bool(getattr(endpoint, USER_ATTR, False))
