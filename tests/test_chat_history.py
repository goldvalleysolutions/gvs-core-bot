"""Chat history: conversations per owner, IDOR, delete, migration, retention, Data tab."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from core.store import BotStore
from core.store.conversations import DAY, make_title
from tests.conftest import admin_login, app_client, complete_setup, html_post

JSON = {"accept": "application/json"}


def _send(client, text: str, conversation: str = "") -> dict:
    resp = client.post("/", data={"text": text, "conversation": conversation}, headers=JSON)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _client(tmp_path: Path, sample_copy: Path):
    client = app_client(sample_copy, tmp_path / "data")
    complete_setup(client)
    client.cookies.delete("gvs_sid")
    return client


def test_new_chat_reopen_and_title(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    first = _send(client, "What are your opening hours on weekends?")
    cid = first["conversation"]
    assert cid
    again = _send(client, "And holidays?", cid)
    assert again["conversation"] == cid
    other = _send(client, "Totally different topic")["conversation"]
    assert other != cid
    page = client.get(f"/?c={cid}").text
    assert "And holidays?" in page and "Totally different topic" not in page.split("chat-log")[1]
    assert "What are your opening hours on weekends?" in page  # sidebar title
    assert "+ New chat" in page
    fresh = client.get("/?new=1").text
    assert "Say hello" in fresh


def test_visitors_cannot_see_or_delete_each_other(tmp_path: Path, sample_copy: Path) -> None:
    alice = _client(tmp_path, sample_copy)
    cid = _send(alice, "alice secret plan")["conversation"]
    bob = app_client(sample_copy, tmp_path / "data")
    bob.get("/")  # own gvs_uid
    assert bob.get(f"/?c={cid}").status_code == 404
    assert "alice secret plan" not in bob.get("/").text
    # posting into someone else's conversation is refused
    assert bob.post("/", data={"text": "x", "conversation": cid}, headers=JSON).status_code == 404
    resp = html_post(bob, "/chat/delete", {"conversation": cid})
    assert resp.status_code == 404
    assert alice.get(f"/?c={cid}").status_code == 200


def test_admin_conversations_are_separate(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    visitor_cid = _send(client, "as a visitor")["conversation"]
    admin_login(client)
    assert client.get(f"/?c={visitor_cid}").status_code == 404
    admin_cid = _send(client, "as the admin")["conversation"]
    store = client.app.state.store
    assert store.get_conversation("admin:admin", admin_cid)
    client.cookies.delete("gvs_sid")
    assert client.get(f"/?c={admin_cid}").status_code == 404


def test_delete_needs_csrf_and_removes_messages(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    cid = _send(client, "delete me")["conversation"]
    assert client.post("/chat/delete", data={"conversation": cid}).status_code == 403
    resp = html_post(client, "/chat/delete", {"conversation": cid})
    assert resp.status_code == 303
    store = client.app.state.store
    assert store.get_conversation(client.cookies.get("gvs_uid"), cid) is None
    n = store.cx.execute("SELECT COUNT(*) FROM messages WHERE conversation_id=?", (cid,))
    assert n.fetchone()[0] == 0


def test_model_context_is_the_open_conversation(tmp_path: Path, sample_copy: Path) -> None:
    store = BotStore(tmp_path)
    a = store.create_conversation("u1", "a")
    b = store.create_conversation("u1", "b")
    store.add_message("u1", "user", "in a", a)
    store.add_message("u1", "user", "in b", b)
    assert [m["content"] for m in store.recent_messages("u1", conversation_id=a)] == ["in a"]


def _legacy_db(data: Path) -> None:
    data.mkdir(parents=True)
    cx = sqlite3.connect(data / "bot.db")
    cx.executescript(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY, user_key TEXT NOT NULL,"
        " role TEXT NOT NULL, content TEXT NOT NULL, ts REAL NOT NULL);"
    )
    rows = [
        ("u1", "user", "hello from u1 " + "x" * 80, 100.0),
        ("u1", "assistant", "hi u1", 101.0),
        ("u2", "assistant", "greeting first", 200.0),
        ("u2", "user", "u2 question", 201.0),
        ("mcp:tok", "user", "via mcp", 300.0),
    ]
    cx.executemany("INSERT INTO messages(user_key, role, content, ts) VALUES(?,?,?,?)", rows)
    cx.commit()
    cx.close()


def test_migration_moves_threads_into_conversations(tmp_path: Path) -> None:
    data = tmp_path / "data"
    _legacy_db(data)
    store = BotStore(data)
    assert store.cx.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 5
    u1 = store.list_conversations("u1")
    assert len(u1) == 1 and u1[0]["title"].startswith("hello from u1")
    assert u1[0]["created"] == 100.0 and u1[0]["updated"] == 101.0
    assert [m["content"] for m in store.conversation_messages(u1[0]["id"])][1] == "hi u1"
    u2 = store.list_conversations("u2")
    assert u2[0]["title"] == "u2 question"
    assert len(store.conversation_messages(u2[0]["id"])) == 2
    # MCP turns keep their per-token thread (no web owner): untouched, not lost
    assert store.recent_messages("mcp:tok")[0]["content"] == "via mcp"
    store.close()
    again = BotStore(data)  # idempotent
    assert again.cx.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 2
    assert again.cx.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 5


def test_title_is_truncated() -> None:
    assert make_title("  a   b  ") == "a b"
    assert len(make_title("y" * 200)) == 60 and make_title("y" * 200).endswith("…")


def test_retention_with_fake_clock(tmp_path: Path) -> None:
    store = BotStore(tmp_path)
    now = 1_000 * DAY
    old_v = store.create_conversation("visitor1", "old", now=now - 91 * DAY)
    new_v = store.create_conversation("visitor2", "new", now=now - 89 * DAY)
    old_a = store.create_conversation("admin:admin", "admin old", now=now - 900 * DAY)
    store.add_message("visitor1", "user", "x", old_v)
    store.touch_conversation(old_v, now=now - 91 * DAY)
    store.cx.execute(
        "INSERT INTO activity(ts, actor, action, detail) VALUES(?,?,?,?)",
        (now - 366 * DAY, "a", "old", ""),
    )
    store.cx.execute(
        "INSERT INTO activity(ts, actor, action, detail) VALUES(?,?,?,?)",
        (now - 10 * DAY, "a", "recent", ""),
    )
    out = store.run_retention(now=now)
    assert out == {"visitor_conversations": 1, "admin_conversations": 0, "log_rows": 1}
    assert store.get_conversation("visitor1", old_v) is None
    assert store.get_conversation("visitor2", new_v)
    assert store.get_conversation("admin:admin", old_a)  # admins kept by default
    assert (
        store.cx.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id=?", (old_v,)
        ).fetchone()[0]
        == 0
    )
    assert store.activity()[0]["action"] == "retention.cleanup"
    store.set_setting("retention_admin_days", "30")
    store.set_setting("retention_visitor_days", "0")  # keep forever
    out = store.run_retention(now=now + 1000 * DAY)
    assert out["admin_conversations"] == 1 and out["visitor_conversations"] == 0


def test_data_tab_saves_retention_and_shows_db_size(tmp_path: Path, sample_copy: Path) -> None:
    client = app_client(sample_copy, tmp_path / "data")
    complete_setup(client)
    admin_login(client)
    html_post(client, "/admin/advanced", {"advanced": "1"})
    resp = html_post(
        client,
        "/admin/retention",
        {"retention_visitor_days": "30", "retention_admin_days": "0", "retention_log_days": "x"},
    )
    assert resp.status_code == 303
    store = client.app.state.store
    assert store.retention_days("retention_visitor_days") == 30
    assert store.retention_days("retention_log_days") == 365  # invalid input ignored
    page = client.get("/admin?tab=data").text
    assert "id=db-size" in page and "KB" in page and "Retention saved" not in page
    assert "value='30'" in page
    client.cookies.delete("gvs_sid")
    assert html_post(client, "/admin/retention", {"retention_log_days": "1"}).status_code == 404


def test_startup_runs_retention_once(tmp_path: Path, sample_copy: Path) -> None:
    client = app_client(sample_copy, tmp_path / "data")
    with client:
        time.sleep(0.05)
        actions = [r["action"] for r in client.app.state.store.activity()]
    assert "retention.cleanup" in actions
