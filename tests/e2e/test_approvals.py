"""Inline approvals: approve / deny in chat (desktop + mobile), the card after reload and
reopen, a visitor waiting while the admin decides, MCP approval_required → approve /
deny from Python with token scope, and the decision log under Logs."""

from __future__ import annotations

from typing import Any

from core.services.mcp import issue_token
from tests.e2e.helpers import admin_login, mcp_call, send, table_rows

CALL = 'CALL notes {"text": "%s"}'


def _card(page: Any, status: str) -> Any:
    card = page.locator(f"li.approval[data-status={status}]").last
    card.wait_for(state="visible")
    return card


def _ask_for_action(page: Any, text: str) -> Any:
    send(page, CALL % text)
    return _card(page, "pending")


def test_admin_approves_in_chat_and_card_survives(page, ready, project) -> None:
    admin_login(page, ready.url)
    page.goto(ready.url + "/")
    card = _ask_for_action(page, "order coffee")
    assert "approval needed" in card.inner_text().lower()
    assert "order coffee" not in " ".join(ready.store.list_notes())
    card.locator("button.approve").click()
    done = _card(page, "approved")
    assert "Ran after approval by admin" in done.inner_text()
    assert "order coffee" in " ".join(ready.store.list_notes())
    reply = page.locator("li.approval[data-status=approved] + li.msg.bot")
    reply.wait_for()
    assert "approved" in reply.inner_text()
    page.reload()
    assert "Ran after approval by admin" in _card(page, "approved").inner_text()
    assert "approved" in page.locator("li.approval + li.msg.bot").inner_text()
    cid = page.url.split("c=")[1]
    page.goto(ready.url + "/?new=1")
    page.goto(f"{ready.url}/?c={cid}")  # reopen from history
    _card(page, "approved")
    assert page.locator("li.approval button").count() == 0


def test_admin_denies_in_chat(page, ready, project) -> None:
    admin_login(page, ready.url)
    page.goto(ready.url + "/")
    card = _ask_for_action(page, "delete everything")
    card.locator("button.deny").click()
    denied = _card(page, "denied")
    assert "Denied by admin" in denied.inner_text()
    page.locator("li.approval[data-status=denied] + li.msg.bot").wait_for()
    assert "declined" in page.locator("li.approval + li.msg.bot").inner_text()
    page.reload()
    _card(page, "denied")
    assert page.locator("li.approval + li.msg.bot").count() == 1
    assert "delete everything" not in " ".join(ready.store.list_notes())


def test_visitor_waits_and_sees_the_admins_decision(page, context, browser, ready, project) -> None:
    context.add_cookies([{"name": "gvs_uid", "value": "e2e-visitor-ap", "url": ready.url}])
    page.goto(ready.url + "/")
    card = _ask_for_action(page, "visitor request")
    assert "Waiting for the bot admin" in card.inner_text()
    assert card.locator("button").count() == 0
    admin_ctx = browser.new_context(viewport=page.viewport_size)
    admin = admin_ctx.new_page()
    admin_login(admin, ready.url)
    assert admin.locator(".pending-approvals").count() == 0  # nothing above the tabs
    admin.goto(ready.url + "/")
    if project == "mobile":
        admin.click(".side-toggle")
    group = admin.locator("#needs-approval li.review")
    group.first.wait_for()
    assert "visitor request" in group.first.inner_text()
    group.first.locator("a").click()
    admin.wait_for_url("**/?review=*")
    assert admin.locator("#chat-form").count() == 0 and admin.is_visible("#review-note")
    assert admin.locator("#needs-approval li.review").count() == 1
    assert admin.get_attribute(".chat-badge", "data-pending") == "1"
    admin.evaluate("window.__noReload = 1")
    admin.locator("li.approval button.approve").click()
    admin.locator("li.approval[data-status=approved]").wait_for()
    # live, without a reload: the Needs approval item and group go, the badge drops to 0
    admin.wait_for_function("!document.querySelector('#needs-approval li.review')")
    assert admin.locator("#needs-approval, #needs-approval-h").count() == 0
    assert admin.get_attribute(".chat-badge", "data-pending") == "0"
    assert admin.evaluate("[...document.querySelectorAll('.chat-badge')].every(b => b.hidden)")
    assert admin.evaluate("window.__noReload") == 1
    admin_ctx.close()
    # the visitor's open page updates by itself (poll), and after a reload
    page.locator("li.approval[data-status=approved]").wait_for(timeout=12_000)
    assert "approved" in page.locator("li.approval + li.msg.bot").inner_text()
    page.reload()
    assert "Ran after approval" in _card(page, "approved").inner_text()


def test_mcp_approval_flow_and_decision_log(page, ready, project) -> None:
    store = ready.store
    store.set_mcp_enabled(True)
    store.set_mcp_mode("write_without_approval")
    asker = issue_token(store, "asker", scope="write_with_approval")["token"]
    boss = issue_token(store, "boss", scope="")["token"]
    url = ready.url + "/mcp"

    first = mcp_call(url, asker, "notes", {"text": "via mcp"})
    assert first["status"] == "approval_required" and first["approval_id"]
    assert "via mcp" not in " ".join(store.list_notes())
    refused = mcp_call(url, asker, "approvals.approve", {"id": first["approval_id"]})
    assert refused["status"] == "error", "a token without decide scope is rejected"
    listed = mcp_call(url, boss, "approvals.list")
    assert first["approval_id"] in [p["id"] for p in listed["pending"]]
    done = mcp_call(url, boss, "approvals.approve", {"id": first["approval_id"]})
    assert done["status"] == "executed"
    assert mcp_call(url, asker, "get_request", {"id": first["approval_id"]})["status"] == "approved"
    assert "via mcp" in " ".join(store.list_notes())

    second = mcp_call(url, asker, "notes", {"text": "never"})
    denied = mcp_call(url, boss, "approvals.deny", {"id": second["approval_id"], "reason": "no"})
    assert denied["status"] == "refused"
    status = mcp_call(url, asker, "get_request", {"id": second["approval_id"]})
    assert status["status"] == "denied" and status["reason"] == "no"

    admin_login(page, ready.url)
    page.check("#advanced")
    page.wait_for_function("() => !document.getElementById('tab-logs').hidden")
    page.click("#tab-logs")
    rows = table_rows(page, "#decisions")
    assert [r[1] for r in rows[:2]] == ["mcp:boss", "mcp:boss"]
    assert {r[4] for r in rows[:2]} == {"Approved", "Denied"}
    assert "approval.decided" in page.inner_text("#panel-logs")
