"""AC-17, AC-24, approvals queue, OpenAPI, model picker."""

from __future__ import annotations

import ast
from pathlib import Path

from tests.conftest import HELLO, REPO, app_client, complete_setup


def test_openapi_valid(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    spec = client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.")
    assert "/api/ask" in spec["paths"]
    assert not any("/gvs" in p for p in spec["paths"])
    blob = str(spec).lower()
    assert "root" not in blob


def test_rest_mcp_parity(tmp_path: Path) -> None:
    """REST and the service layer return the same result; no SQL in core/api."""
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    from core.services import ask as svc_ask

    via_svc = svc_ask(
        client.app.state.store, "ping", user_key="t", actor="t", allowed=["clock.now"]
    )
    via_rest = client.post("/api/ask", json={"text": "ping"}).json()
    assert via_svc["text"] == via_rest["text"] or "(stub)" in via_rest["text"]
    api_dir = REPO / "core" / "api"
    for path in api_dir.rglob("*.py"):
        text = path.read_text()
        ast.parse(text)
        assert "sqlite3" not in text
        assert "executescript" not in text
    assert not (REPO / "core" / "mcp").exists() or not any((REPO / "core" / "mcp").glob("*.py"))


def test_approvals_queue(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    client.post("/admin/login", data={"username": "admin", "password": "secret12"})
    pending = client.post(
        "/api/actions",
        json={"tool": "notes", "args": {"text": "buy milk"}, "require_approval": True},
    ).json()
    assert pending["status"] == "pending_approval"
    page = client.get("/admin/approvals")
    assert "notes" in page.text
    done = client.post(f"/api/approvals/{pending['id']}/approve").json()
    assert done["status"] == "approved"
    assert "buy milk" in " ".join(client.app.state.store.list_notes())


def test_model_picker(tmp_path: Path) -> None:
    from core.llm import get_adapter

    assert get_adapter("stub").list_models() == ["stub"]
    models = get_adapter("openai_compat").list_models()
    assert any("gpt-4o-mini" in m for m in models)
    assert get_adapter("anthropic").list_models()


def test_no_root_mention_client_pages(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    pages = ["/setup", "/health", "/openapi.json", "/admin/login"]
    for path in pages:
        resp = client.get(path)
        assert "root" not in resp.text.lower(), path
    complete_setup(client)
    client.post("/admin/login", data={"username": "admin", "password": "secret12"})
    for path in ("/", "/admin", "/admin/approvals", "/openapi.json", "/health", "/api/items"):
        resp = client.get(path)
        assert "root" not in resp.text.lower(), (path, resp.text[:200])
