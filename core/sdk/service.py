"""Service contract (placeholder; loader in PR 2).

A module in ``/bot/services/`` exposes ``router`` (a FastAPI ``APIRouter``, mounted under
``/r/<slug>/``) and/or ``jobs`` (a list of background callables). Enabled with
``services: services/`` in ``bot.yaml``.
"""

SERVICES_KEY = "services"
MOUNT_PREFIX = "/r"


def mount_path(slug: str) -> str:
    return f"{MOUNT_PREFIX}/{slug}/"
