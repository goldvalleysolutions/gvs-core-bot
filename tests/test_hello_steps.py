"""AC-13 Hello in a Box walkthrough: steps 1-9 (stub, fake SMTP, official MCP client)."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

from core.admin.roles import GVS_PATHS
from core.auth.token import load_private_key, sign_token
from tests.conftest import HELLO, TEST_KEY, app_client, complete_setup, html_post
from tests.fakesmtp import FakeSMTP
from tests.mcp_helpers import call_tool, complete_setup_http, enable_mcp_http, list_tools, serve_box


def test_hello_eight_steps(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        data = tmp_path / "data"
        client = app_client(HELLO, data)
        complete_setup(
            client,
            smtp={
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(smtp.port),
                "SMTP_FROM": "box@example.com",
            },
        )
        home = client.get("/")
        assert home.status_code == 200
        assert "Hello in a Box" in home.text
        assert "Powered by Gold Valley Solutions" in home.text

        clock = client.post("/api/ask", json={"text": "CALL clock.now {}"})
        assert clock.status_code == 200
        logs = client.app.state.store.activity()
        assert any(
            r["action"] == "tool_call" and "clock.now" in r["detail"] and "ok" in r["detail"]
            for r in logs
        )

        # Fresh clients (no gvs_uid cookie) share the "visitor" memory key.
        mem = app_client(HELLO, data)
        mem.post("/api/ask", json={"text": "I'm Mike"})
        restarted = app_client(HELLO, data)
        name = restarted.post("/api/ask", json={"text": "What's my name?"})
        assert "Mike" in name.json()["text"]

        restarted.post(
            "/api/ask",
            json={
                "text": (
                    'CALL email.send {"to":"admin@example.com",'
                    '"subject":"pastry","body":"restocked"}'
                )
            },
        )
        assert smtp.messages, "fake SMTP must receive the message"
        assert any(
            r["action"] == "email.send" and "pastry" in r["detail"]
            for r in restarted.app.state.store.activity()
        )

        blocked = restarted.post("/api/ask", json={"text": "CALL web.browse {}"})
        assert blocked.json()["blocked"] is True
        assert any(
            r["action"] == "tool_call" and "not_allowed" in r["detail"]
            for r in restarted.app.state.store.activity()
        )

        token = sign_token(
            load_private_key(TEST_KEY),
            restarted.app.state.store.box_id,
            secrets.token_urlsafe(8),
        )
        assert restarted.get(f"/gvs/login?token={token}").status_code == 303
        role_page = restarted.get("/gvs/role")
        assert role_page.status_code == 200
        saved = html_post(
            restarted,
            "/gvs/role",
            {"text": "You are Maple, a maple-syrup greeter. You do not browse the web."},
        )
        assert saved.status_code == 303
        who = restarted.post("/api/ask", json={"text": "who are you?"})
        assert "Maple" in who.json()["text"]

        admin = app_client(HELLO, data)
        login = html_post(admin, "/admin/login", {"username": "admin", "password": "secret12"})
        assert login.status_code == 303
        for path in GVS_PATHS:
            if path == "/gvs/login":
                continue
            resp = admin.get(path)
            assert resp.status_code == 404, path
            assert "Hello in a Box" in resp.text

        html_post(
            admin,
            "/admin/settings",
            {
                "provider": "openai_compat",
                "model": "gpt-4o-mini",
                "api_key": "sk-not-a-real-key",
            },
        )
        settings = admin.get("/admin").text
        assert "sk-not-a-real-key" not in settings
        html_post(admin, "/admin/settings", {"provider": "stub", "model": "stub"})
        ping = admin.post("/api/ask", json={"text": "ping"})
        assert "(stub)" in ping.json()["text"]
        provider = json.loads(admin.get("/health").text)["model"]["provider"]
        assert provider in {"stub", "openai_compat"}
    finally:
        smtp.close()


def test_hello_step_9_mcp(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        with serve_box(HELLO, tmp_path / "data") as (_app, base):
            http = complete_setup_http(
                base,
                smtp={
                    "SMTP_HOST": "127.0.0.1",
                    "SMTP_PORT": str(smtp.port),
                    "SMTP_FROM": "box@example.com",
                },
            )
            assert http.get("/mcp").status_code == 404
            token = enable_mcp_http(http, mode="read_only", name="hello")
            names = list_tools(f"{base}/mcp", token)
            assert "ask" in names and "search" in names and "list_items" in names, names
            assert "email.send" not in names, names
            asked = call_tool(f"{base}/mcp", token, "ask", {"text": "ping"})
            assert "(stub)" in asked or "ping" in asked, asked
            http.post("/api/admin/mcp", json={"mode": "write_with_approval"}).raise_for_status()
            pending = json.loads(
                call_tool(
                    f"{base}/mcp",
                    token,
                    "email.send",
                    {"to": "admin@example.com", "subject": "pastry", "body": "restocked"},
                )
            )
            assert pending["status"] == "pending_approval", pending
            assert not smtp.messages
            done = http.post(f"/api/approvals/{pending['id']}/approve").json()
            assert done["status"] == "approved", done
            assert smtp.messages, "fake SMTP must receive the approved send"
            http.close()
    finally:
        smtp.close()
