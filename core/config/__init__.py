"""The one config loader for the core.

Everything that reads settings, ``VERSION`` or a bot manifest goes through this
package, so there is exactly one place that knows where config lives.
"""

from core.config.loader import (
    DEFAULT_DB_NAME,
    DEFAULT_KEY_NAME,
    DEFAULT_MONTHLY_CAP_USD,
    ManifestError,
    Settings,
    core_satisfies,
    load_manifest,
    load_settings,
    validate_manifest,
)

__all__ = [
    "DEFAULT_DB_NAME",
    "DEFAULT_KEY_NAME",
    "DEFAULT_MONTHLY_CAP_USD",
    "ManifestError",
    "Settings",
    "core_satisfies",
    "load_manifest",
    "load_settings",
    "validate_manifest",
]
