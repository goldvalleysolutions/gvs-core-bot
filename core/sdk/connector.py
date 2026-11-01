"""Connector contract.

A connector has a ``stub`` mode (fixtures, no network; CI and demos) and a ``live``
mode. Credentials are secret names in ``bot.yaml``; values live encrypted in the one
SQLite DB under ``/data``. Core ships the read-only IMAP connector
(``core.tools.imap.ImapConnector``); a bot may add its own in ``/bot/connectors/``.
Anything a connector returns from outside (mail, web pages) is untrusted: register the
tool that returns it with ``untrusted=True`` so the agent tags it (``core.tools.untrusted``).
"""

from __future__ import annotations

MODES: tuple[str, ...] = ("stub", "live")


class Connector:
    name: str = ""
    mode: str = "stub"
