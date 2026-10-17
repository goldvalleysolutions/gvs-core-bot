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
    "core.auth.users",
    "core.tools.registry",
    "core.memory.store",
    "core.admin.roles",
    "core.ui.theme",
    "core.config.loader",
    "core.config.lint",
    "core.app",
]


@pytest.mark.parametrize("name", [f"core.{p}" for p in PACKAGES] + MODULES)
def test_module_imports_and_has_docstring(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__ and module.__doc__.strip()


def test_core_never_imports_box_code() -> None:
    for path in (REPO / "core").rglob("*.py"):
        assert not re.search(r"^\s*(from|import)\s+boxes\b", path.read_text(), re.M), path


def test_base_dockerfile_rules() -> None:
    text = (REPO / "Dockerfile").read_text()
    assert len(re.findall(r"^FROM ", text, re.M)) >= 2, "multi-stage"
    assert re.search(r"^USER 10001", text, re.M)
    assert re.search(r"^EXPOSE 8080$", text, re.M)
    assert 'VOLUME ["/data"]' in text
    assert "HEALTHCHECK" in text and "/health" in text


def test_hello_dockerfile_pins_core_and_only_copies() -> None:
    text = (REPO / "boxes" / "hello" / "Dockerfile").read_text()
    assert "ARG BASE_IMAGE=gvs-box-base" in text
    pinned = re.search(r"^ARG CORE=(\S+)$", text, re.M)
    assert pinned, "role image must pin the core version"
    manifest = yaml.safe_load((REPO / "boxes" / "hello" / "box.yaml").read_text())
    core_minor = ".".join((REPO / "VERSION").read_text().strip().split(".")[:2])
    assert pinned.group(1) == manifest["core"] == core_minor, "CORE / box.yaml core / VERSION"
    assert re.search(r"^FROM \$\{BASE_IMAGE\}:\$\{CORE\} AS base$", text, re.M)
    assert not re.search(r"^FROM .*:latest", text, re.M)
    assert re.search(r"^COPY boxes/hello/ /box/$", text, re.M)
    assert not re.search(r"^RUN ", text, re.M)


def test_release_image_names() -> None:
    bake = (REPO / "docker-bake.hcl").read_text()
    assert '"${NS}/gvs-box-base:${VERSION}"' in bake
    assert '"${NS}/hello-in-a-box:${VERSION}"' in bake
    assert 'contexts   = { base = "target:base" }' in bake


def test_license_is_apache_2() -> None:
    assert "Apache License" in (REPO / "LICENSE").read_text()
    assert "Version 2.0, January 2004" in (REPO / "LICENSE").read_text()
    assert "Copyright 2026 Gold Valley Solutions LLC" in (REPO / "NOTICE").read_text()


def test_release_is_hard_gated_off() -> None:
    text = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "PUBLISH_ENABLED: ${{ vars.PUBLISH_ENABLED }}" in text
    assert 'if [[ "$PUBLISH_ENABLED" != "true" ]]; then' in text
    assert text.count("if: steps.mode.outputs.push == 'true'") == 2  # login + verify
    assert "if: steps.mode.outputs.release == 'true'" in text
    assert "pull_request" not in text


def test_no_provider_keys_in_ci() -> None:
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text()
        for name in ("OPENROUTER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY"):
            assert name not in text, (wf.name, name)
