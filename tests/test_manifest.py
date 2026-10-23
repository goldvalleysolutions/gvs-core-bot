"""box.yaml validation against schema/box.schema.json (AC-8, standard B3)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from core.config import ManifestError, core_satisfies, load_manifest
from core.config.lint import main as lint_main
from tests.conftest import HELLO, REPO

B3_REQUIRED = {
    "name", "slug", "version", "core", "role", "skills", "tools_allowed",
    "tools", "connectors", "wizard", "theme", "demo",
}  # fmt: skip


def test_schema_requires_every_b3_key() -> None:
    schema = json.loads((REPO / "schema" / "box.schema.json").read_text())
    assert set(schema["required"]) == B3_REQUIRED


def test_hello_manifest_validates() -> None:
    manifest = load_manifest(HELLO)
    assert manifest["slug"] == "hello"
    assert set(B3_REQUIRED) <= set(manifest)
    assert manifest["tools_allowed"] == ["clock.now", "notes", "email.send", "hours.today"]
    assert "web" not in " ".join(manifest["tools_allowed"])
    assert "browse" not in " ".join(manifest["tools_allowed"])
    smtp = manifest["connectors"]["smtp"]
    assert smtp["mode"] == "stub"
    assert smtp["secrets"] == [
        "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM",
    ]  # fmt: skip


def test_lint_cli_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert lint_main([str(HELLO)]) == 0
    assert "is valid" in capsys.readouterr().out


def test_bad_manifest_message(hello_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (hello_copy / "box.yaml").write_text(
        "name: Bad Box\n"
        "slug: Bad_Slug\n"
        "version: '1.0'\n"
        "role: role.md\n"
        "skills: skills/\n"
        "tools_allowed: [clock.now]\n"
        "tools: tools/\n"
        "connectors: { email: { mode: stubb, secrets: [] } }\n"
        "wizard: [root_account]\n"
        "theme: theme.yaml\n"
    )
    with pytest.raises(ManifestError) as info:
        load_manifest(hello_copy)
    msg = str(info.value)
    assert "invalid box manifest (5 problem(s))" in msg
    assert "(top level): 'core' is a required property" in msg
    assert "(top level): 'demo' is a required property" in msg
    assert "slug: 'Bad_Slug' does not match" in msg
    assert "version: '1.0' does not match" in msg
    assert "connectors.email.mode: 'stubb' is not one of ['stub', 'live']" in msg

    assert lint_main([str(hello_copy)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("FAIL ") and "'demo' is a required property" in err


def test_unknown_key_is_rejected(hello_copy: Path) -> None:
    path = hello_copy / "box.yaml"
    path.write_text(path.read_text() + "tool_allowed: [x]\n")
    with pytest.raises(ManifestError, match="'tool_allowed' was unexpected"):
        load_manifest(hello_copy)


def test_missing_referenced_file(hello_copy: Path) -> None:
    (hello_copy / "role.md").unlink()
    with pytest.raises(ManifestError, match=r"role: file 'role\.md' not found"):
        load_manifest(hello_copy)


def test_too_many_custom_tools(hello_copy: Path) -> None:
    tools = hello_copy / "tools"
    n = 0
    while len(list(tools.glob("*.py"))) < 4:
        (tools / f"extra_{n}.py").write_text("")
        n += 1
    with pytest.raises(ManifestError, match="4 tool files found, the limit is 3"):
        load_manifest(hello_copy)


def test_invalid_yaml(hello_copy: Path) -> None:
    (hello_copy / "box.yaml").write_text("name: [unclosed\n")
    with pytest.raises(ManifestError, match="not valid YAML"):
        load_manifest(hello_copy)


def test_missing_manifest(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match="file not found"):
        load_manifest(tmp_path)


def test_lint_cli_usage() -> None:
    assert lint_main([]) == 2


@pytest.mark.parametrize(
    ("pin", "core", "ok"),
    [
        ("0.1", "0.1.0", True),
        ("0.1", "0.1.7", True),
        ("0.1", "0.2.0", False),
        ("1.2", "1.3.0", True),
        ("1.2", "1.1.9", False),
        ("1.2", "2.0.0", False),
    ],
)
def test_core_satisfies(pin: str, core: str, ok: bool) -> None:
    assert core_satisfies(pin, core) is ok


def test_core_pin_mismatch_refuses(hello_copy: Path) -> None:
    load_manifest(hello_copy, core_version="0.1.3")
    with pytest.raises(ManifestError, match=r"box pins core '0\.1' but this core is 0\.2\.0"):
        load_manifest(hello_copy, core_version="0.2.0")


def test_core_pin_mismatch_refuses_start(hello_copy: Path, tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from core.app import create_app
    from tests.conftest import make_settings

    settings = make_settings(hello_copy, tmp_path)
    settings = type(settings)(**{**settings.__dict__, "version": "0.2.0"})
    client = TestClient(create_app(settings), follow_redirects=False)
    health = client.get("/health")
    assert health.status_code == 503
    assert "box pins core" in health.json()["error"]
    for path in ("/setup", "/", "/admin"):
        resp = client.get(path)
        assert resp.status_code == 503, path
        assert "box pins core" in resp.json()["error"]


def test_empty_wizard_tools_connectors_allowed(hello_copy: Path) -> None:
    path = hello_copy / "box.yaml"
    text = path.read_text()
    text = text.replace("wizard: [hours]", "wizard: []")
    text = re.sub(r"tools_allowed:\n(?:  - .+\n)+", "tools_allowed: []\n", text)
    text = re.sub(r"mcp:\s*\{[^}]+\}", "mcp: { expose: [ask, search, list_items] }", text)
    path.write_text(text)
    manifest = load_manifest(hello_copy)
    assert manifest["wizard"] == [] and manifest["tools_allowed"] == []
