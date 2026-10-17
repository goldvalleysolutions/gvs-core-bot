"""First-boot setup: a core flow every box goes through before anything else.

When ``/data`` has no configuration yet, every route except ``/health`` and static
assets redirects to ``/setup``. There the user (1) creates the root password, (2) picks
the LLM provider and model, (3) enters its API key, and (4) enters the tool credentials
that the box's ``box.yaml`` declares under ``connectors``, then any box-specific steps
listed under ``wizard``, and ends with a self-test. The screen is named and themed for the
box. Keys are stored only in ``/data/secrets.enc``, encrypted at rest with a per-box key
(``/data/keys/master.key``, mode 0600), write-only and masked in the UI.

PR 1: redirect middleware + a placeholder ``/setup`` page. PR 2: the forms, the
encrypted key store and the self-test.
"""

from core.setup.middleware import EXEMPT_PATHS, EXEMPT_PREFIXES, SetupRedirectMiddleware
from core.setup.routes import router, setup_steps

__all__ = ["EXEMPT_PATHS", "EXEMPT_PREFIXES", "SetupRedirectMiddleware", "router", "setup_steps"]
