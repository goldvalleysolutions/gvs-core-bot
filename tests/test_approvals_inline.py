"""Inline approvals: chat card, who may decide, CSRF, decision log, MCP approvals.* tools."""

from __future__ import annotations

import json
from pathlib import Path

from core.loop.agent import WAITING_REPLY
from core.memory.layers import load_messages
from core.services import mcp as mcp_service
from core.services.actions import queue
from tests.conftest import admin_login, app_client, complete_setup, html_post

JSON = {"accept": "application/json"}
CALL = 'CALL notes {"text": "buy milk"}'


def _client(tmp_path: Path, sample_copy: Path):
    client = app_client(sample_copy, tmp_path / "data")
    complete_setup(client)
    client.cookies.delete("gvs_sid")
    return client


def _chat(client, text: str = CALL, conversation: str = "") -> dict:
    resp = client.post("/", data={"text": text, "conversation": conversation}, headers=JSON)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _pending(client) -> dict:
    rows = client.app.state.store.list_approvals("pending")
    assert len(rows) == 1
    return rows[0]


def test_admin_approves_inline_and_action_runs(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    out = _chat(client)
    store = client.app.state.store
    row = _pending(client)
    assert row["owner"] == "admin:admin" and row["conversation_id"] == out["conversation"]
    assert row["summary"] and "buy milk" not in row["summary"]  # safe summary, no raw args
    assert "buy milk" not in " ".join(store.list_notes()), "nothing runs before approval"
    page = client.get(f"/?c={out['conversation']}").text
    assert f"data-approval={row['id']} data-status=pending" in page
    assert "value=approve" in page and "value=deny" in page
    # CSRF required
    assert (
        client.post(f"/chat/approvals/{row['id']}", data={"decision": "approve"}).status_code == 403
    )
    resp = html_post(client, f"/chat/approvals/{row['id']}", {"decision": "approve"})
    assert resp.status_code == 303
    assert "buy milk" in " ".join(store.list_notes())
    decided = store.get_approval(row["id"])
    assert decided["status"] == "approved" and decided["decided_by"] == "admin"
    assert decided["decided_ts"]
    page = client.get(f"/?c={out['conversation']}").text  # survives reload
    assert "data-status=approved" in page and "Ran after approval by admin" in page
    # the chat continues: the model got the result and replied once, after the card
    msgs = store.conversation_messages(out["conversation"])
    assert [m["role"] for m in msgs] == ["user", "assistant", "approval", "assistant"]
    assert msgs[1]["content"] == WAITING_REPLY  # the turn ends at the request, no 2nd call
    assert msgs[-1]["content"].startswith("(stub) The bot admin (admin) approved")
    assert page.index("data-status=approved") < page.index("The bot admin (admin) approved")
    # deciding again never runs it twice
    html_post(client, f"/chat/approvals/{row['id']}", {"decision": "approve"})
    assert " ".join(store.list_notes()).count("buy milk") == 1
    assert len(store.conversation_messages(out["conversation"])) == 4  # no second follow-up


def test_visitor_waits_cannot_decide_and_sees_denial(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    out = _chat(client)
    row = _pending(client)
    page = client.get(f"/?c={out['conversation']}").text
    assert "Waiting for the bot admin" in page and "value=approve" not in page
    assert (
        html_post(client, f"/chat/approvals/{row['id']}", {"decision": "approve"}).status_code
        == 404
    )
    assert client.get(f"/chat/approvals/{row['id']}", headers=JSON).json()["status"] == "pending"
    other = app_client(sample_copy, tmp_path / "data")
    other.get("/")
    assert other.get(f"/chat/approvals/{row['id']}", headers=JSON).status_code == 404
    admin = app_client(sample_copy, tmp_path / "data")
    admin_login(admin)
    chat = admin.get("/").text
    assert "id=needs-approval" in chat and f"/?review={out['conversation']}" in chat
    review = admin.get(f"/?review={out['conversation']}").text
    assert "id=chat-form" not in review and "Read-only" in review and "value=approve" in review
    resp = admin.post(
        f"/chat/approvals/{row['id']}",
        data={"decision": "deny", "reason": "not today", "csrf": admin.cookies.get("gvs_csrf")},
        headers=JSON,
    )
    assert resp.json()["status"] == "denied" and "Denied by admin" in resp.json()["html"]
    # the admin page drops the sidebar item and badge from these numbers, no reload
    assert resp.json()["conversation"] == out["conversation"]
    assert resp.json()["conv_pending"] == 0 and resp.json()["pending"] == 0
    assert "declined" in resp.json()["followup_html"]
    assert "Reason: not today" in resp.json()["followup_html"]
    card = client.get(f"/chat/approvals/{row['id']}", headers=JSON).json()
    assert card["status"] == "denied" and "not today" in card["html"]
    assert "conv_pending" not in card and "pending" not in card  # admin-only numbers
    assert "declined" in card["followup_html"]  # the visitor's poll gets the reply too
    assert "buy milk" not in " ".join(client.app.state.store.list_notes())


def test_decision_log_under_logs(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    _chat(client)
    row = _pending(client)
    html_post(client, f"/chat/approvals/{row['id']}", {"decision": "deny"})
    html_post(client, "/admin/advanced", {"advanced": "1"})
    logs = client.get("/admin?tab=logs").text
    assert "id=decisions" in logs and "Denied" in logs and row["summary"].split(" ·")[0] in logs
    acts = [r["action"] for r in client.app.state.store.activity()]
    assert "approval.requested" in acts and "approval.decided" in acts


def test_approval_rows_stay_out_of_model_context(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    out = _chat(client)
    store = client.app.state.store
    roles = [m["role"] for m in store.conversation_messages(out["conversation"])]
    assert roles == ["user", "assistant", "approval"]
    ctx = load_messages(store, "x", out["conversation"])
    # the canned waiting reply is dropped too: a live model copied it instead of calling
    # the tool on the next request (live pass, gpt-4o-mini)
    assert [m.role for m in ctx] == ["user"]


def test_second_request_in_same_chat_queues_again(tmp_path: Path, sample_copy: Path) -> None:
    from core.llm.stub import StubAdapter

    seen: list[list[str]] = []
    real = StubAdapter.chat

    def spy(self, messages, tools, model=""):
        seen.append([m.content for m in messages])
        return real(self, messages, tools, model)

    client = _client(tmp_path, sample_copy)
    StubAdapter.chat = spy
    try:
        out = _chat(client)
        _chat(client, 'CALL notes {"text": "second"}', out["conversation"])
    finally:
        StubAdapter.chat = real
    assert len(client.app.state.store.list_approvals("pending")) == 2
    # not in the transcript, and not in the system prompt's long-term summaries either
    # (live pass 2: gpt-4o-mini copied it from there)
    assert all(WAITING_REPLY not in part for turn in seen for part in turn)


def test_stream_emits_approval_step_with_id(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    resp = client.post("/", data={"text": CALL}, headers={"accept": "text/event-stream"})
    frames = [f for f in resp.text.split("\n\n") if f.startswith("event: step")]
    steps = [json.loads(f.split("data: ", 1)[1]) for f in frames]
    approval = [s for s in steps if s["type"] == "approval"]
    assert approval and approval[0]["id"] == _pending(client)["id"]
    assert "buy milk" not in resp.text.split("event: reply")[0]


def test_mcp_approvals_tools_respect_token_scope(tmp_path: Path, sample_copy: Path) -> None:
    client = _client(tmp_path, sample_copy)
    store = client.app.state.store
    store.set_mcp_enabled(True)
    store.set_mcp_mode("write_without_approval")
    allowed = json.loads(store.get_setting("tools_allowed"))
    asked = queue(store, "notes", {"text": "from mcp"}, "mcp:ci", source="mcp")
    assert asked["status"] == "approval_required" and asked["approval_id"]
    marker = mcp_service.set_token_scope("write_with_approval")
    try:
        names = [t["name"] for t in mcp_service.list_mcp_tools(store, None, allowed)]
        assert "approvals.approve" not in names
        refused = mcp_service.call_mcp(
            store, "approvals.approve", {"id": asked["id"]}, "mcp:ci", allowed, None
        )
        assert refused["status"] == "error"
    finally:
        mcp_service.reset_token_scope(marker)
    names = [t["name"] for t in mcp_service.list_mcp_tools(store, None, allowed)]
    assert {"approvals.list", "approvals.approve", "approvals.deny"} <= set(names)
    listed = mcp_service.call_mcp(store, "approvals.list", {}, "mcp:boss", allowed, None)
    assert [p["id"] for p in listed["pending"]] == [asked["id"]]
    done = mcp_service.call_mcp(
        store, "approvals.approve", {"id": asked["id"]}, "mcp:boss", allowed, None
    )
    assert done["status"] == "executed" and "from mcp" in " ".join(store.list_notes())
    status = mcp_service.call_mcp(
        store, "get_request", {"id": asked["id"]}, "mcp:ci", allowed, None
    )
    assert status["status"] == "approved"
    second = queue(store, "notes", {"text": "nope"}, "mcp:ci", source="mcp")
    denied = mcp_service.call_mcp(
        store, "approvals.deny", {"id": second["id"], "reason": "no"}, "mcp:boss", allowed, None
    )
    assert denied == {"status": "refused", "id": second["id"], "reason": "no"}
    assert store.get_approval(second["id"])["decided_by"] == "mcp:boss"


def test_follow_up_failure_keeps_the_decision(
    tmp_path: Path, sample_copy: Path, monkeypatch
) -> None:
    from core.llm.stub import StubAdapter

    client = _client(tmp_path, sample_copy)
    admin_login(client)
    out = _chat(client)
    row = _pending(client)

    def boom(*_a, **_k):
        raise RuntimeError("provider down")

    monkeypatch.setattr(StubAdapter, "chat", boom)
    resp = client.post(
        f"/chat/approvals/{row['id']}",
        data={"decision": "approve", "csrf": client.cookies.get("gvs_csrf")},
        headers=JSON,
    )
    assert resp.json()["status"] == "approved" and resp.json()["followup_html"] == ""
    store = client.app.state.store
    assert "buy milk" in " ".join(store.list_notes())
    assert len(store.conversation_messages(out["conversation"])) == 3
    assert any(r["action"] == "llm_error" for r in store.activity())


def _spy_inputs(monkeypatch) -> list[tuple[str, str, str]]:
    """Every model input (system prompt, transcript, tool results and tool schemas) as text."""
    from core.llm.stub import StubAdapter

    seen: list[tuple[str, str, str]] = []
    real = StubAdapter.chat

    def spy(self, messages, tools, model=""):
        blob = json.dumps([[m.role, m.content] for m in messages] + [tools], ensure_ascii=False)
        system = next((m.content for m in messages if m.role == "system"), "")
        seen.append(("followup" if not tools else "turn", blob, system))
        return real(self, messages, tools, model)

    monkeypatch.setattr(StubAdapter, "chat", spy)
    return seen


def test_leak_audit_pending_turn_never_reaches_model_input(
    tmp_path: Path, sample_copy: Path, monkeypatch
) -> None:
    """Leak audit: a pending-approval turn or card text must not reach the model through
    the transcript, summaries, facts, lessons, titles, the system prompt or tool schemas
    (chat, approve follow-up, deny follow-up, a third request) nor MCP ``ask`` context."""
    seen = _spy_inputs(monkeypatch)
    client = _client(tmp_path, sample_copy)
    admin_login(client)
    store = client.app.state.store
    # exercise the facts and lessons layers in the same turns
    first = 'CALL notes {"text": "I am Mike, remember oat milk"}'
    out = _chat(client, first)
    conv = out["conversation"]
    aid1 = _pending(client)["id"]
    html_post(client, f"/chat/approvals/{aid1}", {"decision": "approve"})
    _chat(client, 'CALL notes {"text": "gym"}', conv)
    aid2 = _pending(client)["id"]
    html_post(client, f"/chat/approvals/{aid2}", {"decision": "deny", "reason": "no"})
    _chat(client, 'CALL notes {"text": "third"}', conv)
    aid3 = _pending(client)["id"]
    assert store.facts("admin:admin") or store.lessons("admin:admin")  # layers were written

    store.set_mcp_enabled(True)
    store.set_mcp_mode("write_with_approval")
    allowed = json.loads(store.get_setting("tools_allowed"))
    for text in ('CALL notes {"text": "via mcp"}', 'CALL notes {"text": "again"}'):
        mcp_service.call_mcp(store, "ask", {"text": text}, "ci", allowed, None)

    card_texts = {r["summary"] for r in store.list_approvals(None, 50)}
    banned = [WAITING_REPLY, "Approval needed", "Waiting for the bot admin", aid1, aid2, aid3]
    banned += sorted(card_texts)
    kinds = [k for k, _, _ in seen]
    assert kinds.count("turn") == 5 and kinds.count("followup") == 2
    for kind, blob, system in seen:
        for bad in banned:
            if bad in card_texts:
                # The card summary may reach the model only as the decided outcome (the
                # follow-up's tool result, then that follow-up reply in the transcript),
                # never via the system prompt (summaries, facts, lessons) or titles.
                assert bad not in system, (kind, bad)
                continue
            assert bad not in blob, (kind, bad)
    titles = " ".join(c["title"] for c in store.list_conversations("admin:admin"))
    assert WAITING_REPLY not in titles and "Approval" not in titles
    assert len(store.list_approvals("pending")) == 3  # 3rd chat + 2 MCP asks queued again
