"""AC-3, AC-4, AC-5, AC-9: allowlist, memory, theme, spend cap, role edits."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import HELLO, app_client, complete_setup


def test_lane_blocks_unlisted_tool(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    resp = client.post("/api/ask", json={"text": "CALL web.browse {}"})
    body = resp.json()
    assert body["blocked"] is True
    logs = client.app.state.store.activity()
    assert any("not_allowed" in r["detail"] and r["action"] == "tool_call" for r in logs)


def test_memory_layers(tmp_path: Path) -> None:
    data = tmp_path / "data"
    client = app_client(HELLO, data)
    complete_setup(client)
    client.post("/", data={"text": "I'm Mike"})
    # restart: new app, same volume
    client2 = app_client(HELLO, data)
    resp = client2.post("/api/ask", json={"text": "What's my name?"})
    assert "Mike" in resp.json()["text"]
    store = client2.app.state.store
    assert store.recent_messages("visitor") or store.recent_messages(
        client2.cookies.get("gvs_uid", "visitor")
    )
    uid = client.cookies.get("gvs_uid") or "visitor"
    # facts persist
    client3 = app_client(HELLO, data)
    assert client3.app.state.store.facts(uid).get("name") == "Mike" or "Mike" in str(
        client3.app.state.store.facts("visitor")
    )
    summaries = client3.app.state.store.summaries(uid) or client3.app.state.store.summaries(
        "visitor"
    )
    assert summaries, "long-term summary written after chat"


def test_seed_on_first_boot(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    role = client.app.state.store.role_text()
    assert "café" in role.lower() or "cafe" in role.lower() or "Hello" in role
    assert client.app.state.store.skills()


def test_role_edit_changes_reply(tmp_path: Path) -> None:
    import secrets

    from core.auth.token import load_private_key, sign_token
    from tests.conftest import TEST_KEY

    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    token = sign_token(load_private_key(TEST_KEY), store.box_id, secrets.token_urlsafe(8))
    client.get(f"/gvs/login?token={token}")
    client.post("/gvs/role", data={"text": "You are Maple, a maple-syrup greeter."})
    resp = client.post("/api/ask", json={"text": "who are you?"})
    assert "Maple" in resp.json()["text"]


def test_theme_edit_changes_css(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    client.post("/admin/login", data={"username": "admin", "password": "secret12"})
    before = client.get("/static/theme.css").text
    client.post("/admin/settings", data={"theme": "colors: {accent: '#ff00aa'}\n"})
    after = client.get("/static/theme.css").text
    assert "#ff00aa" in after
    assert after != before


def test_footer_cannot_be_hidden(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    client.post("/admin/login", data={"username": "admin", "password": "secret12"})
    client.post("/admin/settings", data={"theme": "hide_footer: true\nbrand_name: Hidden\n"})
    for path in ("/", "/admin"):
        text = client.get(path).text
        assert "Powered by Gold Valley Solutions" in text
    setup = client.get("/setup")
    assert setup.status_code in {200, 303}


def test_key_masked_in_admin(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    client.post("/admin/login", data={"username": "admin", "password": "secret12"})
    client.post("/admin/settings", data={"api_key": "key-abcdef1234"})
    text = client.get("/admin").text
    assert "1234" in text
    assert "key-abcdef1234" not in text


def test_spend_cap(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    store.set_setting("llm_provider", "openai_compat")
    store.set_setting("spend_cap", "0.0001")
    store.add_spend(1.0)
    result = client.post("/api/ask", json={"text": "hi"}).json()
    assert result["cap_reached"] is True
    assert any(r["action"] == "cap_reached" for r in store.activity())
    assert "(stub)" in result["text"]
