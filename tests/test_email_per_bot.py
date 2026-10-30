"""Email (setup step, admin tab, email.send tool) only for bots that declare it."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from core.services.mcp import call_mcp, list_mcp_tools, set_mcp
from core.setup.routes import setup_steps
from core.tools.builtins import email_enabled, tools_for_bot
from tests.conftest import SAMPLE_BOT, app_client, complete_setup, html_post

MODE = "write_without_approval"
EMAIL_STEP = "Set up email (mail server), optional"


def _progress(html: str) -> tuple[int, int]:
    m = re.search(r"Step (\d+) of (\d+)", html)
    assert m, html
    return int(m.group(1)), int(m.group(2))


def _list_items(html: str) -> list[str]:
    return re.findall(r"<li[^>]*>([^<]*)</li>", html.split("<ol class=steps>")[1].split("</ol>")[0])


def _no_email_bot(sample_copy: Path) -> Path:
    path = sample_copy / "bot.yaml"
    data = yaml.safe_load(path.read_text())
    data["tools_allowed"] = [n for n in data["tools_allowed"] if n != "email.send"]
    data["connectors"] = {}
    data["mcp"]["expose"] = [n for n in data["mcp"]["expose"] if n != "email.send"]
    path.write_text(yaml.safe_dump(data))
    return sample_copy


def test_email_enabled_helper() -> None:
    assert email_enabled(None) is False
    assert email_enabled({"tools_allowed": ["notes"], "connectors": {}}) is False
    assert email_enabled({"tools_allowed": ["email.send"], "connectors": {}}) is True
    assert email_enabled({"tools_allowed": [], "connectors": {"smtp": {}}}) is True
    assert tools_for_bot(["notes", "email.send"], None) == ["notes"]
    assert tools_for_bot(["email.send"], {"tools_allowed": ["email.send"]}) == ["email.send"]


def test_core_alone_setup_has_no_email_step(tmp_path: Path) -> None:
    client = app_client(tmp_path / "no-bot", tmp_path)
    steps = setup_steps(None)
    assert not any("email" in s.lower() for s in steps)
    seen = []
    page = client.get("/setup", follow_redirects=True).text
    number, total = _progress(page)
    assert total == len(steps) == len(_list_items(page)) == 4
    seen.append(number)
    html_post(
        client, "/setup", {"step": "bot_admin", "password": "secret12-long", "email": "a@b.c"}
    )
    html_post(client, "/setup", {"step": "access", "access_policy": "anyone"})
    page = client.get("/setup", follow_redirects=True).text
    seen.append(_progress(page)[0])
    html_post(client, "/setup", {"step": "model", "provider": "stub", "model": "stub"})
    page = client.get("/setup", follow_redirects=True).text
    assert "SMTP_HOST" not in page and "mail" not in page.lower()
    seen.append(_progress(page)[0])
    assert seen == [1, 3, 4]
    assert "value=self_test" in page
    html_post(client, "/setup", {"step": "self_test"})
    assert client.app.state.store.is_configured()


def test_core_alone_admin_has_no_email_tab(tmp_path: Path) -> None:
    client = app_client(tmp_path / "no-bot", tmp_path)
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    for url in ("/admin", "/admin?tab=email"):
        page = client.get(url).text
        assert "Bot settings" in page
        assert "data-tab=email" not in page
        assert "panel-email" not in page
        assert "SMTP_HOST" not in page
        assert "Email allowlist" not in page
        assert "aria-selected=true" in page


def test_core_alone_health_has_no_smtp(tmp_path: Path) -> None:
    client = app_client(tmp_path / "no-bot", tmp_path)
    assert client.get("/health").json()["connectors"] == {}


def test_core_alone_chat_email_send_is_clean_refusal(tmp_path: Path) -> None:
    client = app_client(tmp_path / "no-bot", tmp_path)
    store = client.app.state.store
    # A stale allowlist from an older image must not bring email back.
    store.set_setting("tools_allowed", json.dumps(["notes", "email.send"]))
    client = app_client(tmp_path / "no-bot", tmp_path)
    store = client.app.state.store
    assert json.loads(store.get_setting("tools_allowed")) == ["notes"]
    complete_setup(client)
    res = client.post(
        "/",
        data={"text": 'CALL email.send {"to": "a@b.c", "subject": "s", "body": "b"}'},
    )
    assert res.status_code == 200
    assert "email is not available for this bot" in res.text


def test_no_email_bot_hides_tool_step_tab_health(sample_copy: Path, tmp_path: Path) -> None:
    bot = _no_email_bot(sample_copy)
    client = app_client(bot, tmp_path)
    store = client.app.state.store
    manifest = client.app.state.manifest()
    assert email_enabled(manifest) is False
    allowed = json.loads(store.get_setting("tools_allowed"))
    assert "email.send" not in allowed
    assert EMAIL_STEP not in setup_steps(manifest)
    assert "smtp" not in client.get("/health").json()["connectors"]
    set_mcp(store, enabled=True, mode=MODE)
    names = [t["name"] for t in list_mcp_tools(store, manifest, allowed)]
    assert "email.send" not in names
    res = call_mcp(
        store, "email.send", {"to": "a@b.c", "subject": "s", "body": "b"}, "t", allowed, manifest
    )
    assert res["status"] == "error"
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    assert "data-tab=email" not in client.get("/admin").text


def test_hello_like_bot_has_email_step_tab_and_tool(tmp_path: Path) -> None:
    client = TestClient(app_client(SAMPLE_BOT, tmp_path).app, follow_redirects=False)
    store = client.app.state.store
    manifest = client.app.state.manifest()
    assert email_enabled(manifest) is True
    steps = setup_steps(manifest)
    assert EMAIL_STEP in steps
    page = client.get("/setup").text
    assert _progress(page)[1] == len(steps) == len(_list_items(page)) == 6
    allowed = json.loads(store.get_setting("tools_allowed"))
    assert "email.send" in allowed
    set_mcp(store, enabled=True, mode=MODE)
    assert "email.send" in [t["name"] for t in list_mcp_tools(store, manifest, allowed)]
    assert client.get("/health").json()["connectors"]["smtp"]["status"] == "not_configured"
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    page = client.get("/admin?tab=email").text
    assert "data-tab=email" in page and "id=panel-email" in page and "SMTP_HOST" in page
