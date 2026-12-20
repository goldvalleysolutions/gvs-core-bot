"""Skeleton checks: every core package imports and is documented; the Dockerfiles
keep the B1 rules (non-root, port 8080, /data volume, HEALTHCHECK, base + COPY)."""

from __future__ import annotations

import importlib
import re

import pytest
import yaml

from tests.conftest import REPO

PACKAGES = [
    "sdk", "plugins", "config", "setup", "loop", "llm", "tools", "memory", "admin", "auth", "ui",
    "store", "services", "mcp",
]  # fmt: skip
MODULES = [
    "core.loop.agent",
    "core.llm.base",
    "core.llm.stub",
    "core.llm.openai_compat",
    "core.llm.anthropic",
    "core.llm.spend",
    "core.sdk.tool",
    "core.sdk.service",
    "core.sdk.connector",
    "core.sdk.wizard",
    "core.sdk.admin_panel",
    "core.plugins.loader",
    "core.setup.middleware",
    "core.setup.routes",
    "core.setup.catalog",
    "core.admin.settings",
    "core.auth.token",
    "core.auth.csrf",
    "core.auth.users",
    "core.tools.registry",
    "core.tools.builtins",
    "core.memory.store",
    "core.memory.layers",
    "core.admin.roles",
    "core.admin.screens",
    "core.ui.theme",
    "core.ui.html",
    "core.config.loader",
    "core.config.lint",
    "core.store.db",
    "core.store.crypto",
    "core.services.ask",
    "core.services.lookup",
    "core.services.actions",
    "core.services.mcp",
    "core.mcp.server",
    "core.admin.mcp",
    "core.llm.models",
    "core.app",
]


@pytest.mark.parametrize("name", [f"core.{p}" for p in PACKAGES] + MODULES)
def test_module_imports_and_has_docstring(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__ and module.__doc__.strip()


def test_core_never_imports_bot_repo_code() -> None:
    for path in (REPO / "core").rglob("*.py"):
        text = path.read_text()
        assert not re.search(r"^\s*(from|import)\s+boxes\b", text, re.M), path
        assert not re.search(r"^\s*(from|import)\s+bot\b", text, re.M), path


def test_base_dockerfile_rules() -> None:
    text = (REPO / "Dockerfile").read_text()
    assert len(re.findall(r"^FROM ", text, re.M)) >= 2, "multi-stage"
    assert re.search(r"^USER 10001", text, re.M)
    assert re.search(r"^EXPOSE 8080$", text, re.M)
    assert 'VOLUME ["/data"]' in text
    assert "HEALTHCHECK" in text and "/health" in text
    assert "COPY keys/gvs_root.pub ./keys/gvs_root.pub" in text
    # Apple Silicon Docker Desktop: OpenSSL 4.x SVE probe SIGILLs without this.
    # pyca/cryptography#14733. Do not drop it when bumping cryptography.
    assert "OPENSSL_armcap=0" in text


def test_smoke_imports_cryptography_rust_binding() -> None:
    text = (REPO / "scripts" / "smoke.sh").read_text()
    assert "import cryptography.hazmat.bindings._rust" in text
    assert "/health" in text


def test_core_dockerfile_never_latest_and_sets_bot_dir() -> None:
    text = (REPO / "Dockerfile").read_text()
    assert "GVS_BOT_DIR=/bot" in text
    lowered = text.lower()
    assert "Never latest" in text or "never `latest`" in lowered or "never latest" in lowered
    assert not re.search(r"latest", text.split("ARG PYTHON_IMAGE", 1)[-1].split("FROM")[0])
    bake = (REPO / "docker-bake.hcl").read_text()
    assert '"${NS}/core-bot:${VERSION}"' in bake
    assert ":latest" not in bake
    core_minor = ".".join((REPO / "VERSION").read_text().strip().split(".")[:2])
    manifest = yaml.safe_load((REPO / "tests" / "fixtures" / "sample-bot" / "bot.yaml").read_text())
    assert manifest["core"] == core_minor == "0.3"


def test_license_is_apache_2() -> None:
    assert "Apache License" in (REPO / "LICENSE").read_text()
    assert "Version 2.0, January 2004" in (REPO / "LICENSE").read_text()
    assert "Copyright 2026 Gold Valley Solutions LLC" in (REPO / "NOTICE").read_text()


def test_release_publishes_only_on_push_to_main() -> None:
    text = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "vars." not in text  # no repo-variable gate: merging to main is the switch
    assert "vars.PUBLISH_ENABLED" not in text and "DOCKERHUB_NAMESPACE" not in text
    assert "$PUBLISH_ENABLED" not in text
    assert "ns=goldvalleysolutions" in text
    assert 'if [[ "$EVENT" != "push" || "$REF" != "refs/heads/main" ]]; then' in text
    assert "workflow_dispatch never publishes" in text
    assert 'gh release view "$TAG"' in text and "Bump VERSION" in text
    assert "secret DOCKERHUB_USERNAME" in text and "secret DOCKERHUB_TOKEN" in text
    assert "branches: [main]" in text
    assert ":latest" not in text
    assert text.count("if: steps.mode.outputs.push == 'true'") >= 2  # login + push + verify
    assert "if: steps.mode.outputs.release == 'true'" in text
    assert "type=cacheonly" in text
    assert "pull_request" not in text
    assert "timeout-minutes: 15" in text
    assert "cache-from: type=gha" in text


def test_no_provider_keys_in_ci() -> None:
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text()
        for name in ("OPENROUTER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY"):
            assert name not in text, (wf.name, name)


def _workflow(name: str) -> dict:
    return yaml.safe_load((REPO / ".github" / "workflows" / name).read_text())


def test_ci_minutes_standard() -> None:
    assert not (REPO / ".github" / "workflows" / "ghcr.yml").exists()
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text()
        data = yaml.safe_load(text)
        assert "timeout-minutes:" in text, wf.name
        assert data.get("concurrency", {}).get("group"), wf.name
        if "build-push-action" in text:
            assert "cache-from: type=gha" in text, wf.name
        for job in data["jobs"].values():
            assert job.get("timeout-minutes") in (10, 15), wf.name
    # CI minutes standard v2: no PR-triggered workflows; publish only on push with paths.
    assert not (REPO / ".github" / "workflows" / "ci.yml").exists()
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        assert "pull_request" not in yaml.safe_load(wf.read_text())[True], wf.name
    # GHCR publish removed: Docker Hub via release.yml is the only core publish path.
    assert not (REPO / ".github" / "workflows" / "publish.yml").exists()
    release = _workflow("release.yml")
    assert release["concurrency"]["cancel-in-progress"] is False
    release_text = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "ghcr" + ".io" not in release_text.lower()
    assert "publish.yml" not in release_text
    assert "packages: write" not in release_text


def test_no_private_registry_login_anywhere() -> None:
    """Core publishes to public Docker Hub only; no file may require a GHCR login."""
    skip_dirs = {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "test-results",
    }
    offenders = []
    for path in sorted(REPO.rglob("*")):
        if not path.is_file() or skip_dirs & set(path.relative_to(REPO).parts):
            continue
        if path.suffix in {".png", ".jpg", ".woff2", ".pdf"}:
            continue
        text = path.read_text(errors="ignore").lower()
        # Prose may say "no docker login needed"; a registry host or login command may not appear.
        # Split so this test file does not match its own needles.
        for needle in ("ghcr" + ".io", "docker login " + "ghcr", "ghcr_" + "publish_enabled"):
            if needle in text:
                offenders.append(f"{path.relative_to(REPO)}: {needle}")
    assert offenders == []


def test_dockerhub_description_workflow_is_single_owner() -> None:
    wf = _workflow("dockerhub-description.yml")
    text = (REPO / ".github" / "workflows" / "dockerhub-description.yml").read_text()
    assert set(wf[True]) == {"push", "workflow_dispatch"}
    assert wf[True]["push"]["branches"] == ["main"]
    assert set(wf[True]["push"]["paths"]) == {
        "README.md",
        ".github/workflows/dockerhub-description.yml",
    }
    assert wf["permissions"] == {"contents": "read"}
    assert "DOCKERHUB_USERNAME" in text and "DOCKERHUB_TOKEN" in text
    assert "exit 1" in text
    assert "readme-filepath: ./README.md" in text
    uses = [s["uses"] for j in wf["jobs"].values() for s in j["steps"] if "uses" in s]
    assert any(u.startswith("peter-evans/dockerhub-description@") for u in uses)
    for u in uses:
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u), u
    for other in ("release.yml",):
        assert "dockerhub-description" not in (REPO / ".github" / "workflows" / other).read_text()
