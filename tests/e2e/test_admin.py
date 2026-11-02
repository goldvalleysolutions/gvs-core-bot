"""Admin: tabs, Advanced toggle, MCP tokens (add / snippet / expiry / revoke) + real MCP."""

from __future__ import annotations

import json

import pytest

from tests.e2e.helpers import admin_login, mcp_tools, table_rows, visible_tabs

BASIC = ["Model", "Sample Bot"]
ADVANCED = ["Logs", "MCP", "Data"]


def test_tabs_and_advanced_toggle(page, ready, project) -> None:
    admin_login(page, ready.url)
    tabs = visible_tabs(page)
    assert all(t in tabs for t in BASIC) and not any(t in tabs for t in ADVANCED)
    assert "Approvals" not in tabs, "approvals are decided inline, not in a tab"
    page.click("#tab-bot")
    assert page.is_visible("#panel-bot")
    page.check("#advanced")
    page.wait_for_function("() => !document.getElementById('tab-data').hidden")
    assert all(t in visible_tabs(page) for t in ADVANCED)
    page.reload()
    assert page.is_checked("#advanced") and "MCP" in visible_tabs(page)
    page.click("#tab-logs")
    assert page.is_visible("#panel-logs")
    page.uncheck("#advanced")
    page.wait_for_function("() => document.getElementById('tab-mcp').hidden")


@pytest.fixture
def mcp_admin(page, ready):
    admin_login(page, ready.url)
    page.check("#advanced")
    page.wait_for_function("() => !document.getElementById('tab-mcp').hidden")
    page.click("#tab-mcp")
    page.select_option("#access", "read_only")
    page.click("#panel-mcp form >> text=Save")
    page.wait_for_load_state()
    return page


def test_mcp_token_add_snippet_expiry_revoke(mcp_admin, ready, project) -> None:
    page = mcp_admin
    page.goto(ready.url + "/admin?tab=mcp")
    page.click("text=Add token")
    page.wait_for_selector("#add-token", state="visible")
    page.fill("#token-name", "Claude e2e")
    page.select_option("#token-days", "30")
    page.click("#add-token >> text=Create token")
    page.wait_for_selector("#new-token", state="visible")
    token = page.inner_text("#new-token-value")
    assert token.startswith("mcp_")
    config = json.loads(page.inner_text("#claude-config"))
    server = next(iter(config["mcpServers"].values()))
    assert ready.url + "/mcp" in server["args"]
    assert server["env"]["AUTH_HEADER"] == "Bearer " + token
    assert "claude_desktop_config.json" in page.inner_text("#new-token")

    tools = mcp_tools(ready.url + "/mcp", token)  # real initialize + tools/list
    assert "ask" in tools and tools

    page.click("#new-token >> text=Done")
    page.goto(ready.url + "/admin?tab=mcp")
    assert token not in page.content(), "the token is shown once only"
    rows = table_rows(page, ".token-table")
    assert rows[0][0] == "Claude e2e" and rows[0][4] == "Active"

    page.click("text=Adjust expiration")
    dialog = page.locator("dialog[id^=exp-]").first
    dialog.wait_for(state="visible")
    dialog.locator("select").select_option("0")
    dialog.locator("text=Save").click()
    page.wait_for_load_state()
    assert table_rows(page, ".token-table")[0][3] == "Never"

    page.click(".token-table >> text=Revoke")
    page.wait_for_load_state()
    assert table_rows(page, ".token-table")[0][4] == "Revoked"
    with pytest.raises(RuntimeError):
        mcp_tools(ready.url + "/mcp", token)
