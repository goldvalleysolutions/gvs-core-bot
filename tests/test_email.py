"""AC-18: email.send safety defaults."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.tools.builtins import EmailDisabled, EmailRefused, email_send
from tests.conftest import HELLO, app_client, complete_setup
from tests.fakesmtp import FakeSMTP


def test_email_disabled_without_smtp(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    store = client.app.state.store
    with pytest.raises(EmailDisabled):
        email_send(store, to="admin@example.com", subject="hi", body="x", actor="admin")


def test_email_allowlist_blocks_other(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        client = app_client(HELLO, tmp_path / "data")
        complete_setup(
            client,
            smtp={
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(smtp.port),
                "SMTP_FROM": "box@example.com",
            },
        )
        store = client.app.state.store
        with pytest.raises(EmailRefused, match="allowlist"):
            email_send(store, to="other@example.com", subject="hi", body="x", actor="admin")
    finally:
        smtp.close()


def test_email_rate_limit(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        client = app_client(HELLO, tmp_path / "data")
        complete_setup(
            client,
            smtp={
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(smtp.port),
                "SMTP_FROM": "box@example.com",
            },
        )
        store = client.app.state.store
        for i in range(10):
            email_send(store, to="admin@example.com", subject=f"n{i}", body="x", actor="admin")
        with pytest.raises(EmailRefused, match="10 emails"):
            email_send(store, to="admin@example.com", subject="n11", body="x", actor="admin")
    finally:
        smtp.close()


def test_email_send_logged(tmp_path: Path) -> None:
    smtp = FakeSMTP().start()
    try:
        client = app_client(HELLO, tmp_path / "data")
        complete_setup(
            client,
            smtp={
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(smtp.port),
                "SMTP_FROM": "box@example.com",
            },
        )
        store = client.app.state.store
        email_send(store, to="admin@example.com", subject="hello", body="hi", actor="admin")
        assert smtp.messages, "fake SMTP should receive the message"
        logs = store.activity()
        assert any(r["action"] == "email.send" and "hello" in r["detail"] for r in logs)
        assert client.get("/health").json()["connectors"]["smtp"]["status"] == "ok"
    finally:
        smtp.close()
