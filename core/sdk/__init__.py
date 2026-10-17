"""Extension-point contracts: the only core API a role may use.

A role image adds files under ``/box``; the plugin loader (``core.plugins``) reads
``/box/box.yaml`` and registers each of these. A change to a contract here needs a
minor (new point) or major (breaking) core version bump.

| Point        | Role adds                | Contract module            |
|--------------|--------------------------|----------------------------|
| Tools        | ``/box/tools/*.py``      | ``core.sdk.tool``          |
| Services     | ``/box/services/*.py``   | ``core.sdk.service``       |
| Connectors   | ``/box/connectors/*.py`` | ``core.sdk.connector``     |
| Wizard steps | ``/box/wizard/*.yaml``   | ``core.sdk.wizard``        |
| Admin panels | ``/box/admin/*.yaml``    | ``core.sdk.admin_panel``   |
"""

from core.sdk.tool import ENTRY_POINT_GROUP, tool

__all__ = ["ENTRY_POINT_GROUP", "tool"]
