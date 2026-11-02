"""Mail account setup step in a real browser: presets, Test connection pass and fail.

Fake IMAP (records writes) and fake SMTP only; no real mailbox.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.conftest import ADMIN_PW, Server, _serve
from tests.fakeimap import FakeIMAP
from tests.fakesmtp import FakeSMTP
from tests.mailbot import mail_bot


@pytest.fixture
def mail_server(tmp_path: Path, fake: Any) -> Iterator[Server]:
    yield from _serve(mail_bot(tmp_path), tmp_path / "data")


@pytest.fixture
def boxes() -> Iterator[tuple[FakeIMAP, FakeSMTP]]:
    imap, smtp = FakeIMAP().start(), FakeSMTP().start()
    yield imap, smtp
    imap.close()
    smtp.close()


def _to_mail_step(page: Any, base: str) -> None:
    page.goto(base + "/setup")
    page.fill("#email", "admin@example.com")
    page.fill("#password", ADMIN_PW)
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("text=Who can use this bot?")
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("#provider")
    page.select_option("#provider", "stub")
    page.click("#test-model")
    page.wait_for_function("() => !document.getElementById('save-model').disabled")
    page.click("#save-model")
    page.wait_for_selector("#mail_preset")


def _fill(page: Any, imap: FakeIMAP, smtp: FakeSMTP, password: str) -> None:
    page.select_option("#mail_preset", "custom")
    page.fill("#SMTP_HOST", "127.0.0.1")
    page.fill("#SMTP_PORT", str(smtp.port))
    page.fill("#SMTP_USER", "owner@example.com")
    page.fill("#SMTP_PASSWORD", password)
    page.fill("#SMTP_FROM", "owner@example.com")
    page.fill("#IMAP_HOST", "127.0.0.1")
    page.fill("#IMAP_PORT", str(imap.port))


def test_mail_test_connection_pass(page: Any, mail_server: Server, boxes: Any) -> None:
    imap, smtp = boxes
    _to_mail_step(page, mail_server.url)
    labels = page.eval_on_selector_all("#mail_preset option", "os => os.map(o => o.value)")
    assert labels == ["gmail", "zoho", "m365", "custom"]
    _fill(page, imap, smtp, "app-pass")
    page.click("#test-mail")
    result = page.inner_text("#mail-test-result")
    assert "PASS: IMAP" in result and "PASS: SMTP" in result and "FAIL" not in result
    assert page.input_value("#SMTP_PASSWORD") == ""  # kept server-side, never echoed
    assert "app-pass" not in page.content()
    assert "Entered — re-enter to change" in page.content()
    empty = page.eval_on_selector_all(
        "h1,h2,h3", "hs => hs.filter(h => !h.innerText.trim()).length"
    )
    assert empty == 0
    assert page.locator("h2", has_text="Mail account").count() == 1
    assert page.locator("h2", has_text="IMAP").count() == 0
    page.click("button:has-text('Save and continue')")
    page.wait_for_selector("input[name=step][value=self_test]", state="attached")
    assert mail_server.store.get_secret("IMAP_PORT") == str(imap.port)
    assert mail_server.store.get_secret("SMTP_PASSWORD") == "app-pass"
    assert imap.writes == [] and smtp.messages == []


def test_mail_test_connection_fail(page: Any, mail_server: Server, boxes: Any) -> None:
    imap, smtp = boxes
    _to_mail_step(page, mail_server.url)
    _fill(page, imap, smtp, "wrong-pass")
    page.fill("#SMTP_PORT", "1")  # nothing listens there
    page.click("#test-mail")
    result = page.inner_text("#mail-test-result")
    assert "FAIL: IMAP: The server refused the password" in result
    assert "FAIL: SMTP: Nothing answered" in result
    assert "wrong-pass" not in page.content()  # never echoed, not even in the field
    assert mail_server.store.get_secret("SMTP_HOST") is None  # a test saves nothing
