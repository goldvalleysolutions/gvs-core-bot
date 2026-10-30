"""``new-bot`` scaffold: generated repo is valid, not a Hello clone, and boots."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from core.admin.roles import GVS_PATHS
from core.config import load_manifest
from core.config.lint import main as lint_main
from tests.conftest import ACCEPT_JSON, REPO, SAMPLE_BOT, app_client, complete_setup, html_post

SCRIPT = REPO / "scripts" / "new_bot.py"
TEMPLATE_HEADINGS = [
    "Up and running in 5 minutes",
    "What it can do",
    "Prerequisites",
    "Estimated monthly cost",
    "Admin",
    "Configuration",
    "Updates and backups",
    "FAQ",
    "Help and paid services",
    "License",
]


def _run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd or REPO,
        capture_output=True,
        text=True,
        check=False,
    )


def _generate(tmp_path: Path, slug: str = "demo", extra: list[str] | None = None) -> Path:
    dest = tmp_path / f"gvs-{slug}-bot"
    result = _run([slug, "--root", str(REPO), "--dest", str(dest), *(extra or [])])
    assert result.returncode == 0, result.stdout + result.stderr
    assert dest.is_dir()
    return dest


def test_new_bot_cli_usage() -> None:
    result = _run([])
    assert result.returncode == 2
    assert "usage:" in result.stderr.lower() or "usage:" in result.stdout.lower()


@pytest.mark.parametrize("slug", ["Demo", "hello_world", "-demo", "demo-", "a" * 41, ""])
def test_new_bot_rejects_bad_slug(tmp_path: Path, slug: str) -> None:
    dest = tmp_path / "out"
    result = _run(
        [slug, "--root", str(REPO), "--dest", str(dest)] if slug else ["--root", str(REPO)]
    )
    assert result.returncode != 0
    if slug:
        assert not dest.exists()


def test_new_bot_refuses_existing_without_force(tmp_path: Path) -> None:
    first = _generate(tmp_path, "demo")
    (first / "bot" / "role.md").write_text("keep me\n")
    result = _run(["demo", "--root", str(REPO), "--dest", str(first)])
    assert result.returncode != 0
    assert (first / "bot" / "role.md").read_text() == "keep me\n"


def test_generated_layout_is_schema_valid_and_copy_only(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "demo")
    bot = dest / "bot"
    expected = {
        dest / "Dockerfile",
        dest / "Makefile",
        dest / "README.md",
        dest / ".github" / "workflows" / "ci.yml",
        dest / ".github" / "dependabot.yml",
        bot / "bot.yaml",
        bot / "role.md",
        bot / "theme.yaml",
        bot / "skills" / "starter" / "SKILL.md",
        bot / "tools" / "README.md",
        bot / "demo" / "scenario.yaml",
    }
    for path in expected:
        assert path.is_file(), path

    manifest = load_manifest(bot, core_version="0.2.0")
    assert manifest["slug"] == "demo"
    assert manifest["name"] == "Demo Bot"
    assert manifest["core"] == "0.2"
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
    assert list((bot / "tools").glob("*.py")) == []
    assert not (bot / "wizard").exists()
    assert not (bot / "admin").exists()

    dockerfile = (dest / "Dockerfile").read_text()
    assert re.search(r"^ARG CORE=0\.2$", dockerfile, re.M)
    assert re.search(
        r"^ARG CORE_IMAGE=ghcr\.io/goldvalleysolutions/core-bot:\$\{CORE\}$", dockerfile, re.M
    )
    assert re.search(r"^FROM \$\{CORE_IMAGE\}$", dockerfile, re.M)
    assert re.search(r"^COPY bot/ /bot/$", dockerfile, re.M)
    assert not re.search(r"^RUN ", dockerfile, re.M)
    assert not re.search(r"^FROM .*:latest", dockerfile, re.M)
    assert "sk-" not in dockerfile.lower()

    assert lint_main([str(bot)]) == 0
    gen_ci = (dest / ".github" / "workflows" / "ci.yml").read_text()
    assert "continue-on-error" not in gen_ci
    # CI minutes standard v2: scaffolded bots get no PR- or push-triggered CI.
    assert set(yaml.safe_load(gen_ci)[True]) == {"workflow_dispatch"}
    makefile = (dest / "Makefile").read_text()
    assert "::warning::no scripts/demo-steps.sh yet; skipping e2e steps" in makefile
    assert "exit 1" not in makefile


def _make_steps(dest: Path) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make")
    assert make is not None
    return subprocess.run(  # noqa: S603
        [make, "steps"],
        cwd=dest,
        capture_output=True,
        text=True,
        check=False,
    )


def test_generated_steps_warns_and_skips_when_script_missing(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "demo")
    assert not (dest / "scripts" / "demo-steps.sh").exists()
    result = _make_steps(dest)
    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    assert "::warning::no scripts/demo-steps.sh yet; skipping e2e steps" in out


def test_generated_steps_propagates_script_failure(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "demo")
    script = dest / "scripts" / "demo-steps.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\necho ran-steps\nexit 7\n", encoding="utf-8")
    script.chmod(0o755)
    failed = _make_steps(dest)
    failed_out = failed.stdout + failed.stderr
    assert failed.returncode != 0, failed_out
    assert "ran-steps" in failed_out

    script.write_text("#!/bin/sh\necho ok-steps\nexit 0\n", encoding="utf-8")
    ok = _make_steps(dest)
    ok_out = ok.stdout + ok.stderr
    assert ok.returncode == 0, ok_out
    assert "ok-steps" in ok_out


def test_generated_readme_follows_template_with_cost_table(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "water-ops")
    text = (dest / "README.md").read_text()
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]
    pos = 0
    for need in TEMPLATE_HEADINGS:
        assert need in headings[pos:], (need, headings)
        pos = headings.index(need, pos) + 1
    assert "# Water Ops Bot" in text
    assert "docker run" in text
    assert "goldvalleysolutions/water-ops-bot" in text
    assert "$25" in text
    assert "10 chats/day" in text
    assert "Estimated monthly cost" in text
    assert "| Light" in text or "| Light " in text
    assert "goldvalleysolutions.com" in text
    assert "Powered by Gold Valley Solutions" in text
    assert "Apache" in text


def test_generated_bot_setup_lane_and_admin(tmp_path: Path) -> None:
    dest = _generate(tmp_path, "demo")
    client = app_client(dest / "bot", tmp_path / "data")
    fresh = client.get("/setup")
    assert fresh.status_code == 200
    assert "Set up Demo Bot" in fresh.text
    assert "Powered by Gold Valley Solutions" in fresh.text

    complete_setup(client)
    health = client.get("/health").json()
    assert health["setup_complete"] is True
    assert client.get("/setup").status_code == 303

    blocked = client.post("/", data={"text": "CALL web.browse {}"}, headers=ACCEPT_JSON)
    assert blocked.json()["blocked"] is True
    logs = client.app.state.store.activity()
    assert any(r["action"] == "tool_call" and "not_allowed" in r["detail"] for r in logs), logs

    clock = client.post("/", data={"text": "CALL clock.now {}"}, headers=ACCEPT_JSON)
    assert clock.status_code == 200
    assert any(
        r["action"] == "tool_call" and "clock.now" in r["detail"] and "ok" in r["detail"]
        for r in client.app.state.store.activity()
    )

    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    for path in GVS_PATHS:
        if path == "/gvs/login":
            continue
        resp = client.get(path)
        assert resp.status_code == 404, path
    assert client.get("/admin").status_code == 200


def test_sample_fixture_is_not_the_scaffold() -> None:
    assert (SAMPLE_BOT / "tools" / "hours.py").is_file()
    assert yaml.safe_load((SAMPLE_BOT / "bot.yaml").read_text())["slug"] == "sample"
    assert not (SAMPLE_BOT / "Dockerfile").exists()


def test_ci_covers_scaffold_and_keeps_credentials_off() -> None:
    # CI minutes standard v2: scaffold lint runs locally (verify-local.sh); CI only publishes.
    ci_text = (REPO / ".github" / "workflows" / "publish.yml").read_text()
    release_text = (REPO / ".github" / "workflows" / "release.yml").read_text()
    ci = yaml.safe_load(ci_text)
    assert not (REPO / ".github" / "workflows" / "ci.yml").exists()
    assert not (REPO / ".github" / "workflows" / "ghcr.yml").exists()
    top_packages = (ci.get("permissions") or {}).get("packages")
    assert top_packages != "write"
    publish = ci["jobs"]["publish"]
    assert publish["permissions"]["packages"] == "write"
    assert "needs" not in publish
    cond = str(publish["if"])
    assert "github.event_name == 'push'" in cond
    assert "refs/heads/test" in cond
    assert "GHCR_PUBLISH_ENABLED" in cond
    assert publish["concurrency"]["cancel-in-progress"] is False
    assert "ghcr.io/goldvalleysolutions/core-bot" in ci_text
    assert "sha-${{ steps.version.outputs.sha7 }}" in ci_text
    assert "GITHUB_TOKEN" in ci_text
    assert "type=gha" in ci_text
    assert "packages/container" not in ci_text
    for wf in (ci_text, release_text):
        checkouts = wf.count("actions/checkout@")
        persist = wf.count("persist-credentials: false")
        assert persist >= checkouts >= 1
    dependabot = (REPO / ".github" / "dependabot.yml").read_text()
    assert "target-branch: test" in dependabot


def test_bake_core_only_never_latest() -> None:
    bake = (REPO / "docker-bake.hcl").read_text()
    assert 'targets = ["core"]' in bake
    assert 'target "core"' in bake
    assert '"${NS}/core-bot:${VERSION}"' in bake
    assert ":latest" not in bake
    assert "hello-in-a-box" not in bake
    assert "hello-bot" not in bake


def test_make_documents_new_bot() -> None:
    makefile = (REPO / "Makefile").read_text()
    assert "new-bot:" in makefile
    assert "scaffold-smoke:" in makefile
    assert "scripts/new_bot.py" in makefile
    assert "lint-bot:" in makefile
    readme = (REPO / "README.md").read_text()
    assert "make new-bot SLUG=" in readme
    agents = (REPO / "AGENTS.md").read_text()
    assert "new-bot" in agents
    assert "CI minutes" in agents
