"""B1 ``new-box`` scaffold: generated role is valid, not a Hello clone, and boots."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from core.admin.roles import GVS_PATHS
from core.config import load_manifest
from core.config.lint import main as lint_main
from tests.conftest import HELLO, REPO, app_client, complete_setup, html_post
from tests.test_hello_box import TEMPLATE_HEADINGS

SCRIPT = REPO / "scripts" / "new_box.py"
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd or REPO,
        capture_output=True,
        text=True,
        check=False,
    )


def _generate(root: Path, slug: str = "demo", extra: list[str] | None = None) -> Path:
    if not (root / "VERSION").exists():
        (root / "VERSION").write_text((REPO / "VERSION").read_text(), encoding="utf-8")
    result = _run([slug, "--root", str(root), *(extra or [])])
    assert result.returncode == 0, result.stdout + result.stderr
    dest = root / "boxes" / slug
    assert dest.is_dir()
    return dest


def test_new_box_cli_usage() -> None:
    result = _run([])
    assert result.returncode == 2
    assert "usage:" in result.stderr.lower() or "usage:" in result.stdout.lower()


@pytest.mark.parametrize("slug", ["Demo", "hello_world", "-demo", "demo-", "a" * 41, ""])
def test_new_box_rejects_bad_slug(tmp_path: Path, slug: str) -> None:
    result = _run([slug, "--root", str(tmp_path)] if slug else ["--root", str(tmp_path)])
    assert result.returncode != 0
    if slug:
        assert not (tmp_path / "boxes" / slug).exists()


def test_new_box_refuses_hello_reference(tmp_path: Path) -> None:
    result = _run(["hello", "--root", str(tmp_path), "--force"])
    assert result.returncode != 0
    assert "hello" in result.stderr.lower()
    assert not (tmp_path / "boxes" / "hello").exists()


def test_new_box_refuses_existing_without_force(tmp_path: Path) -> None:
    first = _generate(tmp_path, "demo")
    (first / "role.md").write_text("keep me\n")
    result = _run(["demo", "--root", str(tmp_path)])
    assert result.returncode != 0
    assert (first / "role.md").read_text() == "keep me\n"


def test_generated_layout_is_schema_valid_and_copy_only(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "demo")
    expected = {
        dest / "Dockerfile",
        dest / "box.yaml",
        dest / "role.md",
        dest / "README.md",
        dest / "theme.yaml",
        dest / "skills" / "starter" / "SKILL.md",
        dest / "tools" / "README.md",
        dest / "demo" / "scenario.yaml",
    }
    for path in expected:
        assert path.is_file(), path

    manifest = load_manifest(dest, core_version="0.1.0")
    assert manifest["slug"] == "demo"
    assert manifest["name"] == "Demo in a Box"
    assert manifest["core"] == "0.1"
    assert manifest["role"] == "role.md"
    assert manifest["skills"] == "skills/"
    assert manifest["tools"] == "tools/"
    assert manifest["theme"] == "theme.yaml"
    assert manifest["demo"] == "demo/scenario.yaml"
    assert manifest["wizard"] == []
    assert manifest["connectors"] == {}
    assert manifest["tools_allowed"] == ["clock.now"]
    assert "hours.today" not in manifest["tools_allowed"]
    assert "email.send" not in manifest["tools_allowed"]
    assert list((dest / "tools").glob("*.py")) == []
    assert not (dest / "wizard").exists()
    assert not (dest / "admin").exists()

    dockerfile = (dest / "Dockerfile").read_text()
    assert re.search(r"^ARG CORE=0\.1$", dockerfile, re.M)
    assert re.search(r"^ARG CORE_IMAGE=gvs-box-base:\$\{CORE\}$", dockerfile, re.M)
    assert re.search(r"^FROM \$\{CORE_IMAGE\}$", dockerfile, re.M)
    assert re.search(r"^COPY boxes/demo/ /box/$", dockerfile, re.M)
    assert not re.search(r"^RUN ", dockerfile, re.M)
    assert not re.search(r"^FROM .*:latest", dockerfile, re.M)
    assert "sk-" not in dockerfile.lower()

    assert lint_main([str(dest)]) == 0


def test_generated_readme_follows_template_with_cost_table(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "inbox-assistant")
    text = (dest / "README.md").read_text()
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


def test_generated_box_setup_lane_and_admin(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "demo")
    client = app_client(dest, tmp_path / "data")
    fresh = client.get("/setup")
    assert fresh.status_code == 200
    assert "Set up Demo in a Box" in fresh.text
    assert "Powered by Gold Valley Solutions" in fresh.text

    complete_setup(client)
    health = client.get("/health").json()
    assert health["setup_complete"] is True
    assert client.get("/setup").status_code == 303

    blocked = client.post("/api/ask", json={"text": "CALL web.browse {}"})
    assert blocked.json()["blocked"] is True
    logs = client.app.state.store.activity()
    assert any(r["action"] == "tool_call" and "not_allowed" in r["detail"] for r in logs), logs

    clock = client.post("/api/ask", json={"text": "CALL clock.now {}"})
    assert clock.status_code == 200
    assert any(
        r["action"] == "tool_call" and "clock.now" in r["detail"] and "ok" in r["detail"]
        for r in client.app.state.store.activity()
    )

    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    for path in GVS_PATHS:
        if path == "/gvs/login":
            continue
        resp = client.get(path)
        assert resp.status_code == 404, path
    assert client.get("/admin").status_code == 200


def test_hello_reference_is_unchanged() -> None:
    assert (HELLO / "tools" / "hours.py").is_file()
    assert yaml.safe_load((HELLO / "box.yaml").read_text())["slug"] == "hello"
    dockerfile = (HELLO / "Dockerfile").read_text()
    assert "COPY boxes/hello/ /box/" in dockerfile
    assert re.search(r"^ARG BASE_IMAGE=gvs-box-base:\$\{CORE\}$", dockerfile, re.M)


def test_ci_covers_scaffold_and_keeps_credentials_off() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    release = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "scaffold-smoke" in ci
    assert "new_box.py" in ci or "new-box" in ci
    assert "lint-box BOX=scaffold-smoke" in ci
    assert "scaffold_setup.py" in ci
    assert "ROLE: scaffold-smoke" in ci or "ROLE=scaffold-smoke" in ci
    for wf in (ci, release):
        checkouts = wf.count("actions/checkout@")
        persist = wf.count("persist-credentials: false")
        assert persist >= checkouts >= 1
    dependabot = (REPO / ".github" / "dependabot.yml").read_text()
    assert "target-branch: test" in dependabot


def test_bake_role_target_uses_named_core_context() -> None:
    bake = (REPO / "docker-bake.hcl").read_text()
    assert 'variable "ROLE"' in bake
    assert 'target "role"' in bake
    assert 'CORE_IMAGE = "gvs-box-base"' in bake
    assert '"gvs-box-base" = "target:base"' in bake
    assert 'dockerfile = "boxes/${ROLE}/Dockerfile"' in bake
    assert 'targets = ["base", "hello"]' in bake


def test_make_documents_new_box() -> None:
    makefile = (REPO / "Makefile").read_text()
    assert "new-box:" in makefile
    assert "scaffold-smoke:" in makefile
    assert "scripts/new_box.py" in makefile
    readme = (REPO / "README.md").read_text()
    assert "make new-box SLUG=" in readme
    agents = (REPO / "AGENTS.md").read_text()
    assert "new-box" in agents
