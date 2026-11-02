"""Core fixture bot: layout, hours tool, wizard, admin panel."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import ACCEPT_JSON, REPO, SAMPLE_BOT, app_client, complete_setup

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


# Root README: dev-team README standard (Nov 2026), also synced to Docker Hub.
ROOT_README_HEADINGS = [
    "What it is",
    "Quick start",
    "Configuration",
    "Repo contents",
    "Build and test from source",
    "Versioning and releases",
    "License",
]


def test_root_readme_follows_template() -> None:
    root = (REPO / "README.md").read_text()
    for need in ROOT_README_HEADINGS:
        assert f"## {need}" in root, need
    template = (REPO / "docs" / "bot-readme-template.md").read_text()
    for need in TEMPLATE_HEADINGS:
        assert f"## {need}" in template


def test_sample_adds_tool_wizard_and_admin_panel() -> None:
    assert (SAMPLE_BOT / "tools" / "hours.py").is_file()
    assert (SAMPLE_BOT / "tools" / "ping.py").is_file()
    assert (SAMPLE_BOT / "wizard" / "hours.yaml").is_file()
    assert (SAMPLE_BOT / "admin" / "greeting.yaml").is_file()
    assert not (SAMPLE_BOT / "Dockerfile").exists()


def test_sample_hours_tool_is_registered(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    client.post("/", data={"text": "CALL hours.today {}"}, headers=ACCEPT_JSON)
    logs = client.app.state.store.activity()
    assert any(
        r["action"] == "tool_call" and "hours.today" in r["detail"] and "ok" in r["detail"]
        for r in logs
    )
    assert client.app.state.store.get_setting("wiz_hours") == "7:00-15:00"
