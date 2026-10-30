"""Access policy (Anyone / Signed-in users only), user logins, the Users tab, login
lockout, the chat rate limit, security headers, password hashing, MCP token scope, and
approvals in the chat UI (badge, sidebar marker, Needs approval review)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.auth.limits import LoginLimiter, RateLimiter
from core.store import db
from core.store.db import LEGACY_ROUNDS, hash_password, needs_rehash, verify_password
from tests.conftest import admin_login, app_client, complete_setup, html_post

JSON = {"accept": "application/json"}
HTML = {"accept": "text/html"}
CALL = 'CALL notes {"text": "buy milk"}'

SERVICE = """
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from core.sdk import public, user_level

router = APIRouter()


@router.get("/board")
@user_level
def board() -> HTMLResponse:
    return HTMLResponse("<h1>Ticket board</h1>")


@router.get("/report")
def report() -> dict:
    return {"admin": "only"}


@router.post("/hook")
@public
def hook() -> dict:
    return {"ok": True}
"""


def _bot(sample_copy: Path) -> Path:
    (sample_copy / "services").mkdir()
    (sample_copy / "services" / "pages.py").write_text(SERVICE)
    manifest = sample_copy / "bot.yaml"
    manifest.write_text(manifest.read_text() + "services: services/\n")
    return sample_copy


def _client(tmp_path: Path, sample_copy: Path) -> TestClient:
    client = app_client(_bot(sample_copy), tmp_path / "data")
    complete_setup(client)
    client.cookies.delete("gvs_sid")
    return client


def _fresh(client: TestClient) -> TestClient:
    other = TestClient(client.app, follow_redirects=False)
    other.get("/health")
    return other


def _signed_in_only(client: TestClient) -> None:
    client.app.state.store.set_setting("access_policy", "signed_in")


def _add_user(client: TestClient, name: str = "dana", pw: str = "dana-pass-123") -> None:
    client.app.state.store.create_user(name, pw)


def _user_login(client: TestClient, name: str = "dana", pw: str = "dana-pass-123") -> object:
    client.get("/login")
    return html_post(client, "/login", {"username": name, "password": pw})


# --- password hashing -------------------------------------------------------------


def test_pbkdf2_default_is_600k_and_round_count_travels(monkeypatch) -> None:
    monkeypatch.setattr(db, "PBKDF2_ROUNDS", 600_000)
    stored = hash_password("pw")
    assert stored.startswith("pbkdf2_sha256$600000$")
    assert verify_password("pw", stored) and not verify_password("nope", stored)
    assert not needs_rehash(stored)
    assert needs_rehash(hash_password("pw", rounds=1_000))
    assert verify_password("x", "garbage") is False


def test_legacy_hash_verifies_and_is_rehashed_on_login(tmp_path: Path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    store = client.app.state.store
    import hashlib

    salt = b"0123456789abcdef"
    dk = hashlib.pbkdf2_hmac("sha256", b"secret12-long", salt, LEGACY_ROUNDS)
    legacy = salt.hex() + "$" + dk.hex()
    store.cx.execute("UPDATE users SET password_hash=? WHERE username='admin'", (legacy,))
    store.cx.commit()
    assert needs_rehash(legacy) and verify_password("secret12-long", legacy)
    admin_login(client)
    assert client.get("/admin").status_code == 200
    upgraded = store.user_by_name("admin")["password_hash"]
    assert upgraded.startswith("pbkdf2_sha256$") and upgraded != legacy
    assert any(r["action"] == "auth.rehash" for r in store.activity())


# --- policy, setup step, migration ----------------------------------------------------


def test_existing_bots_default_to_anyone(tmp_path: Path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    store = client.app.state.store
    store.cx.execute("DELETE FROM settings WHERE key='access_policy'")
    store.cx.commit()
    reopened = app_client(sample_copy, tmp_path / "data")
    assert reopened.app.state.store.access_policy() == "anyone"
    assert reopened.get("/", headers=HTML).status_code == 200


def test_setup_has_access_step_and_saves_choice(tmp_path: Path) -> None:
    from tests.conftest import SAMPLE_BOT

    client = app_client(SAMPLE_BOT, tmp_path / "data")
    client.get("/setup")
    html_post(
        client, "/setup", {"step": "bot_admin", "password": "secret12-long", "email": "a@b.c"}
    )
    page = client.get("/setup").text
    assert "Who can use this bot?" in page and "value=signed_in" in page
    assert "Step 2 of" in page
    html_post(client, "/setup", {"step": "access", "access_policy": "signed_in"})
    assert client.app.state.store.access_policy() == "signed_in"
    assert "value=model" in client.get("/setup").text


def test_setup_access_step_compat_for_old_clients(tmp_path: Path) -> None:
    """Old helpers post the model step right after bot_admin: Anyone is kept."""
    from tests.conftest import SAMPLE_BOT

    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)  # posts bot_admin then model (no access step)
    assert client.app.state.store.is_configured()
    assert client.app.state.store.access_policy() == "anyone"


# --- signed-in only: chat, user pages, user login ---------------------------------------


def test_signed_in_policy_blocks_logged_out_chat_and_user_pages(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    _signed_in_only(client)
    anon = _fresh(client)
    resp = anon.get("/", headers=HTML)
    assert resp.status_code == 303 and resp.headers["location"] == "/login?next=%2F"
    assert anon.post("/", data={"text": "hi"}, headers=JSON).status_code == 401
    board = anon.get("/r/sample/board", headers=HTML)
    assert board.status_code == 303 and "next=%2Fr%2Fsample%2Fboard" in board.headers["location"]
    assert anon.get("/r/sample/board", headers=JSON).status_code == 401
    assert anon.post("/r/sample/hook").json() == {"ok": True}  # @public stays open
    assert anon.get("/r/sample/report", headers=JSON).status_code == 404


def test_anyone_policy_keeps_chat_and_user_pages_open(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    anon = _fresh(client)
    assert anon.get("/", headers=HTML).status_code == 200
    assert "Ticket board" in anon.get("/r/sample/board").text
    assert anon.get("/r/sample/report", headers=JSON).status_code == 404  # admin-only


def test_user_login_scopes_chat_per_user_and_logout(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    _signed_in_only(client)
    _add_user(client)
    user = _fresh(client)
    bad = _user_login(user, pw="wrong-pass")
    assert bad.status_code == 401
    ok = _user_login(user)
    assert ok.status_code == 303 and ok.headers["location"] == "/"
    sid = user.cookies.get("gvs_sid")
    assert sid
    out = user.post("/", data={"text": "hello from dana"}, headers=JSON).json()
    store = client.app.state.store
    assert store.get_conversation("user:dana", out["conversation"])
    # same user on another device sees the same history (not per gvs_uid)
    device2 = _fresh(client)
    _user_login(device2)
    assert "hello from dana" in device2.get("/", headers=HTML).text
    assert "Log out dana" in device2.get("/").text
    assert "Ticket board" in device2.get("/r/sample/board").text
    assert device2.get("/r/sample/report", headers=JSON).status_code == 404
    html_post(device2, "/logout")
    assert device2.get("/", headers=HTML).status_code == 303
    assert store.session(device2.cookies.get("gvs_sid") or "x") is None


def test_open_redirect_blocked_on_login(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    _add_user(client)
    user = _fresh(client)
    user.get("/login")
    resp = html_post(
        user, "/login", {"username": "dana", "password": "dana-pass-123", "next": "//evil.example"}
    )
    assert resp.headers["location"] == "/"


def test_admin_panel_always_needs_admin_login(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    _add_user(client)
    user = _fresh(client)
    _user_login(user)
    resp = user.get("/admin")
    assert resp.status_code == 303 and resp.headers["location"] == "/admin/login"
    login_page = user.get("/admin/login")  # no redirect loop for a signed-in user
    assert login_page.status_code == 200 and "Bot admin login" in login_page.text
    assert html_post(user, "/admin/users", {"action": "add"}).status_code == 404
    assert user.get("/admin/api-key").status_code == 404
    # an admin username can't sign in on the user page, and vice versa
    assert _user_login(_fresh(client), "admin", "secret12-long").status_code == 401
    other = _fresh(client)
    other.get("/admin/login")
    resp = html_post(other, "/admin/login", {"username": "dana", "password": "dana-pass-123"})
    assert resp.status_code == 401


# --- Users tab ----------------------------------------------------------------------------


def test_users_tab_add_reset_remove_and_policy(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    page = client.get("/admin?tab=users").text
    assert "id=tab-users" in page and "Who can use this bot?" in page
    store = client.app.state.store
    assert (
        html_post(
            client,
            "/admin/users",
            {"action": "add", "new_username": "x", "new_password": "longenough"},
        )
        .headers["location"]
        .endswith("users=bad_name")
    )
    assert (
        html_post(
            client,
            "/admin/users",
            {"action": "add", "new_username": "erin", "new_password": "short"},
        )
        .headers["location"]
        .endswith("users=short&for=add")
    )
    html_post(
        client,
        "/admin/users",
        {"action": "add", "new_username": "erin", "new_password": "erin-pass-111"},
    )
    assert [u["username"] for u in store.list_users()] == ["erin"]
    assert "data-user=erin" in client.get("/admin?tab=users").text
    erin = _fresh(client)
    _user_login(erin, "erin", "erin-pass-111")
    assert erin.get("/").status_code == 200 and "Log out erin" in erin.get("/").text
    html_post(
        client, "/admin/users", {"action": "reset", "username": "erin", "password": "erin-pass-234"}
    )
    assert "Log out erin" not in erin.get("/").text  # reset signs old sessions out
    assert _user_login(_fresh(client), "erin", "erin-pass-111").status_code == 401
    assert _user_login(_fresh(client), "erin", "erin-pass-234").status_code == 303
    html_post(client, "/admin/users", {"action": "policy", "access_policy": "signed_in"})
    assert store.access_policy() == "signed_in"
    html_post(client, "/admin/users", {"action": "remove", "username": "erin"})
    assert store.list_users() == []
    assert _user_login(_fresh(client), "erin", "erin-pass-234").status_code == 401
    assert (
        html_post(client, "/admin/users", {"action": "remove", "username": "admin"})
        .headers["location"]
        .endswith("users=missing")
    )  # admins can't be removed here
    acts = {r["action"] for r in store.activity()}
    assert {"user.added", "user.password_reset", "user.removed", "access.policy"} <= acts


# --- lockout -------------------------------------------------------------------------------


def test_user_login_lockout_after_five_failures(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    _add_user(client)
    user = _fresh(client)
    for _ in range(4):
        assert _user_login(user, pw="wrong-pass").status_code == 401
    fifth = _user_login(user, pw="wrong-pass")
    assert fifth.status_code == 429 and "15 minutes" in fifth.text
    locked = _user_login(user)  # right password, still locked
    assert locked.status_code == 429 and "Too many failed attempts" in locked.text
    acts = [r["action"] for r in client.app.state.store.activity()]
    assert acts.count("login.failed") == 5 and "login.locked" in acts


def test_admin_login_lockout(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    other = _fresh(client)
    other.get("/admin/login")
    for _ in range(5):
        resp = html_post(other, "/admin/login", {"username": "admin", "password": "nope"})
    assert resp.status_code == 429
    resp = html_post(other, "/admin/login", {"username": "admin", "password": "secret12-long"})
    assert resp.status_code == 429


def test_limiter_unit_window_and_ip_separation() -> None:
    lim = LoginLimiter(max_failures=2, lock_s=60)
    assert not lim.failed("user", "A", "1.1.1.1", now=0)
    assert lim.failed("user", "a", "1.1.1.1", now=1)  # case-insensitive account
    assert lim.locked_for("user", "a", "1.1.1.1", now=2) > 0
    assert lim.locked_for("user", "a", "2.2.2.2", now=2) == 0  # other IP
    assert lim.locked_for("user", "a", "1.1.1.1", now=62) == 0  # lock expires
    rate = RateLimiter(window_s=60)
    assert rate.allow("k", 2, now=0) and rate.allow("k", 2, now=1)
    assert not rate.allow("k", 2, now=2)
    assert rate.allow("k", 2, now=61)
    assert rate.allow("k", 0)  # 0 = off


# --- chat rate limit ---------------------------------------------------------------------


def test_visitor_chat_rate_limit(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    client.app.state.store.set_setting("chat_rate_per_min", "2")
    visitor = _fresh(client)
    visitor.get("/", headers=HTML)
    assert visitor.post("/", data={"text": "one"}, headers=JSON).status_code == 200
    assert visitor.post("/", data={"text": "two"}, headers=JSON).status_code == 200
    third = visitor.post("/", data={"text": "three"}, headers=JSON)
    assert third.status_code == 429 and third.json()["error"] == "rate"
    assert "too quickly" in third.json()["text"] and third.headers["retry-after"] == "60"
    sse = visitor.post("/", data={"text": "four"}, headers={"accept": "text/event-stream"})
    assert "too quickly" in sse.text
    assert any(r["action"] == "chat.rate_limited" for r in client.app.state.store.activity())
    admin_login(client)
    for i in range(4):  # admins are not limited
        assert client.post("/", data={"text": f"a{i}"}, headers=JSON).status_code == 200


# --- headers, cookies --------------------------------------------------------------------


def test_security_headers_on_http(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    resp = client.get("/login")
    csp = resp.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert "strict-transport-security" not in resp.headers
    assert "secure" not in resp.headers.get("set-cookie", "").lower()


def test_https_adds_hsts_and_secure_cookies(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    secure = TestClient(client.app, base_url="https://bot.example", follow_redirects=False)
    resp = secure.get("/admin/login")
    assert resp.headers["strict-transport-security"].startswith("max-age=31536000")
    secure.cookies.set("gvs_csrf", resp.cookies.get("gvs_csrf") or "", domain="bot.example")
    token = secure.cookies.get("gvs_csrf")
    login = secure.post(
        "/admin/login", data={"username": "admin", "password": "secret12-long", "csrf": token}
    )
    cookie = login.headers["set-cookie"]
    assert "gvs_sid=" in cookie and "Secure" in cookie and "Max-Age=86400" in cookie


def test_forwarded_proto_only_from_trusted_proxy(tmp_path, sample_copy, monkeypatch) -> None:
    client = _client(tmp_path, sample_copy)
    fwd = {"x-forwarded-proto": "https"}
    assert "strict-transport-security" not in client.get("/health", headers=fwd).headers
    monkeypatch.setenv("GVS_TRUSTED_PROXIES", "testclient")
    assert "strict-transport-security" in client.get("/health", headers=fwd).headers


def test_session_cookie_max_age(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    resp = html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    assert "Max-Age=86400" in resp.headers["set-cookie"]


# --- MCP per-token scope ---------------------------------------------------------------


def test_mcp_token_scope_can_be_adjusted(tmp_path, sample_copy) -> None:
    from core.services.mcp import issue_token

    client = _client(tmp_path, sample_copy)
    admin_login(client)
    store = client.app.state.store
    store.set_setting("ui_advanced", "1")
    tid = issue_token(store, "t", scope="")["id"]
    assert "Adjust scope" in client.get("/admin?tab=mcp").text
    html_post(client, f"/admin/mcp/tokens/{tid}/scope", {"scope": "read_only"})
    assert store.get_mcp_token(tid)["scope"] == "read_only"
    html_post(client, f"/admin/mcp/tokens/{tid}/scope", {"scope": "bogus"})
    assert store.get_mcp_token(tid)["scope"] == ""


# --- approvals in the chat UI ----------------------------------------------------------


def test_badge_marker_needs_approval_group_and_read_only_review(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    store = client.app.state.store
    own = client.post("/", data={"text": CALL}, headers=JSON).json()["conversation"]
    page = client.get(f"/?c={own}").text
    assert "class=chat-badge data-pending=1" in page
    assert "class=pending-mark" in page and "id=needs-approval" not in page
    visitor = _fresh(client)
    visitor.get("/", headers=HTML)
    theirs = visitor.post("/", data={"text": CALL}, headers=JSON).json()["conversation"]
    page = client.get("/").text
    assert "data-pending=2" in page and f"href='/?review={theirs}'" in page
    review = client.get(f"/?review={theirs}")
    assert review.status_code == 200 and "id=chat-form" not in review.text
    assert "Read-only" in review.text and "value=approve" in review.text
    # the admin cannot chat into the visitor's thread
    assert (
        client.post("/", data={"text": "hi", "conversation": theirs}, headers=JSON).status_code
        == 404
    )
    # a visitor can't open the review view
    assert visitor.get(f"/?review={theirs}", headers=HTML).status_code == 404
    aid = next(r for r in store.list_approvals("pending") if r["conversation_id"] == theirs)["id"]
    resp = client.post(
        f"/chat/approvals/{aid}",
        data={"decision": "approve", "csrf": client.cookies.get("gvs_csrf")},
        headers=JSON,
    )
    assert resp.json()["pending"] == 1
    nojs = html_post(
        client, f"/chat/approvals/{store.list_approvals('pending')[0]['id']}", {"decision": "deny"}
    )
    assert nojs.headers["location"] == f"/?c={own}"
    assert "data-pending=0 hidden" in client.get("/").text
    assert "id=needs-approval" not in client.get("/").text


def test_deny_follow_up_says_admin_declined(tmp_path, sample_copy) -> None:
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    conv = client.post("/", data={"text": CALL}, headers=JSON).json()["conversation"]
    aid = client.app.state.store.list_approvals("pending")[0]["id"]
    data = client.post(
        f"/chat/approvals/{aid}",
        data={"decision": "deny", "csrf": client.cookies.get("gvs_csrf")},
        headers=JSON,
    ).json()
    assert "declined" in data["followup_html"] and "unavailable" not in data["followup_html"]
    last = client.app.state.store.conversation_messages(conv)[-1]["content"]
    assert "DECLINED BY THE ADMIN" in last


@pytest.mark.parametrize("path", ["/login", "/", "/admin/login"])
def test_no_inline_script_in_pages(tmp_path, sample_copy, path) -> None:
    client = _client(tmp_path, sample_copy)
    text = client.get(path, headers=HTML).text
    import re

    for tag in re.findall(r"<script[^>]*>", text):
        assert "src=" in tag or "application/json" in tag, tag
    assert " on" + "click=" not in text and "javascript:" not in text


def test_user_passwords_need_12_characters_inline_errors(tmp_path: Path, sample_copy: Path) -> None:
    """Add and reset refuse <12 characters with an inline error by the field."""
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    resp = html_post(
        client, "/admin/users", {"action": "add", "new_username": "fay", "new_password": "x" * 11}
    )
    assert resp.headers["location"] == "/admin?tab=users&users=short&for=add"
    page = client.get(resp.headers["location"]).text
    assert "id=new_password-error role=alert" in page
    assert "Use at least 12 characters for the password." in page
    assert client.app.state.store.user_by_name("fay") is None
    html_post(
        client, "/admin/users", {"action": "add", "new_username": "fay", "new_password": "x" * 12}
    )
    assert client.app.state.store.user_by_name("fay") is not None
    resp = html_post(
        client, "/admin/users", {"action": "reset", "username": "fay", "password": "y" * 11}
    )
    assert resp.headers["location"] == "/admin?tab=users&users=short&for=fay"
    page = client.get(resp.headers["location"]).text
    uid = client.app.state.store.user_by_name("fay")["id"]
    assert f"id=reset-{uid}-error role=alert" in page
    assert _user_login(_fresh(client), "fay", "x" * 12).status_code == 303


def test_existing_short_password_hashes_still_sign_in(tmp_path: Path, sample_copy: Path) -> None:
    """The 12-character rule is for new passwords only; old (short) hashes keep working."""
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    store = client.app.state.store
    store.create_user("old", "short1")  # store-level: bypasses the form rule, like old data
    assert _user_login(_fresh(client), "old", "short1").status_code == 303


def test_password_problem_rule() -> None:
    from core.store.db import password_problem

    assert password_problem("") and password_problem("a" * 11)
    assert password_problem("a" * 12) == ""
