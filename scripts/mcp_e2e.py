#!/usr/bin/env python3
"""CI MCP e2e: official SDK client, all 3 modes, stub LLM, fake SMTP. No API keys.

Default: starts ``--image`` with Docker. ``--base-url URL`` targets a core that is already
running (e.g. ``uvicorn core.app:app`` with GVS_BOT_DIR / GVS_DATA_DIR set, fresh data dir)
and skips Docker; pass ``--smtp-host 127.0.0.1`` then.

Approval contract (core/services/actions.py): an action in *write with approval* returns
``{"status": "approval_required", "approval_id": …, "id": …}``; the bot admin decides via
POST /chat/approvals/{approval_id}; ``get_request(id)`` reports pending → approved/denied
with the action's ``result``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import httpx2  # noqa: E402

from tests.fakesmtp import FakeSMTP  # noqa: E402
from tests.mcp_helpers import (  # noqa: E402
    approve_http,
    call_tool,
    complete_setup_http,
    enable_mcp_http,
    list_tools,
    set_mcp_access_http,
)

RELAY_PY = """
import socket, sys, threading
up = (sys.argv[1], int(sys.argv[2]))
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("0.0.0.0", 25)); srv.listen(8)
def pipe(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
while True:
    c, _ = srv.accept()
    u = socket.create_connection(up)
    threading.Thread(target=pipe, args=(c, u), daemon=True).start()
    threading.Thread(target=pipe, args=(u, c), daemon=True).start()
"""


def wait_health(url: str, timeout: int) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = httpx2.get(f"{url}/health", timeout=2.0)
            if resp.status_code == 200:
                return
        except httpx2.HTTPError:
            time.sleep(0.5)
    raise SystemExit(f"FAIL /health not 200 within {timeout}s")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="core-bot:local")
    parser.add_argument("--bot", default=str(REPO / "tests" / "fixtures" / "sample-bot"))
    parser.add_argument("--port", type=int, default=18090)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--base-url", default="", help="running core; skips docker")
    parser.add_argument("--smtp-host", default="host.docker.internal")
    args = parser.parse_args()
    bot = Path(args.bot).resolve()
    name = f"mcp-e2e-{os.getpid()}"
    vol = f"{name}-data"
    smtp = FakeSMTP(host="0.0.0.0", starttls=False).start()  # no sign-in: plain relay
    base = args.base_url.rstrip("/") or f"http://127.0.0.1:{args.port}"
    use_docker = not args.base_url
    # trailing slash: /mcp 307-redirects to /mcp/ and both hops count against the
    # 60 requests/minute/token limit (core/services/mcp.py RATE_PER_MINUTE)
    mcp_url = f"{base}/mcp/"

    # email.send runs the SMTP host/port check (ports 465/587/25 only, private hosts only
    # with MAIL_ALLOW_PRIVATE_HOSTS=1). The fake sink listens on a random host port, so a
    # tiny relay (same image, root only to bind :25) shares the core container's network
    # namespace and forwards 127.0.0.1:25 to it; only this e2e container gets the opt-in.
    relay = f"{name}-relay"
    smtp_host, smtp_port = ("127.0.0.1", 25) if use_docker else (args.smtp_host, smtp.port)

    def run(cmd: list[str]) -> None:
        if use_docker:
            subprocess.run(cmd, check=True)

    def request_status(aid: str) -> dict:
        return json.loads(call_tool(mcp_url, token, "get_request", {"id": aid}))

    try:
        run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "-e",
                "MAIL_ALLOW_PRIVATE_HOSTS=1",
                "-p",
                f"127.0.0.1:{args.port}:8080",
                "-v",
                f"{bot}:/bot:ro",
                "-v",
                f"{vol}:/data",
                "--add-host=host.docker.internal:host-gateway",
                args.image,
            ]
        )
        gateway = (
            subprocess.run(
                ["docker", "network", "inspect", "bridge", "-f",
                 "{{(index .IPAM.Config 0).Gateway}}"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            if use_docker
            else ""
        )  # fmt: skip
        run(
            [
                "docker", "run", "-d", "--name", relay, "--network", f"container:{name}",
                "--user", "0", "--entrypoint", "python", args.image, "-c", RELAY_PY,
                gateway, str(smtp.port),
            ]
        )  # fmt: skip
        wait_health(base, args.timeout)
        http = complete_setup_http(
            base,
            smtp={
                "SMTP_HOST": smtp_host,
                "SMTP_PORT": str(smtp_port),
                "SMTP_FROM": "bot@example.com",
            },
        )
        token = enable_mcp_http(http, mode="read_only", name="e2e")

        names = list_tools(mcp_url, token)
        assert "ask" in names and "search" in names and "list_items" in names, names
        assert "email.send" not in names, names
        assert "get_request" not in names, names  # write modes only
        asked = call_tool(mcp_url, token, "ask", {"text": "ping"})
        assert "(stub)" in asked or "ping" in asked, asked
        hidden = call_tool(
            mcp_url,
            token,
            "email.send",
            {"to": "admin@example.com", "subject": "no", "body": "x"},
        )
        assert "hidden" in hidden or "not available" in hidden, hidden
        print("OK read only")

        set_mcp_access_http(http, "write_with_approval")
        names = list_tools(mcp_url, token)
        assert "email.send" in names and "get_request" in names, names
        assert "approvals.approve" not in names, names  # deciding needs write_without_approval
        pending = json.loads(
            call_tool(
                mcp_url,
                token,
                "email.send",
                {"to": "admin@example.com", "subject": "approve-me", "body": "hi"},
            )
        )
        assert pending["status"] == "approval_required", pending
        aid = pending["approval_id"]
        assert aid and pending["id"] == aid and pending["tool"] == "email.send", pending
        assert request_status(aid)["status"] == "pending"
        assert not smtp.messages
        approve_http(http, aid)  # bot admin decides: POST /chat/approvals/{aid} (session + CSRF)
        deadline = time.time() + 5
        status = request_status(aid)
        while status["status"] == "pending" and time.time() < deadline:
            time.sleep(0.1)
            status = request_status(aid)
        assert status["status"] == "approved", status
        assert status["id"] == aid and status["result"], status
        assert not status["result"].startswith("error:"), status
        deadline = time.time() + 5
        while not smtp.messages and time.time() < deadline:
            time.sleep(0.1)
        assert smtp.messages, "fake SMTP did not receive approved mail"
        smtp.messages.clear()
        second = json.loads(
            call_tool(
                mcp_url,
                token,
                "email.send",
                {"to": "admin@example.com", "subject": "deny-me", "body": "no"},
            )
        )
        assert second["status"] == "approval_required", second
        approve_http(http, second["approval_id"], "deny")
        denied = request_status(second["approval_id"])
        assert denied["status"] == "denied", denied
        assert not smtp.messages, "denied mail was sent"
        print("OK write with approval")

        smtp.messages.clear()
        set_mcp_access_http(http, "write_without_approval")
        direct = call_tool(
            mcp_url,
            token,
            "email.send",
            {"to": "admin@example.com", "subject": "direct", "body": "hi"},
        )
        assert json.loads(direct)["status"] == "ok", direct
        deadline = time.time() + 5
        while not smtp.messages and time.time() < deadline:
            time.sleep(0.1)
        assert smtp.messages, "fake SMTP did not receive direct mail"
        refused = call_tool(
            mcp_url,
            token,
            "email.send",
            {"to": "other@example.com", "subject": "nope", "body": "x"},
        )
        assert "allowlist" in refused, refused
        print("OK write without approval")

        page = http.get("/admin?tab=mcp").text
        tid = re.findall(r"data-token-id=([0-9a-f]+)", page)[0]
        http.post(
            f"/admin/mcp/tokens/{tid}/revoke",
            data={"csrf": http.cookies.get("gvs_csrf") or ""},
        ).raise_for_status()
        try:
            list_tools(mcp_url, token)
        except Exception as exc:
            print(f"OK revoked token failed: {type(exc).__name__}")
        else:
            raise SystemExit("FAIL revoked token still listed tools")
        http.close()
        print("OK mcp-e2e all 3 modes")
        return 0
    finally:
        smtp.close()
        if use_docker:
            for c in (relay, name):
                subprocess.run(["docker", "rm", "-f", c], check=False, capture_output=True)
            subprocess.run(["docker", "volume", "rm", vol], check=False, capture_output=True)


if __name__ == "__main__":
    raise SystemExit(main())
