"""Inbox Assistant in a Box: new-box product proof (lane, admin, README, MCP)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from core.admin.roles import GVS_PATHS
from core.config import load_manifest
from core.config.lint import main as lint_main
from core.tools.builtins import EmailRefused, email_send
from tests.conftest import INBOX, REPO, app_client, complete_setup, html_post
from tests.fakesmtp import FakeSMTP
from tests.mcp_helpers import call_tool, complete_setup_http, enable_mcp_http, list_tools, serve_box
from tests.test_hello_box import TEMPLATE_HEADINGS

GOLD = "#EDAA4B"


def test_inbox_assistant_readme_follows_template() -> None:
    text = (INBOX / "README.md").read_text()
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]
    pos = 0
    for need in TEMPLATE_HEADINGS:
        assert need in headings[pos:], (need, headings)
        pos = headings.index(need, pos) + 1
    assert "# Inbox Assistant in a Box" in text
    assert "docker run" in text
    assert "goldvalleysolutions/inbox-assistant-in-a-box" in text
    assert "$25" in text
    assert "10 chats/day" in text
    assert "Estimated monthly cost" in text
    assert "| Light" in text or "| Light " in text
    assert "goldvalleysolutions.com" in text
    assert "Powered by Gold Valley Solutions" in text
    assert "Apache" in text
    assert "IMAP" in text or "imap" in text
    assert "paste" in text.lower()


def test_inbox_assistant_manifest_and_copy_only_dockerfile() -> None:
    assert INBOX.is_dir()
    manifest = load_manifest(INBOX, core_version="0.1.0")
    assert manifest["slug"] == "inbox-assistant"
    assert manifest["name"] == "Inbox Assistant in a Box"
    assert manifest["core"] == "0.1"
    assert manifest["tools_allowed"] == ["clock.now", "notes", "email.send"]
    assert "web" not in " ".join(manifest["tools_allowed"])
    assert "browse" not in " ".join(manifest["tools_allowed"])
    smtp = manifest["connectors"]["smtp"]
    assert smtp["mode"] == "stub"
    assert smtp["secrets"] == [
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "SMTP_FROM",
    ]
    assert list(manifest["connectors"]) == ["smtp"]
    assert manifest["wizard"] == []
    assert manifest["mcp"]["expose"] == ["ask", "search", "list_items", "email.send"]
    assert manifest["cost"]["runs"] == "10 chats/day"
    assert manifest["cost"]["turns_per_chat"] == 4
    assert lint_main([str(INBOX)]) == 0

    dockerfile = (INBOX / "Dockerfile").read_text()
    assert re.search(r"^ARG CORE=0\.1$", dockerfile, re.M)
    assert re.search(r"^ARG CORE_IMAGE=gvs-box-base:\$\{CORE\}$", dockerfile, re.M)
    assert re.search(r"^FROM \$\{CORE_IMAGE\}$", dockerfile, re.M)
    assert re.search(r"^COPY boxes/inbox-assistant/ /box/$", dockerfile, re.M)
    assert not re.search(r"^RUN ", dockerfile, re.M)
    assert not re.search(r"^FROM .*:latest", dockerfile, re.M)
    assert "sk-" not in dockerfile.lower()
    assert list((INBOX / "tools").glob("*.py")) == []
    assert not (INBOX / "wizard").exists()
    assert not (INBOX / "admin").exists()


def test_inbox_assistant_role_skill_demo_and_theme() -> None:
    role = (INBOX / "role.md").read_text()
    assert "Inbox Assistant" in role
    assert "email.send" in role
    assert "clock.now" in role
    assert "notes" in role
    assert re.search(r"imap|pop", role, re.I)
    skill = (INBOX / "skills" / "triage" / "SKILL.md").read_text()
    assert "triage" in skill.lower()
    assert "reply" in skill.lower()
    assert not (INBOX / "skills" / "starter" / "SKILL.md").exists()
    demo = yaml.safe_load((INBOX / "demo" / "scenario.yaml").read_text())
    ids = [step["id"] for step in demo["steps"]]
    for need in ("setup", "clock", "triage", "email", "web", "admin_404", "mcp"):
        assert need in ids, (need, ids)
    theme = (INBOX / "theme.yaml").read_text()
    assert "Inbox Assistant in a Box" in theme
    assert GOLD in theme


def test_inbox_assistant_no_secrets_or_mail_fetch() -> None:
    blob = "\n".join(
        path.read_text(encoding="utf-8")
        for path in INBOX.rglob("*")
        if path.is_file() and path.suffix.lower() in {".md", ".yaml", ".yml", "", ".py", ".txt"}
    )
    assert "sk-ant-" not in blob
    assert "sk-or-" not in blob
    assert "AKIA" not in blob
    assert "BEGIN OPENSSH PRIVATE KEY" not in blob
    assert "IMAP_HOST" not in blob
    assert "POP_HOST" not in blob
    assert "POP3" not in blob.upper()
    manifest = yaml.safe_load((INBOX / "box.yaml").read_text())
    assert "imap" not in manifest["connectors"]
    assert "pop" not in manifest["connectors"]


def test_inbox_assistant_setup_lane_and_admin(tmp_path: Path) -> None:
    client = app_client(INBOX, tmp_path / "data")
    fresh = client.get("/setup")
    assert fresh.status_code == 200
    assert "Set up Inbox Assistant in a Box" in fresh.text
    assert "Powered by Gold Valley Solutions" in fresh.text
    assert "SMTP_HOST" in fresh.text
    assert "Run the self-test" in fresh.text

    complete_setup(client)
    health = client.get("/health").json()
    assert health["setup_complete"] is True
    assert health["model"]["provider"] == "stub"
    assert client.get("/setup").status_code == 303
    home = client.get("/")
    assert home.status_code == 200
    assert "Inbox Assistant in a Box" in home.text

    blocked = client.post("/api/ask", json={"text": "CALL web.browse {}"})
    assert blocked.json()["blocked"] is True
    logs = client.app.state.store.activity()
    assert any(r["action"] == "tool_call" and "not_allowed" in r["detail"] for r in logs), logs

    clock = client.post("/api/ask", json={"text": "CALL clock.now {}"})
    assert clock.status_code == 200
    assert clock.json()["blocked"] is False
    notes = client.post("/api/ask", json={"text": 'CALL notes {"text":"follow up Acme"}'})
    assert notes.status_code == 200
    assert any(
        r["action"] == "tool_call" and "notes" in r["detail"] and "ok" in r["detail"]
        for r in client.app.state.store.activity()
    )

    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    for path in GVS_PATHS:
        if path == "/gvs/login":
            continue
        resp = client.get(path)
        assert resp.status_code == 404, path
        assert "Inbox Assistant in a Box" in resp.text
    assert client.get("/admin").status_code == 200


def test_inbox_assistant_email_send_uses_core_safety(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        client = app_client(INBOX, tmp_path / "data")
        complete_setup(
            client,
            smtp={
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(smtp.port),
                "SMTP_FROM": "box@example.com",
            },
        )
        client.post(
            "/api/ask",
            json={
                "text": (
                    'CALL email.send {"to":"admin@example.com",'
                    '"subject":"Re: invoice","body":"draft reply"}'
                )
            },
        )
        assert smtp.messages, "fake SMTP must receive the message"
        assert any(
            r["action"] == "email.send" and "invoice" in r["detail"]
            for r in client.app.state.store.activity()
        )
        store = client.app.state.store
        with pytest.raises(EmailRefused, match="allowlist"):
            email_send(store, to="other@example.com", subject="nope", body="blocked", actor="admin")
        assert any(
            r["action"] == "email.blocked" and "allowlist" in r["detail"] for r in store.activity()
        )
    finally:
        smtp.close()


def test_inbox_assistant_mcp_read_only_hides_send(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        with serve_box(INBOX, tmp_path / "data") as (_app, base):
            http = complete_setup_http(
                base,
                smtp={
                    "SMTP_HOST": "127.0.0.1",
                    "SMTP_PORT": str(smtp.port),
                    "SMTP_FROM": "box@example.com",
                },
            )
            assert http.get("/mcp").status_code == 404
            token = enable_mcp_http(http, mode="read_only", name="inbox")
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
                    {"to": "admin@example.com", "subject": "invoice", "body": "draft reply"},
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


def test_inbox_assistant_ci_extends_hello_without_weakening_credentials() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    release = (REPO / ".github" / "workflows" / "release.yml").read_text()
    makefile = (REPO / "Makefile").read_text()
    assert "lint-box BOX=inbox-assistant" in ci
    assert "inbox-assistant-steps" in ci
    assert "BOX=inbox-assistant" in ci
    assert "inbox-assistant-in-a-box:local" in ci
    assert "persist-credentials: false" in ci
    for wf in (ci, release):
        checkouts = wf.count("actions/checkout@")
        persist = wf.count("persist-credentials: false")
        assert persist >= checkouts >= 1, (checkouts, persist)
        assert "persist-credentials: true" not in wf
    assert "inbox-assistant-steps:" in makefile
    assert "scripts/inbox-assistant-steps.sh" in makefile
    bake = (REPO / "docker-bake.hcl").read_text()
    assert 'target "inbox-assistant"' in bake
    assert 'CORE_IMAGE = "gvs-box-base"' in bake
    assert 'targets = ["base", "hello"]' in bake
    assert "OPENROUTER" not in ci
    assert "ANTHROPIC_API_KEY" not in ci
