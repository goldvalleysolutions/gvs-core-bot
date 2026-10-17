"""Setup-step contract (placeholder; PR 2).

The core first-boot ``/setup`` flow (``core.setup``) always runs the base steps below.
A box adds extra steps as ``/box/wizard/<step>.yaml`` (form schema, optional
``validate()`` hook) listed in ``box.yaml`` under ``wizard``.
"""

BASE_STEPS: tuple[str, ...] = ("root_account", "model", "connectors", "theme", "self_test")
