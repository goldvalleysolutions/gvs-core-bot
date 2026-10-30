"""Access policy and hardening, desktop + mobile: the setup policy step, Anyone vs
Signed-in users only (chat and a user-level bot page), user login / logout / lockout,
the admin panel behind the admin login, the Users tab, security headers (and no CSP
violations), the visitor rate-limit message, and the Chat badge / sidebar marker."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tests.e2e.conftest import ADMIN_PW
from tests.e2e.helpers import admin_login, send

SHOTS = os.environ.get("GVS_E2E_SHOTS", "")  # optional screenshot directory
USER, USER_PW = "dana", "dana-pass-123"
CALL = 'CALL notes {"text": "%s"}'


def _csp_errors(page: Any) -> list[str]:
    errors: list[str] = []
    page.on(
        "console",
        lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None,
    )
    return errors


def _user_login(page: Any, base: str, pw: str = USER_PW) -> None:
    if "/login" not in page.url:
        page.goto(base + "/login")
    page.fill("#username", USER)
    page.fill("#password", pw)
    page.locator("form[action='/login'] button:not(.password-toggle)").click()
    page.wait_for_load_state()


def _badge(page: Any) -> int:
    return int(page.eval_on_selector(".chat-badge", "b => b.dataset.pending"))


def test_setup_policy_step(page, server, project) -> None:
    page.goto(server.url + "/setup")
    page.fill("#email", "admin@example.com")
    # a short password is refused with an inline error (bypass the browser's minlength check)
    page.eval_on_selector("#password", "el => el.removeAttribute('minlength')")
    page.fill("#password", "short-pw")
    page.click("button:has-text('Save and continue')")
    err = page.locator("#password-error")
    err.wait_for()
    assert "at least 12 characters" in err.inner_text()
    assert page.get_attribute("#password", "aria-invalid") == "true"
    assert page.input_value("#email") == "admin@example.com"
    page.fill("#password", ADMIN_PW)
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("text=Who can use this bot?")
    assert page.is_checked("#policy-anyone")  # the default
    page.click("label.choice:has(#policy-signed_in)")
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("#provider")
    assert server.store.access_policy() == "signed_in"


def test_signed_in_only_blocks_logged_out_then_user_signs_in(page, board, project) -> None:
    errors = _csp_errors(page)
    board.store.set_setting("access_policy", "signed_in")
    board.store.create_user(USER, USER_PW)
    page.goto(board.url + "/")
    page.wait_for_url("**/login?next=*")
    assert page.is_visible("h1:has-text('Sign in')")
    page.goto(board.url + "/r/sample/board")
    page.wait_for_url("**/login?next=%2Fr%2Fsample%2Fboard")
    _user_login(page, board.url)
    page.wait_for_url("**/r/sample/board")
    assert "Ticket board" in page.inner_text("h1")
    page.goto(board.url + "/r/sample/report")
    assert "Admin report" not in page.content()  # admin-only page stays admin
    page.goto(board.url + "/")
    send(page, "hello as dana")
    assert "hello as dana" in page.inner_text("#chat-log")
    assert board.store.list_conversations("user:dana")
    page.goto(board.url + "/admin")
    page.wait_for_url("**/admin/login")  # a user can't reach the admin panel
    page.goto(board.url + "/")
    if project == "mobile":
        page.click("#navToggle")
        page.locator("#mobileMenu button.logout").click()
    else:
        page.locator("nav.desktop button.logout").click()
    page.wait_for_url("**/login")
    page.goto(board.url + "/")
    page.wait_for_url("**/login?next=*")
    assert errors == []


def test_anyone_keeps_chat_and_user_page_open(page, board, project) -> None:
    page.goto(board.url + "/r/sample/board")
    assert "Ticket board" in page.inner_text("h1")
    page.goto(board.url + "/")
    send(page, "hi")
    assert "/login" not in page.url


def test_user_lockout(page, board, project) -> None:
    board.store.create_user(USER, USER_PW)
    page.goto(board.url + "/login")
    for _ in range(5):
        _user_login(page, board.url, pw="wrong-pass")
    assert "Too many failed attempts" in page.inner_text(".toast")
    _user_login(page, board.url)  # right password, still locked
    assert "Too many failed attempts" in page.inner_text(".toast")
    acts = [r["action"] for r in board.store.activity()]
    assert "login.locked" in acts


def test_admin_panel_needs_admin_login(page, board, project) -> None:
    board.store.set_setting("access_policy", "anyone")
    page.goto(board.url + "/admin")
    page.wait_for_url("**/admin/login")
    admin_login(page, board.url)
    assert "settings" in page.inner_text("h1")


def test_users_tab_add_reset_remove(page, board, project) -> None:
    admin_login(page, board.url)
    page.click("#tab-users")
    page.fill("#new_username", "erin")
    page.eval_on_selector("#new_password", "el => el.removeAttribute('minlength')")
    page.fill("#new_password", "too-short")
    page.click("#add-user button:not(.password-toggle)")
    page.wait_for_url("**users=short&for=add")
    assert "at least 12 characters" in page.inner_text("#new_password-error")
    assert board.store.user_by_name("erin") is None
    page.fill("#new_username", "erin")
    page.fill("#new_password", "erin-pass-111")
    page.click("#add-user button:not(.password-toggle)")
    page.wait_for_url("**users=added")
    row = page.locator("#users [data-user=erin]")
    row.wait_for()
    # stacked rows: nothing scrolls sideways (mobile included)
    overflow = page.evaluate(
        "() => [document.documentElement.scrollWidth - document.documentElement.clientWidth,"
        " ...[...document.querySelectorAll('#users, #users .user-row')]"
        ".map(e => e.scrollWidth - e.clientWidth)]"
    )
    assert max(overflow) <= 0, overflow
    box = row.bounding_box()
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= page.viewport_size["width"]
    if project == "mobile" and SHOTS:
        row.scroll_into_view_if_needed()
        page.screenshot(path=str(Path(SHOTS) / "mobile-10-users-stacked.png"))
    row.locator("input[type=password]").fill("erin-pass-234")
    row.locator("button:has-text('Reset password')").click()
    page.wait_for_url("**users=reset")
    from core.store import verify_password

    assert verify_password("erin-pass-234", board.store.user_by_name("erin")["password_hash"])
    page.locator("#users [data-user=erin] button.danger").click()
    page.locator("dialog[open] button.danger").click()
    page.wait_for_url("**users=removed")
    assert page.locator("#users-none").is_visible()
    page.click("label.choice:has(#policy-signed_in)")
    page.click("#policy-form button")
    page.wait_for_url("**users=policy")
    assert board.store.access_policy() == "signed_in"


def test_security_headers_present(page, board, project) -> None:
    errors = _csp_errors(page)
    resp = page.goto(board.url + "/")
    headers = resp.headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert headers["x-content-type-options"] == "nosniff"
    admin_login(page, board.url)
    page.goto(board.url + "/admin?tab=users")
    page.goto(board.url + "/setup")
    assert errors == [], errors


def test_visitor_rate_limit_message(page, board, project) -> None:
    board.store.set_setting("chat_rate_per_min", "1")
    page.goto(board.url + "/")
    send(page, "first")
    send(page, "second")
    last = page.locator(".chat-log li.msg.bot").last.inner_text()
    assert "too quickly" in last


def test_chat_badge_and_sidebar_marker(page, ready, project) -> None:
    admin_login(page, ready.url)
    page.goto(ready.url + "/")
    assert _badge(page) == 0
    send(page, CALL % "one")
    page.locator("li.approval[data-status=pending]").wait_for()
    page.wait_for_function("() => document.querySelector('.chat-badge').dataset.pending === '1'")
    send(page, CALL % "two")
    page.wait_for_function("() => document.querySelector('.chat-badge').dataset.pending === '2'")
    page.reload()
    assert _badge(page) == 2
    if project == "mobile":
        page.click(".side-toggle")
    assert page.locator(".conv .pending-mark").count() == 1
    assert page.locator(".conv .pending-mark").first.is_visible()
    if project == "mobile":
        page.reload()  # sidebar collapsed again
    page.locator("li.approval[data-status=pending] button.approve").first.click()
    page.wait_for_function("() => document.querySelector('.chat-badge').dataset.pending === '1'")
    page.locator("li.approval[data-status=pending] button.deny").first.click()
    page.wait_for_function("() => document.querySelector('.chat-badge').dataset.pending === '0'")
    assert (
        page.locator("li.approval[data-status=denied] + li.msg.bot").inner_text().find("declined")
        >= 0
    )
    page.reload()
    assert page.locator(".conv .pending-mark").count() == 0
    assert page.locator(".pending-approvals").count() == 0
