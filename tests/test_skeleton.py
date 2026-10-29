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
    "store", "services", "api", "mcp",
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
    "core.api.rest",
    "core.mcp.server",
    "core.admin.mcp",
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
    assert "COPY keys/gvs_root.pub ./keys/gvs_root.pub" in text
    # Apple Silicon Docker Desktop: OpenSSL 4.x SVE probe SIGILLs without this.
    # pyca/cryptography#14733. Do not drop it when bumping cryptography.
    assert "OPENSSL_armcap=0" in text


def test_smoke_imports_cryptography_rust_binding() -> None:
    text = (REPO / "scripts" / "smoke.sh").read_text()
    assert "import cryptography.hazmat.bindings._rust" in text
    assert "/health" in text


_ARG_RE = re.compile(r"^ARG\s+([A-Za-z_][A-Za-z0-9_]*)(?:=(\S+))?\s*$")
_FROM_RE = re.compile(r"^FROM\s+(\S+)")
_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _expand(value: str, args: dict[str, str]) -> str:
    return _VAR_RE.sub(lambda m: args.get(m.group(1), m.group(0)), value)


def _dockerfile_from_after_args(text: str) -> tuple[str, dict[str, str]]:
    """First FROM after substituting ARG defaults declared above it."""
    args: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if match := _ARG_RE.match(line):
            name, default = match.group(1), match.group(2) or ""
            args[name] = _expand(default, args)
            continue
        if match := _FROM_RE.match(line):
            return _expand(match.group(1), args), args
    raise AssertionError("Dockerfile has no FROM")


def _hcl_block(text: str, header: str) -> str:
    start = text.index(header)
    brace = text.index("{", start)
    depth = 0
    for index, char in enumerate(text[brace:], brace):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[brace + 1 : index]
    raise AssertionError(f"unclosed {header}")


def test_hello_dockerfile_pins_core_and_only_copies() -> None:
    text = (REPO / "boxes" / "hello" / "Dockerfile").read_text()
    pinned = re.search(r"^ARG CORE=(\S+)$", text, re.M)
    assert pinned, "role image must pin the core version"
    manifest = yaml.safe_load((REPO / "boxes" / "hello" / "box.yaml").read_text())
    core_minor = ".".join((REPO / "VERSION").read_text().strip().split(".")[:2])
    assert pinned.group(1) == manifest["core"] == core_minor, "CORE / box.yaml core / VERSION"
    assert re.search(r"^ARG BASE_IMAGE=gvs-box-base:\$\{CORE\}$", text, re.M)
    assert re.search(r"^FROM \$\{BASE_IMAGE\}$", text, re.M)
    assert not re.search(r"^FROM .+ AS ", text, re.M), "FROM AS stage would shadow Bake context"
    assert not re.search(r"^FROM .*:latest", text, re.M)
    assert re.search(r"^COPY boxes/hello/ /box/$", text, re.M)
    assert not re.search(r"^RUN ", text, re.M)


def test_release_hello_from_matches_bake_named_context() -> None:
    """Hello FROM after ARG substitution is the Bake context key plus the core pin.

    Bake overrides BASE_IMAGE to the bare context name so the dry run consumes the
    in-graph `base` target instead of pulling a tagged image from Docker Hub.
    """
    dockerfile = (REPO / "boxes" / "hello" / "Dockerfile").read_text()
    from_image, args = _dockerfile_from_after_args(dockerfile)
    pin = args["CORE"]
    assert ":" in from_image, from_image
    name, tag = from_image.rsplit(":", 1)
    manifest = yaml.safe_load((REPO / "boxes" / "hello" / "box.yaml").read_text())
    core_minor = ".".join((REPO / "VERSION").read_text().strip().split(".")[:2])
    assert tag == pin == manifest["core"] == core_minor, (from_image, pin, manifest["core"])

    bake = (REPO / "docker-bake.hcl").read_text()
    hello = _hcl_block(bake, 'target "hello"')
    context_match = re.search(r'contexts\s*=\s*\{\s*"([^"]+)"\s*=\s*"target:base"\s*\}', hello)
    assert context_match, hello
    context_key = context_match.group(1)
    assert context_key == name, (context_key, name)
    assert ":" not in context_key, context_key
    base_image = re.search(r'BASE_IMAGE\s*=\s*"([^"]+)"', hello)
    core_arg = re.search(r"CORE\s*=\s*(\S+)", hello)
    assert base_image is not None and core_arg is not None, hello
    assert base_image.group(1) == context_key
    assert core_arg.group(1) == "MINOR"
    assert '"${NS}/gvs-box-base:${VERSION}"' in bake
    assert '"${NS}/hello-in-a-box:${VERSION}"' in bake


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
    assert "type=cacheonly" in text
    assert "pull_request" not in text


def test_no_provider_keys_in_ci() -> None:
    for wf in (REPO / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text()
        for name in ("OPENROUTER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY"):
            assert name not in text, (wf.name, name)
