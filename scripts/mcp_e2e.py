#!/usr/bin/env python3
"""CI MCP e2e: official SDK client, all 3 modes, stub LLM, fake SMTP. No API keys."""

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
    args = parser.parse_args()
    bot = Path(args.bot).resolve()
    name = f"mcp-e2e-{os.getpid()}"
    vol = f"{name}-data"
    smtp = FakeSMTP(host="0.0.0.0").start()
    base = f"http://127.0.0.1:{args.port}"
    mcp_url = f"{base}/mcp"

    def run(cmd: list[str]) -> None:
        subprocess.run(cmd, check=True)

    try:
        run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                name,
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
        wait_health(base, args.timeout)
        http = complete_setup_http(
            base,
            smtp={
                "SMTP_HOST": "host.docker.internal",
                "SMTP_PORT": str(smtp.port),
                "SMTP_FROM": "bot@example.com",
            },
        )
        token = enable_mcp_http(http, mode="read_only", name="e2e")

        names = list_tools(mcp_url, token)
        assert "ask" in names and "search" in names and "list_items" in names, names
        assert "email.send" not in names, names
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
        pending = json.loads(
            call_tool(
                mcp_url,
                token,
                "email.send",
                {"to": "admin@example.com", "subject": "approve-me", "body": "hi"},
            )
        )
        assert pending["status"] == "pending_approval", pending
        assert not smtp.messages
        approve_http(http, pending["id"])  # Admin → Approvals (session + CSRF)
        deadline = time.time() + 5
        while not smtp.messages and time.time() < deadline:
            time.sleep(0.1)
        assert smtp.messages, "fake SMTP did not receive approved mail"
        print("OK write with approval")

        smtp.messages.clear()
        set_mcp_access_http(http, "write_without_approval")
        direct = call_tool(
            mcp_url,
            token,
            "email.send",
            {"to": "admin@example.com", "subject": "direct", "body": "hi"},
        )
        assert "sent" in direct or '"status": "ok"' in direct, direct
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
        subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
        subprocess.run(["docker", "volume", "rm", vol], check=False, capture_output=True)


if __name__ == "__main__":
    raise SystemExit(main())
