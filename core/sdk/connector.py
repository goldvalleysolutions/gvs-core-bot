"""Connector contract (placeholder; PR 2).

A module in ``/box/connectors/`` subclasses ``Connector`` with a stub and a live mode.
Credentials are secret names in ``box.yaml``; values come from the encrypted ``/data/secrets.enc``.
"""

from __future__ import annotations

MODES: tuple[str, ...] = ("stub", "live")


class Connector:
    name: str = ""
    mode: str = "stub"
