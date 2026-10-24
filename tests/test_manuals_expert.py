"""Manuals Expert in a Box: search tool + REST parity (architecture §16.4)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from core.admin.roles import GVS_PATHS
from core.config import load_manifest
from core.config.lint import main as lint_main
from core.tools.registry import get_spec
from tests.conftest import MANUALS, REPO, app_client, complete_setup, html_post
from tests.mcp_helpers import call_tool, complete_setup_http, enable_mcp_http, list_tools, serve_box
from tests.test_hello_box import TEMPLATE_HEADINGS

GOLD = "#EDAA4B"
QUERY = "descale espresso"


def test_manuals_expert_readme_follows_template() -> None:
    text = (MANUALS / "README.md").read_text()
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]
    pos = 0
    for need in TEMPLATE_HEADINGS:
        assert need in headings[pos:], (need, headings)
        pos = headings.index(need, pos) + 1
    assert "# Manuals Expert in a Box" in text
    assert "docker run" in text
    assert "goldvalleysolutions/manuals-expert-in-a-box" in text
    assert "$25" in text
    assert "10 chats/day" in text
    assert "Estimated monthly cost" in text
    assert "| Light" in text or "| Light " in text
    assert "goldvalleysolutions.com" in text
    assert "Powered by Gold Valley Solutions" in text
    assert "Apache" in text
    assert "search_manuals" in text
    assert "/r/manuals-expert/search" in text
    assert "/data/manuals-expert" in text


def test_manuals_expert_manifest_and_copy_only_dockerfile() -> None:
    assert MANUALS.is_dir()
    manifest = load_manifest(MANUALS, core_version="0.1.0")
    assert manifest["slug"] == "manuals-expert"
    assert manifest["name"] == "Manuals Expert in a Box"
    assert manifest["core"] == "0.1"
    assert manifest["tools_allowed"] == ["clock.now", "search_manuals"]
    assert "web" not in " ".join(manifest["tools_allowed"])
    assert "browse" not in " ".join(manifest["tools_allowed"])
    assert manifest["connectors"] == {}
    assert manifest["wizard"] == []
    assert manifest["services"] == "services/"
    assert manifest["mcp"]["expose"] == ["ask", "search", "list_items", "search_manuals"]
    assert manifest["cost"]["runs"] == "10 chats/day"
    assert manifest["cost"]["turns_per_chat"] == 4
    assert lint_main([str(MANUALS)]) == 0

    dockerfile = (MANUALS / "Dockerfile").read_text()
    assert re.search(r"^ARG CORE=0\.1$", dockerfile, re.M)
    assert re.search(r"^ARG CORE_IMAGE=gvs-box-base:\$\{CORE\}$", dockerfile, re.M)
    assert re.search(r"^FROM \$\{CORE_IMAGE\}$", dockerfile, re.M)
    assert re.search(r"^COPY boxes/manuals-expert/ /box/$", dockerfile, re.M)
    assert not re.search(r"^RUN ", dockerfile, re.M)
    assert not re.search(r"^FROM .*:latest", dockerfile, re.M)
    assert "sk-" not in dockerfile.lower()
    assert (MANUALS / "tools" / "search.py").is_file()
    assert (MANUALS / "services" / "search.py").is_file()
    assert {p.name for p in (MANUALS / "tools").glob("*.py")} == {"search.py"}
    assert not (MANUALS / "wizard").exists()
    assert not (MANUALS / "admin").exists()
    assert not (MANUALS / "skills" / "starter" / "SKILL.md").exists()
    seeds = sorted(p.name for p in (MANUALS / "seed").glob("*.md"))
    assert "maple-espresso-e20.md" in seeds
    assert len(seeds) >= 3


def test_manuals_expert_role_skill_demo_and_theme() -> None:
    role = (MANUALS / "role.md").read_text()
    assert "Manuals Expert" in role
    assert "search_manuals" in role
    assert "clock.now" in role
    assert "/data/manuals-expert" in role
    skill = (MANUALS / "skills" / "lookup" / "SKILL.md").read_text()
    assert "search_manuals" in skill
    assert "cite" in skill.lower() or "title" in skill.lower()
    demo = yaml.safe_load((MANUALS / "demo" / "scenario.yaml").read_text())
    ids = [step["id"] for step in demo["steps"]]
    for need in ("setup", "clock", "search", "rest", "web", "admin_404", "mcp"):
        assert need in ids, (need, ids)
    theme = (MANUALS / "theme.yaml").read_text()
    assert "Manuals Expert in a Box" in theme
    assert GOLD in theme


def test_manuals_expert_no_secrets() -> None:
    blob = "\n".join(
        path.read_text(encoding="utf-8")
        for path in MANUALS.rglob("*")
        if path.is_file() and path.suffix.lower() in {".md", ".yaml", ".yml", "", ".py", ".txt"}
    )
    assert "sk-ant-" not in blob
    assert "sk-or-" not in blob
    assert "AKIA" not in blob
    assert "BEGIN OPENSSH PRIVATE KEY" not in blob
    manifest = yaml.safe_load((MANUALS / "box.yaml").read_text())
    assert "smtp" not in manifest["connectors"]
    assert "email.send" not in manifest["tools_allowed"]


def test_manuals_expert_setup_lane_and_admin(tmp_path: Path) -> None:
    client = app_client(MANUALS, tmp_path / "data")
    fresh = client.get("/setup")
    assert fresh.status_code == 200
    assert "Set up Manuals Expert in a Box" in fresh.text
    assert "Powered by Gold Valley Solutions" in fresh.text
    assert "SMTP_HOST" not in fresh.text
    assert "Run the self-test" in fresh.text

    complete_setup(client)
    health = client.get("/health").json()
    assert health["setup_complete"] is True
    assert health["model"]["provider"] == "stub"
    assert client.get("/setup").status_code == 303
    home = client.get("/")
    assert home.status_code == 200
    assert "Manuals Expert in a Box" in home.text

    blocked = client.post("/api/ask", json={"text": "CALL web.browse {}"})
    assert blocked.json()["blocked"] is True
    logs = client.app.state.store.activity()
    assert any(r["action"] == "tool_call" and "not_allowed" in r["detail"] for r in logs), logs

    clock = client.post("/api/ask", json={"text": "CALL clock.now {}"})
    assert clock.status_code == 200
    assert clock.json()["blocked"] is False

    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    for path in GVS_PATHS:
        if path == "/gvs/login":
            continue
        resp = client.get(path)
        assert resp.status_code == 404, path
        assert "Manuals Expert in a Box" in resp.text
    assert client.get("/admin").status_code == 200
    assert client.get("/mcp").status_code == 404


def _hit_titles(payload: dict) -> list[str]:
    return [str(hit["title"]) for hit in payload["results"]]


def test_search_manuals_tool_and_rest_parity(tmp_path: Path) -> None:
    data = tmp_path / "data"
    client = app_client(MANUALS, data)
    complete_setup(client)

    asked = client.post(
        "/api/ask",
        json={"text": f"CALL search_manuals {json.dumps({'query': QUERY})}"},
    )
    assert asked.status_code == 200
    assert asked.json()["blocked"] is False
    logs = client.app.state.store.activity()
    assert any(
        r["action"] == "tool_call" and "search_manuals" in r["detail"] and "ok" in r["detail"]
        for r in logs
    ), logs

    spec = get_spec("search_manuals")
    assert spec is not None
    assert spec.kind == "read"
    assert "chat" in spec.expose and "mcp" in spec.expose
    tool_text = spec.fn(query=QUERY, store=client.app.state.store, actor="test")
    assert "Maple Espresso E-20" in tool_text
    assert "descale" in tool_text.lower()

    rest = client.get("/r/manuals-expert/search", params={"q": QUERY})
    assert rest.status_code == 200, rest.text
    payload = rest.json()
    assert payload["query"] == QUERY
    assert payload["results"], payload
    assert payload["text"] == tool_text
    titles = _hit_titles(payload)
    assert "Maple Espresso E-20" in titles
    assert titles[0] == "Maple Espresso E-20"

    store_dir = data / "manuals-expert"
    assert store_dir.is_dir()
    assert (store_dir / "maple-espresso-e20.md").is_file()
    assert "box.db" not in {p.name for p in store_dir.iterdir()}
    core_files = client.app.state.store.core_files()
    assert "box.db" in core_files
    assert "manuals-expert" not in core_files


def test_search_picks_up_owner_added_manual(tmp_path: Path) -> None:
    data = tmp_path / "data"
    client = app_client(MANUALS, data)
    complete_setup(client)
    client.get("/r/manuals-expert/search", params={"q": "descale"})
    extra = data / "manuals-expert" / "oven-fan.md"
    extra.write_text(
        "# Deck oven fan\n\nClear the rear fan if the oven overheats.\n", encoding="utf-8"
    )
    rest = client.get("/r/manuals-expert/search", params={"q": "overheats fan"})
    titles = _hit_titles(rest.json())
    assert "Deck oven fan" in titles


def test_manuals_expert_mcp_read_only_lists_search(tmp_path: Path) -> None:
    with serve_box(MANUALS, tmp_path / "data") as (_app, base):
        http = complete_setup_http(base)
        assert http.get("/mcp").status_code == 404
        token = enable_mcp_http(http, mode="read_only", name="manuals")
        names = list_tools(f"{base}/mcp", token)
        assert "ask" in names and "search" in names and "list_items" in names, names
        assert "search_manuals" in names, names
        assert "email.send" not in names, names
        rest = http.get("/r/manuals-expert/search", params={"q": "paper jam"})
        rest.raise_for_status()
        payload = rest.json()
        found = call_tool(f"{base}/mcp", token, "search_manuals", {"query": "paper jam"})
        assert "STAR RP-100" in found, found
        mcp_body = json.loads(found)
        assert mcp_body["status"] == "ok", mcp_body
        assert mcp_body["result"] == payload["text"]
        asked = call_tool(f"{base}/mcp", token, "ask", {"text": "ping"})
        assert "(stub)" in asked or "ping" in asked, asked
        http.close()


def test_manuals_expert_ci_extends_inbox_without_weakening_credentials() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    release = (REPO / ".github" / "workflows" / "release.yml").read_text()
    makefile = (REPO / "Makefile").read_text()
    assert "lint-box BOX=hello" in ci
    assert "lint-box BOX=inbox-assistant" in ci
    assert "lint-box BOX=manuals-expert" in ci
    assert "hello-steps" in ci
    assert "inbox-assistant-steps" in ci
    assert "manuals-expert-steps" in ci
    assert "BOX=inbox-assistant" in ci
    assert "BOX=manuals-expert" in ci
    assert "manuals-expert-in-a-box:local" in ci
    assert "scaffold-smoke" in ci
    assert "persist-credentials: false" in ci
    for wf in (ci, release):
        checkouts = wf.count("actions/checkout@")
        persist = wf.count("persist-credentials: false")
        assert persist >= checkouts >= 1, (checkouts, persist)
        assert "persist-credentials: true" not in wf
    assert "manuals-expert-steps:" in makefile
    assert "scripts/manuals-expert-steps.sh" in makefile
    assert "inbox-assistant-steps:" in makefile
    bake = (REPO / "docker-bake.hcl").read_text()
    assert 'target "manuals-expert"' in bake
    assert 'target "inbox-assistant"' in bake
    assert 'CORE_IMAGE = "gvs-box-base"' in bake
    assert 'targets = ["base", "hello"]' in bake
    assert "OPENROUTER" not in ci
    assert "ANTHROPIC_API_KEY" not in ci
