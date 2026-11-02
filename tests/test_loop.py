"""AC-3, AC-4, AC-5, AC-9: allowlist, memory, theme, spend cap, role edits."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import ACCEPT_JSON, SAMPLE_BOT, app_client, complete_setup, html_post


def test_lane_blocks_unlisted_tool(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    resp = client.post("/", data={"text": "CALL web.browse {}"}, headers=ACCEPT_JSON)
    body = resp.json()
    assert body["blocked"] is True
    logs = client.app.state.store.activity()
    assert any("not_allowed" in r["detail"] and r["action"] == "tool_call" for r in logs)


def test_memory_layers(tmp_path: Path) -> None:
    data = tmp_path / "data"
    client = app_client(SAMPLE_BOT, data)
    complete_setup(client)
    client.post("/", data={"text": "I'm Mike"}, headers=ACCEPT_JSON)
    # restart: new app, same volume, same browser (its gvs_uid cookie)
    client2 = app_client(SAMPLE_BOT, data)
    client2.cookies.set("gvs_uid", client.cookies.get("gvs_uid") or "")
    resp = client2.post("/", data={"text": "What's my name?"}, headers=ACCEPT_JSON)
    assert "Mike" in resp.json()["text"]
    store = client2.app.state.store
    assert store.recent_messages("visitor") or store.recent_messages(
        client2.cookies.get("gvs_uid", "visitor")
    )
    uid = client.cookies.get("gvs_uid") or "visitor"
    # facts persist
    client3 = app_client(SAMPLE_BOT, data)
    assert client3.app.state.store.facts(uid).get("name") == "Mike" or "Mike" in str(
        client3.app.state.store.facts("visitor")
    )
    summaries = client3.app.state.store.summaries(uid) or client3.app.state.store.summaries(
        "visitor"
    )
    assert summaries, "long-term summary written after chat"


def test_seed_on_first_boot(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    role = client.app.state.store.role_text()
    assert "café" in role.lower() or "cafe" in role.lower() or "Hello" in role
    assert client.app.state.store.skills()


def test_role_edit_changes_reply(tmp_path: Path) -> None:
    import secrets

    from core.auth.token import load_private_key, sign_token
    from tests.conftest import TEST_KEY

    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    token = sign_token(load_private_key(TEST_KEY), store.bot_id, secrets.token_urlsafe(8))
    client.get(f"/gvs/login?token={token}")
    html_post(client, "/gvs/role", {"text": "You are Maple, a maple-syrup greeter."})
    resp = client.post("/", data={"text": "who are you?"}, headers=ACCEPT_JSON)
    assert "Maple" in resp.json()["text"]
    assert any(r["action"] == "role_edit" for r in store.activity())


def test_skill_edit_is_logged(tmp_path: Path) -> None:
    import secrets

    from core.auth.token import load_private_key, sign_token
    from tests.conftest import TEST_KEY

    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    token = sign_token(load_private_key(TEST_KEY), store.bot_id, secrets.token_urlsafe(8))
    client.get(f"/gvs/login?token={token}")
    html_post(client, "/gvs/skills", {"name": "faq", "text": "Updated FAQ skill body"})
    names = {row["name"]: row["text"] for row in store.skills()}
    assert names["faq"] == "Updated FAQ skill body"
    assert any(r["action"] == "skill_edit" and "faq" in r["detail"] for r in store.activity())


def test_theme_edit_changes_css(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "abcdefghijkl"})
    before = client.get("/static/theme.css").text
    html_post(client, "/admin/settings", {"theme": "colors: {accent: '#ff00aa'}\n"})
    after = client.get("/static/theme.css").text
    assert "#ff00aa" in after
    assert after != before


def test_footer_cannot_be_hidden(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "abcdefghijkl"})
    html_post(client, "/admin/settings", {"theme": "hide_footer: true\nbrand_name: Hidden\n"})
    for path in ("/", "/admin"):
        text = client.get(path).text
        assert "Powered by Gold Valley Solutions" in text
    setup = client.get("/setup")
    assert setup.status_code in {200, 303}


def test_key_masked_in_admin(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "abcdefghijkl"})
    store = client.app.state.store
    store.set_setting("llm_provider", "openrouter")
    store.put_secret("LLM_API_KEY", "key-abcdef1234")
    text = client.get("/admin").text
    assert "1234" not in text and "API key:" not in text
    assert "placeholder='******'" in text
    assert "data-reveal-url='/admin/api-key?provider=openrouter'" in text
    assert client.get("/admin/api-key").json() == {"key": ""}  # provider must be named
    shown = client.get("/admin/api-key?provider=openrouter")
    assert shown.json() == {"key": "key-abcdef1234"}
    assert shown.headers["cache-control"] == "no-store"
    client.cookies.clear()
    assert client.get("/admin/api-key").status_code == 404


def test_spend_cap(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    store.set_setting("llm_provider", "openai_compat")
    store.set_setting("spend_cap", "0.0001")
    store.add_spend(1.0)
    result = client.post("/", data={"text": "hi"}, headers=ACCEPT_JSON).json()
    assert result["cap_reached"] is True
    assert any(r["action"] == "cap_reached" for r in store.activity())
    assert "(stub)" in result["text"]


def test_stub_runs_one_call_per_turn(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    resp = client.post("/", data={"text": "CALL clock.now {}"}, headers=ACCEPT_JSON)
    assert resp.status_code == 200
    assert resp.json()["text"].startswith("(stub) ")
    logs = client.app.state.store.activity()
    runs = [r for r in logs if r["action"] == "tool_call" and "tool=clock.now" in r["detail"]]
    assert len(runs) == 1


def test_refused_tool_replies_instead_of_500(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    resp = client.post(
        "/", data={"text": 'CALL email.send {"to": "x@nowhere.test"}'}, headers=ACCEPT_JSON
    )
    assert resp.status_code == 200
    assert "error" in resp.json()["text"]
