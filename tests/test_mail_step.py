"""Mail account setup step (presets, IMAP/SMTP test) and the admin schedule fields."""

from __future__ import annotations

from pathlib import Path

from core.setup.mail_step import PRESETS, apply_preset, connection_test, smtp_check
from tests.conftest import SAMPLE_BOT, app_client, complete_setup, html_post
from tests.fakeimap import FakeIMAP
from tests.fakesmtp import FakeSMTP
from tests.mailbot import mail_bot


def test_presets_fill_blanks_only() -> None:
    assert {"gmail", "zoho", "m365", "custom"} <= set(PRESETS)
    out = apply_preset({"mail_preset": "m365", "SMTP_HOST": "", "IMAP_HOST": "mine.example"})
    assert out["SMTP_HOST"] == "smtp.office365.com" and out["IMAP_HOST"] == "mine.example"
    assert apply_preset({"mail_preset": "custom"}) == {"mail_preset": "custom"}


def test_connection_test_pass_and_fail() -> None:
    imap, smtp = FakeIMAP().start(), FakeSMTP().start()
    try:
        values = {
            "IMAP_HOST": "127.0.0.1",
            "IMAP_PORT": str(imap.port),
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": str(smtp.port),
            "SMTP_USER": "owner@example.com",
            "SMTP_PASSWORD": "app-pass",
        }
        assert [ok for ok, _ in connection_test(values, with_imap=True)] == [True, True]
        bad = connection_test({**values, "SMTP_PASSWORD": "nope"}, with_imap=True)
        assert not bad[0][0] and "refused the password" in bad[0][1]
        assert smtp.messages == [] and imap.writes == []  # nothing sent, nothing changed
    finally:
        imap.close()
        smtp.close()
    ok, msg = smtp_check({"SMTP_HOST": "127.0.0.1", "SMTP_PORT": "1"})
    assert not ok and "Nothing answered" in msg


def _to_connectors(client: object) -> None:
    html_post(client, "/setup", {"step": "bot_admin", "password": "abcdefghijkl",
                                 "email": "admin@example.com"})  # fmt: skip
    html_post(client, "/setup", {"step": "model", "provider": "stub", "model": "stub",
                                 "spend_cap": "25"})  # fmt: skip


def test_setup_step_tests_then_saves(tmp_path: Path) -> None:
    client = app_client(mail_bot(tmp_path), tmp_path / "data")
    client.get("/setup")
    _to_connectors(client)
    page = client.get("/setup").text
    assert "Mail provider" in page and "IMAP_HOST" in page and "Test connection" in page
    form = {"step": "connectors", "mail_preset": "gmail", "SMTP_USER": "o@example.com",
            "SMTP_PASSWORD": "x", "action": "test_mail", "SMTP_PORT": "1",
            "IMAP_PORT": "1", "SMTP_HOST": "127.0.0.1", "IMAP_HOST": "127.0.0.1"}  # fmt: skip
    resp = html_post(client, "/setup", form)
    assert resp.status_code == 200 and "FAIL: IMAP" in resp.text and "FAIL: SMTP" in resp.text
    store = client.app.state.store
    assert store.get_secret("IMAP_HOST") is None  # a test saves nothing
    form.pop("action")
    form.update(IMAP_HOST="", SMTP_HOST="", IMAP_PORT="", SMTP_PORT="")
    html_post(client, "/setup", form)
    assert store.get_secret("IMAP_HOST") == "imap.gmail.com"
    assert store.get_secret("SMTP_HOST") == "smtp.gmail.com"
    assert store.get_secret("IMAP_SENT") == "[Gmail]/Sent Mail"


def test_smtp_only_bot_has_no_imap_fields(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    client.get("/setup")
    _to_connectors(client)
    page = client.get("/setup").text
    assert "Mail provider" in page and "IMAP_HOST" not in page


def _admin(tmp_path: Path) -> object:
    client = app_client(mail_bot(tmp_path), tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "abcdefghijkl"})
    return client


def test_admin_edits_schedule_and_timezone(tmp_path: Path) -> None:
    client = _admin(tmp_path)
    page = client.get("/admin").text
    assert "job_schedule_daily_brief" in page and "daily 07:00" in page and "Time zone" in page
    html_post(client, "/admin/settings", {"timezone": "America/New_York",
                                          "job_schedule_daily_brief": "daily 06:30"})  # fmt: skip
    store = client.app.state.store
    assert store.get_setting("timezone") == "America/New_York"
    assert client.app.state.jobs.schedule("daily_brief") == "daily 06:30"


def test_admin_rejects_bad_schedule_or_timezone(tmp_path: Path) -> None:
    client = _admin(tmp_path)
    store = client.app.state.store
    for bad in ({"timezone": "Mars/Base"}, {"job_schedule_daily_brief": "sometimes"},
                {"job_schedule_nope": "off"}):  # fmt: skip
        resp = html_post(client, "/admin/settings", bad)
        assert resp.status_code == 200 and "Not saved:" in resp.text
        typed = next(iter(bad.values()))
        if typed != "off":
            assert f"value='{typed}'" in resp.text  # what was typed comes back
    assert store.get_setting("timezone") in (None, "")
    assert client.app.state.jobs.schedule("daily_brief") == "daily 07:00"


def test_bad_schedule_saves_no_other_edit(tmp_path: Path) -> None:
    client = _admin(tmp_path)
    store = client.app.state.store
    before = (store.get_setting("spend_cap"), store.get_setting("theme"))
    allow = store.get_setting("email_allowlist")
    resp = html_post(client, "/admin/settings", {
        "timezone": "Europe/Berlin", "job_schedule_daily_brief": "every so often",
        "spend_cap": "99", "panel_note": "changed", "wiz_hours": "9-5",
        "SMTP_HOST": "smtp.changed.example", "allowlist": "x@example.com",
    })  # fmt: skip
    assert resp.status_code == 200 and "Not saved:" in resp.text
    assert "value='Europe/Berlin'" in resp.text and "value='every so often'" in resp.text
    assert (store.get_setting("spend_cap"), store.get_setting("theme")) == before
    assert store.get_setting("timezone") in (None, "")
    assert store.get_setting("panel_note") is None and store.get_setting("wiz_hours") is None
    assert store.get_secret("SMTP_HOST") != "smtp.changed.example"
    assert store.get_setting("email_allowlist") == allow
    assert client.app.state.jobs.schedule("daily_brief") == "daily 07:00"


def test_admin_without_jobs_has_no_schedule_fields(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "abcdefghijkl"})
    assert "job_schedule_" not in client.get("/admin").text


def test_admin_schedule_uses_final_jobs_api(tmp_path: Path) -> None:
    client = _admin(tmp_path)
    runner = client.app.state.jobs
    html_post(client, "/admin/settings", {"timezone": "Europe/Berlin",
                                          "job_schedule_daily_brief": "0 9 * * 7"})  # fmt: skip
    assert client.app.state.store.get_setting("jobs.daily_brief.schedule") == "0 9 * * 7"
    assert runner.schedule("daily_brief") == "0 9 * * 7"
    row = next(r for r in runner.status() if r["name"] == "daily_brief")
    assert row["next_run"].endswith(("+01:00", "+02:00"))
