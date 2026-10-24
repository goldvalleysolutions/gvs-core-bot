"""Front Desk in a Box: rebuild on core (safety gate, tickets, README, MCP)."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from core.admin.roles import GVS_PATHS
from core.config import load_manifest
from core.config.lint import main as lint_main
from core.tools.builtins import EmailRefused, email_send
from tests.conftest import FRONT, REPO, app_client, complete_setup, html_post
from tests.fakesmtp import FakeSMTP
from tests.mcp_helpers import call_tool, complete_setup_http, enable_mcp_http, list_tools, serve_box
from tests.test_hello_box import TEMPLATE_HEADINGS

GOLD = "#EDAA4B"


def _load(rel: str) -> Any:
    path = FRONT / rel
    spec = importlib.util.spec_from_file_location(f"fd_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_front_desk_readme_follows_template() -> None:
    text = (FRONT / "README.md").read_text()
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]
    pos = 0
    for need in TEMPLATE_HEADINGS:
        assert need in headings[pos:], (need, headings)
        pos = headings.index(need, pos) + 1
    assert "# Front Desk in a Box" in text
    assert "docker run" in text
    assert "goldvalleysolutions/front-desk-in-a-box" in text
    assert "$25" in text
    assert "15 chats/day" in text
    assert "Estimated monthly cost" in text
    assert "| Light" in text or "| Light " in text
    assert "goldvalleysolutions.com" in text
    assert "Powered by Gold Valley Solutions" in text
    assert "Apache" in text
    assert "Twilio" in text or "twilio" in text
    assert "/r/front-desk/" in text


def test_front_desk_manifest_and_copy_only_dockerfile() -> None:
    assert FRONT.is_dir()
    manifest = load_manifest(FRONT, core_version="0.1.0")
    assert manifest["slug"] == "front-desk"
    assert manifest["name"] == "Front Desk in a Box"
    assert manifest["core"] == "0.1"
    assert manifest["tools_allowed"] == [
        "clock.now",
        "notes",
        "email.send",
        "safety.classify",
        "tickets.create",
        "tickets.list",
        "tickets.get",
    ]
    joined = " ".join(manifest["tools_allowed"])
    assert "web" not in joined
    assert "browse" not in joined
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
    assert manifest["wizard"] == ["property"]
    assert manifest["services"] == "services/"
    assert manifest["mcp"]["expose"] == [
        "ask",
        "search",
        "list_items",
        "safety.classify",
        "tickets.list",
        "tickets.get",
        "tickets.create",
        "email.send",
    ]
    assert manifest["cost"]["runs"] == "15 chats/day"
    assert manifest["cost"]["turns_per_chat"] == 6
    assert lint_main([str(FRONT)]) == 0

    dockerfile = (FRONT / "Dockerfile").read_text()
    assert re.search(r"^ARG CORE=0\.1$", dockerfile, re.M)
    assert re.search(r"^ARG CORE_IMAGE=gvs-box-base:\$\{CORE\}$", dockerfile, re.M)
    assert re.search(r"^FROM \$\{CORE_IMAGE\}$", dockerfile, re.M)
    assert re.search(r"^COPY boxes/front-desk/ /box/$", dockerfile, re.M)
    assert not re.search(r"^RUN ", dockerfile, re.M)
    assert not re.search(r"^FROM .*:latest", dockerfile, re.M)
    assert "sk-ant" not in dockerfile.lower()
    assert "sk-or-" not in dockerfile.lower()
    assert {p.name for p in (FRONT / "tools").glob("*.py")} == {"safety.py", "tickets.py"}
    assert (FRONT / "wizard" / "property.yaml").is_file()
    assert (FRONT / "admin" / "desk.yaml").is_file()
    assert not (FRONT / "skills" / "starter" / "SKILL.md").exists()


def test_front_desk_role_skill_demo_and_theme() -> None:
    role = (FRONT / "role.md").read_text()
    assert "Front Desk" in role
    assert "safety.classify" in role
    assert "tickets.create" in role
    assert "email.send" in role
    assert re.search(r"twilio|sms|voice", role, re.I)
    skill = (FRONT / "skills" / "intake" / "SKILL.md").read_text()
    assert "intake" in skill.lower()
    assert "emergency" in skill.lower()
    demo = yaml.safe_load((FRONT / "demo" / "scenario.yaml").read_text())
    ids = [step["id"] for step in demo["steps"]]
    for need in ("setup", "emergency", "urgent", "status", "web", "admin_404", "mcp"):
        assert need in ids, (need, ids)
    theme = (FRONT / "theme.yaml").read_text()
    assert "Front Desk in a Box" in theme
    assert GOLD in theme


def test_front_desk_no_secrets_or_phone_provider() -> None:
    blob = "\n".join(
        path.read_text(encoding="utf-8")
        for path in FRONT.rglob("*")
        if path.is_file() and path.suffix.lower() in {".md", ".yaml", ".yml", "", ".py", ".txt"}
    )
    assert "sk-ant-" not in blob
    assert "sk-or-" not in blob
    assert "AKIA" not in blob
    assert "BEGIN OPENSSH PRIVATE KEY" not in blob
    assert "TWILIO_AUTH_TOKEN" not in blob
    assert "TWILIO_ACCOUNT_SID" not in blob
    manifest = yaml.safe_load((FRONT / "box.yaml").read_text())
    assert "twilio" not in manifest["connectors"]
    assert "voice" not in manifest["connectors"]


def test_safety_gate_emergency_urgent_and_unsure() -> None:
    safety = _load("tools/safety.py")
    cases = [
        ("I smell gas in my kitchen", "EMERGENCY", True),
        ("Huele a gas en la cocina", "EMERGENCY", True),
        ("There is smoke in the hallway", "EMERGENCY", True),
        ("The carbon monoxide alarm is going off", "EMERGENCY", True),
        ("Sparks from the outlet", "EMERGENCY", True),
        ("Sewage backup in the bathroom", "EMERGENCY", True),
        ("We have no heat tonight", "EMERGENCY", True),
        ("Water is coming through my ceiling!", "EMERGENCY", True),
        ("The unit is flooding", "EMERGENCY", True),
        ("My pipe is leaking", "EMERGENCY", True),
        ("My sink is leaking under the cabinet, I put a bucket under it", "URGENT", False),
        ("Sink leaking under the cabinet, dripping into a bucket", "URGENT", False),
        ("My dishwasher won't drain", "ROUTINE", False),
        ("The hallway light is out", "ROUTINE", False),
    ]
    for text, priority, handoff in cases:
        got = safety.classify(text)
        assert got["priority"] == priority, (text, got)
        assert got["handoff"] is handoff, (text, got)
    assert safety.merge_priority("EMERGENCY", "ROUTINE") == "EMERGENCY"
    assert safety.merge_priority("URGENT", "EMERGENCY") == "EMERGENCY"
    assert safety.merge_priority("ROUTINE", "URGENT") == "URGENT"


def test_front_desk_setup_lane_tickets_and_admin(tmp_path: Path) -> None:
    client = app_client(FRONT, tmp_path / "data")
    fresh = client.get("/setup")
    assert fresh.status_code == 200
    assert "Set up Front Desk in a Box" in fresh.text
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
    assert "Front Desk in a Box" in home.text

    blocked = client.post("/api/ask", json={"text": "CALL web.browse {}"})
    assert blocked.json()["blocked"] is True
    logs = client.app.state.store.activity()
    assert any(r["action"] == "tool_call" and "not_allowed" in r["detail"] for r in logs), logs

    clock = client.post("/api/ask", json={"text": "CALL clock.now {}"})
    assert clock.status_code == 200
    assert clock.json()["blocked"] is False

    classify = client.post(
        "/api/ask",
        json={"text": 'CALL safety.classify {"text":"Water is coming through my ceiling!"}'},
    )
    assert classify.status_code == 200
    assert classify.json()["blocked"] is False

    tickets = _load("tools/tickets.py")
    store = client.app.state.store
    ticket = tickets.create_ticket(
        store,
        summary="Water is coming through my ceiling",
        unit="2A",
        entry_permission="yes",
        priority="ROUTINE",
    )
    assert ticket["priority"] == "EMERGENCY"
    assert ticket["status"] == "HANDED_OFF"
    assert ticket["ticket_number"].startswith("TKT-")
    assert ticket["oncall"]
    assert (tmp_path / "data" / "front-desk" / "tickets.db").is_file()
    assert "box.db" in store.core_files()
    assert "tickets.db" not in store.core_files()

    created = client.post(
        "/api/ask",
        json={
            "text": (
                'CALL tickets.create {"summary":'
                '"sink leaking under the cabinet, dripping into a bucket",'
                '"unit":"3B","entry_permission":"yes"}'
            )
        },
    )
    assert created.status_code == 200
    assert created.json()["blocked"] is False
    assert any(
        r["action"] == "tool_call" and "tickets.create" in r["detail"] and "ok" in r["detail"]
        for r in store.activity()
    )

    urgent = tickets.create_ticket(
        store,
        summary="sink leaking under the cabinet, dripping into a bucket",
        unit="3B",
        entry_permission="yes",
    )
    assert urgent["priority"] == "URGENT"
    assert urgent["status"] == "OPEN"
    assert urgent["handoff"] is False

    listed = tickets.list_tickets(store)
    assert any(row["ticket_number"] == ticket["ticket_number"] for row in listed)
    assert tickets.get_ticket(store, ticket["ticket_number"])["priority"] == "EMERGENCY"

    board = client.get("/r/front-desk/")
    assert board.status_code == 200
    assert "Front desk tickets" in board.text
    assert ticket["ticket_number"] in board.text
    assert "Powered by Gold Valley Solutions" in board.text
    api = client.get("/r/front-desk/tickets")
    assert api.status_code == 200
    assert any(row["ticket_number"] == ticket["ticket_number"] for row in api.json()["tickets"])

    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    for path in GVS_PATHS:
        if path == "/gvs/login":
            continue
        resp = client.get(path)
        assert resp.status_code == 404, path
        assert "Front Desk in a Box" in resp.text
    assert client.get("/admin").status_code == 200
    assert "Front desk" in client.get("/admin").text


def test_front_desk_email_send_uses_core_safety(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        client = app_client(FRONT, tmp_path / "data")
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
                    '"subject":"TKT-1001 opened","body":"ceiling leak"}'
                )
            },
        )
        assert smtp.messages, "fake SMTP must receive the message"
        store = client.app.state.store
        with pytest.raises(EmailRefused, match="allowlist"):
            email_send(store, to="other@example.com", subject="nope", body="blocked", actor="admin")
        assert any(
            r["action"] == "email.blocked" and "allowlist" in r["detail"] for r in store.activity()
        )
    finally:
        smtp.close()


def test_front_desk_mcp_read_only_hides_actions(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        with serve_box(FRONT, tmp_path / "data") as (_app, base):
            http = complete_setup_http(
                base,
                smtp={
                    "SMTP_HOST": "127.0.0.1",
                    "SMTP_PORT": str(smtp.port),
                    "SMTP_FROM": "box@example.com",
                },
            )
            assert http.get("/mcp").status_code == 404
            token = enable_mcp_http(http, mode="read_only", name="desk")
            names = list_tools(f"{base}/mcp", token)
            assert "ask" in names and "search" in names and "list_items" in names, names
            assert "safety.classify" in names, names
            assert "tickets.list" in names, names
            assert "tickets.get" in names, names
            assert "tickets.create" not in names, names
            assert "email.send" not in names, names
            asked = call_tool(f"{base}/mcp", token, "ask", {"text": "ping"})
            assert "(stub)" in asked or "ping" in asked, asked
            classified = json.loads(
                call_tool(
                    f"{base}/mcp",
                    token,
                    "safety.classify",
                    {"text": "Water is coming through my ceiling"},
                )
            )
            if "result" in classified:
                classified = json.loads(classified["result"])
            assert classified["priority"] == "EMERGENCY", classified
            http.post("/api/admin/mcp", json={"mode": "write_with_approval"}).raise_for_status()
            pending = json.loads(
                call_tool(
                    f"{base}/mcp",
                    token,
                    "tickets.create",
                    {"summary": "dishwasher won't drain", "unit": "1C"},
                )
            )
            assert pending["status"] == "pending_approval", pending
            done = http.post(f"/api/approvals/{pending['id']}/approve").json()
            assert done["status"] == "approved", done
            listed = json.loads(call_tool(f"{base}/mcp", token, "tickets.list", {}))
            tickets = listed.get("result", listed)
            if isinstance(tickets, str):
                tickets = json.loads(tickets)
            assert tickets["tickets"], tickets
            http.close()
    finally:
        smtp.close()


def test_front_desk_channel_stubs_compile_without_twilio() -> None:
    channels = _load("services/channels.py")
    sms = channels.SmsAdapter()
    voice = channels.VoiceAdapter()
    web = channels.WebChatAdapter()
    msg = web.inbound({"text": "dishwasher won't drain", "sender": "2A"})
    assert msg.channel == "web_chat" and "dishwasher" in msg.text
    assert "not wired" in sms.inbound({}).text
    assert voice.outbound({"ticket_number": "TKT-1001"}) == "voice_stub_not_wired"
    source = (FRONT / "services" / "channels.py").read_text()
    assert "import twilio" not in source
    assert "TWILIO_" not in source


def test_front_desk_ci_extends_hello_without_weakening_credentials() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    release = (REPO / ".github" / "workflows" / "release.yml").read_text()
    makefile = (REPO / "Makefile").read_text()
    assert "lint-box BOX=front-desk" in ci
    assert "front-desk-steps" in ci
    assert "BOX=front-desk" in ci
    assert "front-desk-in-a-box:local" in ci
    assert "persist-credentials: false" in ci
    for wf in (ci, release):
        checkouts = wf.count("actions/checkout@")
        persist = wf.count("persist-credentials: false")
        assert persist >= checkouts >= 1, (checkouts, persist)
        assert "persist-credentials: true" not in wf
    assert "front-desk-steps:" in makefile
    assert "scripts/front-desk-steps.sh" in makefile
    bake = (REPO / "docker-bake.hcl").read_text()
    assert 'target "front-desk"' in bake
    assert 'CORE_IMAGE = "gvs-box-base"' in bake
    assert 'targets = ["base", "hello"]' in bake
    assert "OPENROUTER" not in ci
    assert "ANTHROPIC_API_KEY" not in ci
    assert "TWILIO" not in ci
