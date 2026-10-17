"""Admin-panel contract (placeholder; PR 2).

``/box/admin/<panel>.yaml`` lists fields and ``level: box_admin|root``; listed in
``box.yaml`` under ``admin_panels`` and rendered by the core admin UI.
"""

LEVELS: tuple[str, ...] = ("box_admin", "root")
