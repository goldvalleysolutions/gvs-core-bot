"""AC-17, AC-24, approvals queue, no public REST API, model picker."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from tests.conftest import ACCEPT_JSON, REPO, SAMPLE_BOT, app_client, complete_setup, html_post

NO_PUBLIC_API = (
    ("GET", "/openapi.json"),
    ("GET", "/docs"),
    ("GET", "/redoc"),
    ("GET", "/reference"),
    ("POST", "/api/ask"),
    ("GET", "/api/search?q=x"),
    ("GET", "/api/items"),
    ("POST", "/api/actions"),
    ("GET", "/api/approvals"),
    ("POST", "/api/approvals/x/approve"),
    ("GET", "/api/admin/mcp"),
    ("POST", "/api/admin/mcp"),
    ("GET", "/api/admin/mcp/tokens"),
    ("POST", "/api/admin/mcp/tokens"),
)


def test_no_public_rest_api(tmp_path: Path) -> None:
    """MCP is the only external interface: no REST routes, no OpenAPI or docs pages,
    even for a signed-in bot admin. The web UI keeps working."""
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    for method, path in NO_PUBLIC_API:
        resp = client.request(method, path, json={"text": "x"})
        assert resp.status_code in (404, 405), (method, path, resp.status_code)
        assert resp.status_code == 404 or method == "POST", (method, path)
    assert client.app.openapi_url is None and client.app.docs_url is None
    assert not any(str(getattr(r, "path", "")).startswith("/api") for r in client.app.routes)
    assert not (REPO / "core" / "api").exists()
    assert client.get("/").status_code == 200
    assert client.get("/admin").status_code == 200
    assert client.get("/health").status_code == 200
    assert "href=/reference" not in client.get("/admin").text.replace("'", "")


def test_web_chat_service_parity(tmp_path: Path) -> None:
    """Web chat and the service layer return the same result; no SQL in core/mcp."""
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    from core.services import ask as svc_ask

    client2 = app_client(SAMPLE_BOT, tmp_path / "data2")
    complete_setup(client2)
    allowed_tools = json.loads(client.app.state.store.get_setting("tools_allowed") or "[]")
    via_web = client.post("/", data={"text": "ping"}, headers=ACCEPT_JSON).json()
    via_svc = svc_ask(
        client2.app.state.store,
        "ping",
        user_key="visitor",
        actor="visitor",
        source="rest",
        allowed=allowed_tools,
    )
    assert via_svc["text"] == via_web["text"]
    assert via_web["text"]
    for folder in ("mcp",):
        for path in (REPO / "core" / folder).rglob("*.py"):
            text = path.read_text()
            ast.parse(text)
            assert "sqlite3" not in text
            assert "executescript" not in text


def _request(client: object, text: str) -> dict[str, object]:
    """Queue a notes write through the service layer (what MCP write modes call)."""
    from core.services import request_action

    store = client.app.state.store  # type: ignore[attr-defined]
    allowed = json.loads(store.get_setting("tools_allowed") or "[]")
    return request_action(store, "notes", {"text": text}, "admin", allowed, require_approval=True)


def test_approvals_queue(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    pending = _request(client, "buy milk")
    assert pending["status"] == "approval_required"
    page = client.get("/admin")
    assert "Saving a note" in page.text or "notes" in page.text
    html_post(client, f"/chat/approvals/{pending['id']}", {"decision": "approve"})
    assert client.app.state.store.get_approval(pending["id"])["status"] == "approved"
    assert "buy milk" in " ".join(client.app.state.store.list_notes())


def test_write_with_approval_rejected(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    pending = _request(client, "do not write this")
    assert pending["status"] == "approval_required"
    html_post(client, f"/chat/approvals/{pending['id']}", {"decision": "deny"})
    assert client.app.state.store.get_approval(pending["id"])["status"] == "denied"
    assert "do not write this" not in " ".join(client.app.state.store.list_notes())
    logs = client.app.state.store.activity()
    assert any(r["action"] == "approval.decided" and "denied" in r["detail"] for r in logs)


def test_model_picker(tmp_path: Path) -> None:
    from core.llm import get_adapter

    assert get_adapter("stub").list_models() == ["stub"]
    models = get_adapter("openai_compat").list_models()
    assert any("gpt-4o-mini" in m for m in models)
    assert get_adapter("anthropic").list_models()


def test_no_root_mention_client_pages(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    pages = ["/setup", "/health", "/admin/login"]
    for path in pages:
        resp = client.get(path)
        assert "root" not in resp.text.lower(), path
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12-long"})
    paths = ("/", "/admin", "/admin?tab=mcp", "/admin?tab=logs", "/health")
    for path in paths:
        resp = client.get(path)
        assert "root" not in resp.text.lower(), (path, resp.text[:200])
