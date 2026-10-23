"""AC-11 / AC-14: Hello README template, extension points, no core edits."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from tests.conftest import HELLO, REPO, app_client, complete_setup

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


def test_hello_readme_follows_template() -> None:
    text = (HELLO / "README.md").read_text()
    root = (REPO / "README.md").read_text()
    for need in TEMPLATE_HEADINGS:
        assert f"## {need}" in root, need
    headings = [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]
    pos = 0
    for need in TEMPLATE_HEADINGS:
        assert need in headings[pos:], (need, headings)
        pos = headings.index(need, pos) + 1
    assert "docker run" in text
    assert "$25" in text
    assert "10 chats/day" in text
    assert "TODO(A3)" in text
    assert "goldvalleysolutions.com" in text
    template = (REPO / "docs" / "box-readme-template.md").read_text()
    for need in TEMPLATE_HEADINGS:
        assert f"## {need}" in template


def test_hello_adds_tool_wizard_and_admin_panel() -> None:
    assert (HELLO / "tools" / "hours.py").is_file()
    assert (HELLO / "wizard" / "hours.yaml").is_file()
    assert (HELLO / "admin" / "greeting.yaml").is_file()
    dockerfile = (HELLO / "Dockerfile").read_text()
    assert re.search(r"^ARG CORE=", dockerfile, re.M)
    assert "COPY boxes/hello/ /box/" in dockerfile
    assert not re.search(r"^RUN ", dockerfile, re.M)


def test_hello_hours_tool_is_registered(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    client.post("/api/ask", json={"text": "CALL hours.today {}"})
    logs = client.app.state.store.activity()
    assert any(
        r["action"] == "tool_call" and "hours.today" in r["detail"] and "ok" in r["detail"]
        for r in logs
    )
    assert client.app.state.store.get_setting("wiz_hours") == "7:00-15:00"


def test_role_pr_does_not_change_core() -> None:
    # CI pytest fetches origin/test (shallow PR checkouts omit other branches).
    diff = subprocess.check_output(
        ["git", "diff", "--stat", "origin/test", "--", "core/"],
        cwd=REPO,
        text=True,
    )
    assert diff.strip() == "", diff
