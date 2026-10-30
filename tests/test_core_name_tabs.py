"""Core's own name is "Core Bot" (bot.yaml name overrides); admin tabs are one strip."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import SAMPLE_BOT, app_client, complete_setup, html_post


def _admin(client) -> str:  # type: ignore[no-untyped-def]
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    return client.get("/admin").text


def test_core_alone_is_core_bot(tmp_path: Path) -> None:
    client = app_client(tmp_path / "no-bot", tmp_path)
    assert "<h1>Set up Core Bot</h1>" in client.get("/setup").text
    page = _admin(client)
    assert "<h1>Core Bot settings</h1>" in page
    title = re.search(r"<title>(.*?)</title>", page)
    assert title and "Core Bot settings" in title.group(1)


def test_bot_name_overrides_core_name(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    client = app_client(SAMPLE_BOT, data)
    page = _admin(client)
    assert "<h1>Sample Bot settings</h1>" in page
    title = re.search(r"<title>(.*?)</title>", page)
    assert title and "Sample Bot settings" in title.group(1)
    assert "Core Bot" not in page


def test_admin_tabs_are_one_aria_tablist(tmp_path: Path) -> None:
    page = _admin(app_client(tmp_path / "no-bot", tmp_path))
    assert page.count("role=tablist") == 1
    assert page.count("aria-selected=true") == 1
    css = (Path(__file__).resolve().parents[1] / "core/ui/gvs.css").read_text()
    block = css[css.index(".tabs [role=tab] {") : css.index(".tabs [role=tab]:hover")]
    assert "border: 0;" in block and "border-bottom: 2px solid transparent" in block
    assert "overflow-x: auto" in css[css.index(".tabs {") :]
