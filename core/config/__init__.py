"""The one config loader for the core.

Everything that reads settings, ``VERSION`` or a box manifest goes through this
package, so there is exactly one place that knows where config lives.
"""

from core.config.loader import (
    ManifestError,
    Settings,
    core_satisfies,
    load_manifest,
    load_settings,
    validate_manifest,
)

__all__ = [
    "ManifestError",
    "Settings",
    "core_satisfies",
    "load_manifest",
    "load_settings",
    "validate_manifest",
]
