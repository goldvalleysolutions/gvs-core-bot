"""Network safety for mail servers: verified TLS, allowed ports, no internal addresses.

Every IMAP/SMTP connection that can carry a password goes through here:

* :func:`ssl_context` is a verified default context (certificate + host name checked).
* :func:`resolve` refuses a port outside :data:`IMAP_PORTS` / :data:`SMTP_PORTS` (plus
  ``MAIL_EXTRA_PORTS``) and a host
  that resolves to loopback, link-local, private, unique-local, multicast, reserved or a
  cloud metadata address (embedded IPv4 in mapped/6to4/NAT64/Teredo
  addresses is unwrapped first). Self-hosted LAN mail is legitimate: set the env opt-in
  ``MAIL_ALLOW_PRIVATE_HOSTS=1`` to allow private/loopback addresses (link-local
  169.254/16 + fe80::/10 and metadata addresses always stay refused). The connection is
  pinned to the checked address (no DNS rebinding).

Errors are deliberately coarse ("not allowed" / "couldn't connect") so a probe learns nothing.
"""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import os
import smtplib
import socket
import ssl
from typing import Any

IMAP_PORTS = frozenset({993, 143})
SMTP_PORTS = frozenset({465, 587, 25})
# Always refused, even with the private opt-in: link-local (all of 169.254/16 incl. AWS/GCP
# 169.254.169.254 and ECS 169.254.170.2; fe80::/10) and cloud metadata endpoints.
ALWAYS_BLOCKED = (
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("100.100.100.200/32"),  # Alibaba Cloud metadata
    ipaddress.ip_network("fd00:ec2::254/128"),  # AWS IPv6 metadata
)
METADATA = frozenset(
    {ipaddress.ip_address("169.254.169.254"), ipaddress.ip_address("fd00:ec2::254")}
)
NAT64 = ipaddress.ip_network("64:ff9b::/96")
UNIQUE_LOCAL = ipaddress.ip_network("fc00::/7")
SHARED = ipaddress.ip_network("100.64.0.0/10")  # carrier-grade NAT
ALLOW_PRIVATE_ENV = "MAIL_ALLOW_PRIVATE_HOSTS"
EXTRA_PORTS_ENV = "MAIL_EXTRA_PORTS"
_log = logging.getLogger(__name__)


def extra_ports() -> frozenset[int]:
    """Operator opt-in ``MAIL_EXTRA_PORTS=2525,1025``: extra ports for LAN/test relays.

    Strict: only plain integers 1-65535 count; anything else is ignored with a warning
    that names how many entries were dropped, never their raw text. It only ADDS ports;
    address checks and the always-blocked ranges still apply.
    """
    out: set[int] = set()
    bad = 0
    for token in os.environ.get(EXTRA_PORTS_ENV, "").split(","):
        token = token.strip()
        if not token:
            continue
        if token.isascii() and token.isdigit() and len(token) <= 5 and 1 <= int(token) <= 65535:
            out.add(int(token))
        else:
            bad += 1
    if bad:
        _log.warning(
            "%s: ignored %d invalid entr%s", EXTRA_PORTS_ENV, bad, "y" if bad == 1 else "ies"
        )
    return frozenset(out)


class MailTargetRefused(OSError):
    """The mail server address or port is not allowed."""


class TLSRequired(OSError):
    """The server did not offer (or failed) TLS, so the password was not sent."""


def ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def _private_ok() -> bool:
    return os.environ.get(ALLOW_PRIVATE_ENV, "") == "1"


def _embedded(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> list[Any]:
    """``addr`` plus any IPv4 it carries (mapped, 6to4, NAT64, Teredo)."""
    out: list[Any] = [addr]
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped:
            out.append(addr.ipv4_mapped)
        if addr.sixtofour:
            out.append(addr.sixtofour)
        if addr.teredo:
            out.extend(addr.teredo)
        if addr in NAT64:
            out.append(ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF))
    return out


def _one_allowed(addr: Any) -> bool:
    if any(addr in net for net in ALWAYS_BLOCKED if net.version == addr.version):
        return False
    if addr in METADATA or addr.is_multicast or addr.is_unspecified or addr.is_reserved:
        return False
    internal = (
        addr.is_loopback
        or addr.is_link_local
        or addr.is_private
        or (addr.version == 6 and addr in UNIQUE_LOCAL)
        or (addr.version == 4 and addr in SHARED)
    )
    return not internal or _private_ok()


def address_allowed(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    return all(_one_allowed(a) for a in _embedded(addr))


def resolve(host: str, port: int, kind: str) -> str:
    """The checked IP to connect to for ``host:port``; raises :class:`MailTargetRefused`."""
    ports = IMAP_PORTS if kind == "imap" else SMTP_PORTS
    if not host or (port not in ports and port not in extra_ports()):
        raise MailTargetRefused("not allowed")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise OSError("couldn't connect") from exc
    ips = [str(info[4][0]) for info in infos]
    if not ips or not all(address_allowed(ip) for ip in ips):
        raise MailTargetRefused("not allowed")
    return ips[0]


class _PinnedSMTP(smtplib.SMTP):
    def __init__(self, host: str, ip: str, port: int, timeout: float) -> None:
        self._ip = ip
        super().__init__(host, port, timeout=timeout)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return socket.create_connection((self._ip or host, port), timeout, self.source_address)


class _PinnedSMTPSSL(smtplib.SMTP_SSL):
    def __init__(self, host: str, ip: str, port: int, timeout: float) -> None:
        self._ip = ip
        super().__init__(host, port, timeout=timeout, context=ssl_context())

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        sock = socket.create_connection((self._ip or host, port), timeout, self.source_address)
        return self.context.wrap_socket(sock, server_hostname=self._host)


def smtp_open(
    host: str, port: int, timeout: float = 10, *, require_tls: bool = True, check: bool = True
) -> smtplib.SMTP:
    """An SMTP client after EHLO, on TLS: implicit on 465, else STARTTLS that must succeed.

    ``require_tls=False`` (only for an unauthenticated relay, no password at all) still uses
    STARTTLS when offered and never swallows its failure. ``check`` applies :func:`resolve`.
    """
    ip = resolve(host, port, "smtp") if check else ""
    client: smtplib.SMTP
    if port == 465:
        client = _PinnedSMTPSSL(host, ip, port, timeout)
        client.ehlo()
        return client
    client = _PinnedSMTP(host, ip, port, timeout)
    try:
        client.ehlo()
        if client.has_extn("starttls"):
            client.starttls(context=ssl_context())  # raises on failure: never swallowed
            client.ehlo()
        elif require_tls:
            raise TLSRequired("the server does not offer STARTTLS")
    except Exception:
        with contextlib.suppress(Exception):
            client.close()
        raise
    return client
