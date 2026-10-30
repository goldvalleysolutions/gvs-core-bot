"""Setup-step contract (placeholder; PR 2).

The core first-boot ``/setup`` flow (``core.setup``) runs the base steps below. The
``connectors`` step only appears when the bot declares connectors; the mail-server part
only when the bot declares email (``core.tools.builtins.email_enabled``).
A bot adds extra steps as ``/bot/wizard/<step>.yaml`` (form schema, optional
``validate()`` hook) listed in ``bot.yaml`` under ``wizard``.
"""

BASE_STEPS: tuple[str, ...] = ("bot_admin", "model", "connectors", "theme", "self_test")
