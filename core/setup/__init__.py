"""First-boot setup: a core flow every box goes through before anything else.

When ``/data`` has no configuration yet, every route except ``/health``, OpenAPI
docs and static assets redirects to ``/setup``. The **box admin** (not root) runs
it: (1) creates the box-admin login, (2) picks the LLM provider and model,
(3) enters its API key, (4) enters the tool credentials that the box's
``box.yaml`` declares under ``connectors``, then any box-specific steps listed
under ``wizard``, and ends with a self-test. The screen is named and themed for
the box. Keys are stored encrypted in the one SQLite DB under ``/data``,
write-only and masked in the UI.

Root is ``root-gvs``: held by GVS, invisible to clients, no password; it
authenticates with a GVS-signed short-lived token (``core.auth.token``).

PR 1: redirect middleware + a placeholder ``/setup`` page. PR 2: the forms, the
encrypted store and the self-test.
"""

from core.setup.middleware import EXEMPT_PATHS, EXEMPT_PREFIXES, SetupRedirectMiddleware
from core.setup.routes import router, setup_steps

__all__ = ["EXEMPT_PATHS", "EXEMPT_PREFIXES", "SetupRedirectMiddleware", "router", "setup_steps"]
