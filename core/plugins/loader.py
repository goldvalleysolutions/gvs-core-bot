"""Placeholder for the plugin loader (PR 2).

Order at startup: validate ``box.yaml`` (``core.config``), check the core pin, register
tools, services, connectors, wizard steps and admin panels. Any failure stops startup
with a clear message.
"""

LOAD_ORDER: tuple[str, ...] = ("tools", "services", "connectors", "wizard", "admin_panels")
