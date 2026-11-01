"""Read-only IMAP connector: UID sync, caps, stub mode, APPEND to Sent, fake-server proof."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from core.tools.builtins import email_send
from core.tools.imap import (
    ImapConnector,
    ReadOnlyClient,
    ReadOnlyViolation,
    append_sent,
    check_login,
    sync_store,
)
from tests.conftest import SAMPLE_BOT, app_client, complete_setup
from tests.fakeimap import FakeIMAP, make_message
from tests.fakesmtp import FakeSMTP


@pytest.fixture
def imap() -> Iterator[FakeIMAP]:
    srv = FakeIMAP([make_message(i) for i in range(1, 6)]).start()
    yield srv
    srv.close()


def _cfg(srv: FakeIMAP, password: str = "app-pass") -> dict[str, Any]:  # noqa: S107
    return {
        "host": "127.0.0.1",
        "port": srv.port,
        "user": "owner@example.com",
        "password": password,
        "sent": "Sent",
    }


def test_live_sync_is_incremental_capped_and_read_only(imap: FakeIMAP) -> None:
    conn = ImapConnector("live", _cfg(imap), max_messages=3)
    first = conn.sync()
    assert [m.uid for m in first.messages] == [1, 2, 3] and first.more
    assert first.uidvalidity == 7 and first.messages[0].subject == "Message 1"
    second = conn.sync(first.uidvalidity, first.last_uid)
    assert [m.uid for m in second.messages] == [4, 5] and not second.more
    assert conn.sync(7, second.last_uid).messages == []
    assert imap.writes == []  # no STORE/COPY/MOVE/EXPUNGE/APPEND/SELECT/non-PEEK fetch
    assert any(c.startswith("EXAMINE") for c in imap.commands)
    assert all("BODY.PEEK[" in c for c in imap.commands if "FETCH" in c)


def test_uidvalidity_change_restarts(imap: FakeIMAP) -> None:
    res = ImapConnector("live", _cfg(imap)).sync(uidvalidity=99, last_uid=5)
    assert [m.uid for m in res.messages] == [1, 2, 3, 4, 5]


def test_body_size_cap(tmp_path: Path) -> None:
    srv = FakeIMAP([make_message(1, body="x" * 5000)]).start()
    try:
        res = ImapConnector("live", _cfg(srv), max_body=200).sync()
        msg = res.messages[0]
        assert msg.truncated and len(msg.body) < 200 and msg.size > 5000
    finally:
        srv.close()


def test_client_refuses_writes() -> None:
    class Raw:
        def uid(self, *a: Any) -> Any:  # pragma: no cover - must not be reached
            raise AssertionError("write reached the server")

    ro = ReadOnlyClient(Raw())
    for cmd in ("STORE", "COPY", "MOVE", "EXPUNGE"):
        with pytest.raises(ReadOnlyViolation):
            ro.uid(cmd, "1", "+FLAGS", "(\\Deleted)")
    with pytest.raises(ReadOnlyViolation):
        ro.uid("FETCH", "1", "(BODY[])")
    for name in ("store", "append", "expunge", "select", "delete"):
        with pytest.raises(ReadOnlyViolation):
            getattr(ro, name)


def test_stub_mode_needs_no_network() -> None:
    conn = ImapConnector("stub", fixtures=[make_message(1), make_message(2)], max_messages=1)
    res = conn.sync()
    assert [m.uid for m in res.messages] == [1] and res.more
    assert [m.uid for m in conn.sync(res.uidvalidity, res.last_uid).messages] == [2]
    with pytest.raises(ValueError):
        ImapConnector("other")


def test_sync_store_saves_cursor(tmp_path: Path, imap: FakeIMAP) -> None:
    store = app_client(SAMPLE_BOT, tmp_path / "data").app.state.store
    assert len(sync_store(store, ImapConnector("live", _cfg(imap)))) == 5
    assert store.get_setting("imap.last_uid") == "5"
    assert sync_store(store, ImapConnector("live", _cfg(imap))) == []


def test_login_check_pass_and_fail(imap: FakeIMAP) -> None:
    assert check_login(_cfg(imap))[0]
    ok, msg = check_login(_cfg(imap, password="wrong"))  # noqa: S106
    assert not ok and "refused the password" in msg and "wrong" not in msg
    assert not check_login({"host": "", "port": 993})[0]
    assert imap.writes == []


def test_append_sent_only_write(imap: FakeIMAP) -> None:
    append_sent(_cfg(imap), make_message(9))
    folder, flags, data = imap.appended[0]
    assert folder == "Sent" and "Seen" in flags and b"Message 9" in data


def test_email_send_appends_copy_to_sent(tmp_path: Path, imap: FakeIMAP) -> None:
    smtp = FakeSMTP().start()
    try:
        client = app_client(SAMPLE_BOT, tmp_path / "data")
        complete_setup(
            client,
            smtp={
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(smtp.port),
                "SMTP_USER": "owner@example.com",
                "SMTP_FROM": "owner@example.com",
            },
        )
        store = client.app.state.store
        store.put_secret("SMTP_PASSWORD", "app-pass")
        store.put_secret("IMAP_HOST", "127.0.0.1")
        store.put_secret("IMAP_PORT", str(imap.port))
        out = email_send(
            store,
            to="admin@example.com",
            subject="Re: hi",
            body="Thanks",
            actor="admin",
            smtp_send=lambda cfg, msg: None,
        )
        assert out == "sent (copy saved to Sent)"
        assert b"Re: hi" in imap.appended[0][2]
        imap.close()  # Sent unreachable: still sent, says so
        out = email_send(
            store, to="admin@example.com", subject="x", body="y", smtp_send=lambda c, m: None
        )
        assert out == "sent (could not save a copy to Sent)"
    finally:
        smtp.close()
