"""Helpers for MCP tests: enable tokens, talk to a live bot, official SDK client."""

from __future__ import annotations

import asyncio
import html as html_lib
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx2
import uvicorn
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from core.app import create_app
from tests.conftest import (
    NEW_TOKEN_RE,
    admin_login,
    issue_mcp_token,
    make_settings,
    set_mcp_access,
)


def complete_setup_http(
    base: str,
    email: str = "admin@example.com",
    smtp: dict[str, str] | None = None,
) -> httpx2.Client:
    client = httpx2.Client(base_url=base, follow_redirects=True, timeout=30.0)
    client.get("/setup")

    def post(path: str, data: dict[str, str]) -> httpx2.Response:
        payload = dict(data)
        payload["csrf"] = client.cookies.get("gvs_csrf") or ""
        return client.post(path, data=payload)

    post(
        "/setup",
        {"step": "bot_admin", "username": "admin", "password": "secret12-long", "email": email},
    )
    post("/setup", {"step": "model", "provider": "stub", "model": "stub", "spend_cap": "25"})
    payload = {"step": "connectors"}
    if smtp:
        payload.update(smtp)
    post("/setup", payload)
    page = client.get("/setup")
    if "value=wizard" in page.text:
        wiz = {"step": "wizard"}
        if "wiz_hours" in page.text:
            wiz["wiz_hours"] = "7:00-15:00"
        if "wiz_property" in page.text:
            wiz["wiz_property"] = "Maple Court Apartments"
        if "wiz_oncall" in page.text:
            wiz["wiz_oncall"] = "555-0140"
        post("/setup", wiz)
    post("/setup", {"step": "self_test"})
    return client


def enable_mcp_http(client: httpx2.Client, mode: str = "read_only", name: str = "ci") -> str:
    client.get("/admin/login")
    csrf = client.cookies.get("gvs_csrf") or ""
    client.post(
        "/admin/login",
        data={"username": "admin", "password": "secret12-long", "csrf": csrf},
    )
    set_mcp_access_http(client, mode)
    return issue_token_http(client, name)


def _form_http(client: httpx2.Client, path: str, data: dict[str, str]) -> httpx2.Response:
    payload = dict(data)
    payload["csrf"] = client.cookies.get("gvs_csrf") or ""
    resp = client.post(path, data=payload)
    resp.raise_for_status()
    return resp


def set_mcp_access_http(client: httpx2.Client, access: str) -> None:
    _form_http(client, "/admin/mcp", {"access": access})


def issue_token_http(client: httpx2.Client, name: str = "ci", scope: str = "") -> str:
    resp = _form_http(client, "/admin/mcp/tokens", {"name": name, "scope": scope, "days": "90"})
    found = NEW_TOKEN_RE.search(resp.text)
    assert found, "no one-time token in the response"
    token = html_lib.unescape(found.group(1))
    assert token.startswith("mcp_")
    return token


def approve_http(client: httpx2.Client, aid: str, verdict: str = "approve") -> None:
    """Decide like the inline chat card does (bot admin session + CSRF)."""
    decision = "deny" if verdict in ("deny", "reject") else "approve"
    _form_http(client, f"/chat/approvals/{aid}", {"decision": decision})


def enable_mcp(client: TestClient, mode: str = "read_only", name: str = "ci") -> str:
    admin_login(client)
    assert set_mcp_access(client, mode).status_code in (200, 303)
    token = issue_mcp_token(client, name)
    assert token.startswith("mcp_")
    return token


def text_of(result: Any) -> str:
    parts = [getattr(c, "text", "") for c in (result.content or [])]
    return "\n".join(p for p in parts if p)


async def mcp_call(url: str, token: str, name: str, arguments: dict[str, Any] | None = None) -> Any:
    async with (
        httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx2.Timeout(30.0, read=60.0),
        ) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        return await client.call_tool(name, arguments or {})


async def mcp_list(url: str, token: str) -> list[str]:
    async with (
        httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx2.Timeout(30.0, read=60.0),
        ) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        listed = await client.list_tools()
        return [t.name for t in listed.tools]


def list_tools(url: str, token: str) -> list[str]:
    return asyncio.run(mcp_list(url, token))


def call_tool(url: str, token: str, name: str, arguments: dict[str, Any] | None = None) -> str:
    return text_of(asyncio.run(mcp_call(url, token, name, arguments)))


@contextmanager
def serve_bot(bot_dir: Path, data_dir: Path) -> Iterator[tuple[Any, str]]:
    app = create_app(make_settings(bot_dir, data_dir))
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.05)
    try:
        yield app, f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=8)
