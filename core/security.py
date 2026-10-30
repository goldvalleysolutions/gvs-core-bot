"""Security headers and cookie hardening for every response (pure ASGI, SSE-safe).

* HTTPS is the request scheme (uvicorn already applies ``--proxy-headers`` for its
  ``--forwarded-allow-ips``), or ``X-Forwarded-Proto: https`` from a peer listed in
  ``GVS_TRUSTED_PROXIES`` (comma-separated IPs; default ``127.0.0.1,::1``). Any other
  peer's ``X-Forwarded-Proto`` is ignored.
* On HTTPS: every ``Set-Cookie`` gets ``Secure`` and responses carry HSTS.
* Always: CSP (self only, no inline script), frame-ancestors none + X-Frame-Options
  DENY, Referrer-Policy strict-origin-when-cross-origin, X-Content-Type-Options nosniff.
"""

from __future__ import annotations

import os
from typing import Any

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
HSTS = "max-age=31536000; includeSubDomains"
BASE_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"content-security-policy", CSP.encode()),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"x-content-type-options", b"nosniff"),
)


def trusted_proxies() -> frozenset[str]:
    raw = os.environ.get("GVS_TRUSTED_PROXIES", "127.0.0.1,::1")
    return frozenset(p.strip() for p in raw.split(",") if p.strip())


def is_https(scope: dict[str, Any]) -> bool:
    if scope.get("scheme") in ("https", "wss"):
        return True
    client = scope.get("client") or ("", 0)
    if client[0] not in trusted_proxies():
        return False
    for key, value in scope.get("headers") or []:
        if key == b"x-forwarded-proto":
            return value.decode("latin-1").split(",")[0].strip().lower() == "https"
    return False


def client_ip(scope: dict[str, Any]) -> str:
    """The peer, or the first ``X-Forwarded-For`` hop when the peer is a trusted proxy."""
    client = (scope.get("client") or ("", 0))[0] or ""
    if client in trusted_proxies():
        for key, value in scope.get("headers") or []:
            if key == b"x-forwarded-for":
                first = value.decode("latin-1").split(",")[0].strip()
                if first:
                    return first
    return client


class SecurityHeadersMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        https = is_https(scope)

        async def wrapped(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = []
                for key, value in message.get("headers") or []:
                    if https and key.lower() == b"set-cookie" and b"secure" not in value.lower():
                        value = value + b"; Secure"
                    headers.append((key, value))
                present = {k.lower() for k, _ in headers}
                headers += [(k, v) for k, v in BASE_HEADERS if k not in present]
                if https:
                    headers.append((b"strict-transport-security", HSTS.encode()))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, wrapped)
