"""First-boot setup: a core flow every bot goes through before anything else."""

from core.setup.middleware import EXEMPT_PATHS, EXEMPT_PREFIXES, SetupRedirectMiddleware
from core.setup.routes import router, setup_steps

__all__ = ["EXEMPT_PATHS", "EXEMPT_PREFIXES", "SetupRedirectMiddleware", "router", "setup_steps"]
