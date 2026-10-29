"""Setup-step contract (placeholder; PR 2).

The core first-boot ``/setup`` flow (``core.setup``) always runs the base steps below.
A bot adds extra steps as ``/bot/wizard/<step>.yaml`` (form schema, optional
``validate()`` hook) listed in ``bot.yaml`` under ``wizard``.
"""

BASE_STEPS: tuple[str, ...] = ("bot_admin", "model", "connectors", "theme", "self_test")
