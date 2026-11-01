"""Mail security: TLS before any password, FETCH allow-list, mailbox quoting, SSRF guard."""

from __future__ import annotations

import contextlib
import socket
from email.message import EmailMessage
from typing import Any

import pytest

from core.setup.mail_step import connection_test, smtp_check
from core.tools import imap as imapmod
from core.tools import mailnet
from core.tools.builtins import _smtp_send
from core.tools.imap import ReadOnlyClient, ReadOnlyViolation, append_sent, check_login, open_client
from tests.fakeimap import FakeIMAP, make_message
from tests.fakesmtp import FakeSMTP

USER, PW = "owner@example.com", "app-pass"


def _cfg(port: int, **kw: Any) -> dict[str, Any]:
    return {"host": "127.0.0.1", "port": port, "user": USER, "password": PW, "sent": "Sent", **kw}


# --- 1. TLS is required wherever a password goes ------------------------------------------


def test_imap_without_starttls_never_sends_login() -> None:
    srv = FakeIMAP([make_message(1)], starttls=False).start()
    try:
        with pytest.raises(mailnet.TLSRequired):
            open_client(_cfg(srv.port))
        ok, msg = check_login(_cfg(srv.port))
        assert not ok and "secure (TLS)" in msg and "no password was sent" in msg
        assert not any(c.startswith(("LOGIN", "AUTHENTICATE")) for c in srv.commands)
        assert PW not in " ".join(srv.commands)
    finally:
        srv.close()


def test_imap_with_starttls_logs_in_over_tls() -> None:
    srv = FakeIMAP([make_message(1)]).start()
    try:
        assert check_login(_cfg(srv.port))[0]
        cmds = [c.split()[0] for c in srv.commands]
        assert "STARTTLS" in cmds and cmds.index("STARTTLS") < cmds.index("LOGIN")
    finally:
        srv.close()


def test_imap_untrusted_certificate_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mailnet, "ssl_context", lambda: __import__("ssl").create_default_context())
    srv = FakeIMAP().start()
    try:
        ok, msg = check_login(_cfg(srv.port))
        assert not ok and "LOGIN" not in " ".join(c.split()[0] for c in srv.commands)
        assert "SSL" not in msg and "Error" not in msg
    finally:
        srv.close()


def test_smtp_check_without_starttls_never_sends_auth() -> None:
    srv = FakeSMTP(starttls=False).start()
    try:
        ok, msg = smtp_check(
            {
                "SMTP_HOST": "127.0.0.1",
                "SMTP_PORT": str(srv.port),
                "SMTP_USER": USER,
                "SMTP_PASSWORD": PW,
            }
        )
        assert not ok and "no password was sent" in msg
        assert not any(c.upper().startswith("AUTH") for c in srv.commands)
    finally:
        srv.close()


def test_smtp_check_and_send_use_starttls_then_auth() -> None:
    srv = FakeSMTP().start()
    try:
        cfg = {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(srv.port), "SMTP_USER": USER,
               "SMTP_PASSWORD": PW}  # fmt: skip
        ok, msg = smtp_check(cfg)
        assert ok and "signed in" in msg
        msg_ = EmailMessage()
        msg_["From"], msg_["To"], msg_["Subject"] = USER, "a@example.com", "hi"
        msg_.set_content("body")
        _smtp_send({"host": "127.0.0.1", "port": str(srv.port), "user": USER, "password": PW},
                   msg_)  # fmt: skip
        upper = [c.upper() for c in srv.commands]
        first_auth = next(i for i, c in enumerate(upper) if c.startswith("AUTH"))
        assert any(c.startswith("STARTTLS") for c in upper[:first_auth])
        assert len(srv.messages) == 1
    finally:
        srv.close()


def test_smtp_send_with_password_and_no_starttls_refuses() -> None:
    srv = FakeSMTP(starttls=False).start()
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = USER, "a@example.com", "hi"
        msg.set_content("body")
        with pytest.raises(mailnet.TLSRequired):
            _smtp_send({"host": "127.0.0.1", "port": str(srv.port), "user": USER,
                        "password": PW}, msg)  # fmt: skip
        assert not any(c.upper().startswith(("AUTH", "MAIL")) for c in srv.commands)
        assert srv.messages == []
    finally:
        srv.close()


def test_smtp_starttls_failure_is_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mailnet, "ssl_context", lambda: __import__("ssl").create_default_context())
    srv = FakeSMTP().start()  # offers STARTTLS, but its certificate is not trusted
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = USER, "a@example.com", "hi"
        msg.set_content("body")
        with pytest.raises(OSError):
            _smtp_send({"host": "127.0.0.1", "port": str(srv.port), "user": "", "password": ""},
                       msg)  # fmt: skip
        assert srv.messages == []
    finally:
        srv.close()


def test_default_context_verifies() -> None:
    import ssl

    ctx = mailnet.__dict__["ssl_context"]
    assert callable(ctx)
    real = ssl.create_default_context()
    assert real.verify_mode == ssl.CERT_REQUIRED and real.check_hostname


# --- 2. FETCH allow-list and a sealed client --------------------------------------------


class _Raw:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def uid(self, *a: Any) -> Any:
        self.calls.append(a)
        return "OK", [b""]

    def store(self, *a: Any) -> Any:  # pragma: no cover - must never be reached
        raise AssertionError("STORE reached the server")


@pytest.mark.parametrize(
    "items",
    ["(RFC822)", "RFC822", "(rfc822.text)", "(RFC822.HEADER)", "(BODY[])", "(body[text])",
     "(BINARY[])", "(binary[1])", "(UID BODY.PEEK[] BODY[])", "ALL", "FULL", "(FAST)",
     "(BODY.PEEK[]<0.10> RFC822)", "", "(UID) (RFC822)"],
)  # fmt: skip
def test_fetch_items_outside_allow_list_refused(items: str) -> None:
    raw = _Raw()
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw).uid("FETCH", "1", items)
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw).uid("fetch", "1", items)
    assert raw.calls == []


@pytest.mark.parametrize(
    "items",
    ["(UID RFC822.SIZE BODY.PEEK[]<0.64000>)", "(uid flags internaldate envelope)",
     "(BODYSTRUCTURE)", "(BINARY.PEEK[1])", "(body.peek[header.fields (from to)])"],
)  # fmt: skip
def test_fetch_allow_list_case_insensitive(items: str) -> None:
    raw = _Raw()
    ReadOnlyClient(raw).uid("fetch", "1:*", items)
    assert raw.calls and raw.calls[0][0] == "FETCH"


@pytest.mark.parametrize("cmd", ["store", "Store", "COPY", "move", "expunge", "SEARCH\r\nSTORE",
                                 " STORE", "fetch STORE"])  # fmt: skip
def test_commands_are_allow_listed_case_insensitive(cmd: str) -> None:
    raw = _Raw()
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw).uid(cmd, "1", "+FLAGS", "(\\Deleted)")
    assert raw.calls == []


def test_search_and_fetch_args_cannot_smuggle_commands() -> None:
    raw = _Raw()
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw).uid("SEARCH", "ALL\r\nA1 STORE 1 +FLAGS (\\Deleted)")
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw).uid("FETCH", "1 (RFC822)", "(UID)")
    assert raw.calls == []


def test_raw_client_is_unreachable() -> None:
    raw = _Raw()
    ro = ReadOnlyClient(raw)
    for path in ("_c", "_client", "_raw", "_ReadOnlyClient__c", "client", "store", "__dict__"):
        with pytest.raises((ReadOnlyViolation, AttributeError)):
            getattr(ro, path).store("1", "+FLAGS", "(\\Deleted)")
    with pytest.raises(ReadOnlyViolation):
        ro._call("store", "1")  # the only handle forwards an allow-list, nothing else
    with pytest.raises(ReadOnlyViolation):
        ro._c = raw  # cannot plant an attribute either
    with pytest.raises(AttributeError):
        object.__getattribute__(ro, "__dict__")  # __slots__: no instance dict to dig in


# --- 3. Mailbox names are quoted IMAP strings --------------------------------------------


@pytest.mark.parametrize("folder", ["[Gmail]/Sent Mail", "Sent Items", 'Odd "name" \\ here'])
def test_append_and_examine_quote_mailbox_names(folder: str) -> None:
    srv = FakeIMAP([make_message(1)]).start()
    try:
        append_sent(_cfg(srv.port, sent=folder), make_message(9))
        assert srv.appended and srv.appended[0][0] == folder  # the fake parsed it back
        client = ReadOnlyClient(open_client(_cfg(srv.port)))
        try:
            assert client.examine(folder) == 7
        finally:
            client.logout()
        assert srv.opened[-1] == folder
    finally:
        srv.close()


def test_fake_server_rejects_unquoted_names() -> None:
    from tests.fakeimap import parse_astring

    assert parse_astring('"[Gmail]/Sent Mail" (\\Seen)') == ("[Gmail]/Sent Mail", " (\\Seen)")
    name, rest = parse_astring("[Gmail]/Sent Mail (\\Seen)")
    assert name == "[Gmail]/Sent" and rest.startswith(" Mail")
    assert imapmod.quote('a"b\\c') == '"a\\"b\\\\c"'
    with pytest.raises(ValueError):
        imapmod.quote("bad\r\nA1 DELETE INBOX")


# --- 4. SSRF: no internal addresses, only mail ports -------------------------------------


@pytest.fixture
def real_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mailnet, "IMAP_PORTS", frozenset({993, 143}))
    monkeypatch.setattr(mailnet, "SMTP_PORTS", frozenset({465, 587, 25}))
    monkeypatch.delenv(mailnet.ALLOW_PRIVATE_ENV, raising=False)


def _fake_dns(monkeypatch: pytest.MonkeyPatch, ip: str) -> None:
    fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(fam, socket.SOCK_STREAM, 6, "", (ip, 0))]
    )


@pytest.mark.parametrize(
    "ip",
    ["127.0.0.1", "10.0.0.5", "172.16.1.1", "192.168.1.10", "169.254.169.254", "169.254.1.1",
     "::1", "fd00:ec2::254", "fc00::1", "fe80::1", "224.0.0.1", "ff02::1", "0.0.0.0",
     "::ffff:127.0.0.1", "100.64.0.1"],
)  # fmt: skip
def test_internal_addresses_refused(
    ip: str, real_policy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dns(monkeypatch, ip)
    with pytest.raises(mailnet.MailTargetRefused) as err:
        mailnet.resolve("mail.example.com", 993, "imap")
    assert str(err.value) == "not allowed"
    ok, msg = check_login({"host": "mail.example.com", "port": 993, "user": "u", "password": "p"})
    assert not ok and "not allowed" in msg and ip not in msg
    ok, msg = smtp_check({"SMTP_HOST": "mail.example.com", "SMTP_PORT": "587"})
    assert not ok and "not allowed" in msg and ip not in msg


def test_public_address_allowed(real_policy: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_dns(monkeypatch, "93.184.216.34")
    assert mailnet.resolve("mail.example.com", 993, "imap") == "93.184.216.34"
    assert mailnet.resolve("mail.example.com", 587, "smtp") == "93.184.216.34"


def test_private_opt_in_allows_lan_but_never_metadata(
    real_policy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(mailnet.ALLOW_PRIVATE_ENV, "1")
    _fake_dns(monkeypatch, "192.168.1.10")
    assert mailnet.resolve("nas.lan", 143, "imap") == "192.168.1.10"
    for ip in ("169.254.169.254", "fd00:ec2::254", "224.0.0.1"):
        _fake_dns(monkeypatch, ip)
        with pytest.raises(mailnet.MailTargetRefused):
            mailnet.resolve("nas.lan", 993, "imap")


@pytest.mark.parametrize(
    ("kind", "port"), [("imap", 22), ("imap", 465), ("imap", 8080), ("smtp", 993),
                       ("smtp", 2525), ("smtp", 6379)]
)  # fmt: skip
def test_ports_limited(
    kind: str, port: int, real_policy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dns(monkeypatch, "93.184.216.34")
    with pytest.raises(mailnet.MailTargetRefused):
        mailnet.resolve("mail.example.com", port, kind)


def test_connection_test_messages_are_coarse(real_policy: None) -> None:
    res = connection_test(
        {"IMAP_HOST": "127.0.0.1", "IMAP_PORT": "6379", "SMTP_HOST": "localhost",
         "SMTP_PORT": "587"}, with_imap=True)  # fmt: skip
    for ok, msg in res:
        assert not ok and "not allowed" in msg
        assert "127.0.0.1" not in msg and "6379" not in msg and "Error" not in msg


def test_connection_test_honours_imap_overrides() -> None:
    srv = FakeIMAP(user="reader@example.com", password="imap-only").start()  # noqa: S106
    try:
        values = {"IMAP_HOST": "127.0.0.1", "IMAP_PORT": str(srv.port), "SMTP_USER": USER,
                  "SMTP_PASSWORD": PW, "IMAP_USER": "reader@example.com",
                  "IMAP_PASSWORD": "imap-only", "SMTP_HOST": ""}  # fmt: skip
        assert connection_test(values, with_imap=True)[0][0]
    finally:
        srv.close()


def test_plain_errors() -> None:
    assert "Nothing answered" in imapmod.plain_error(ConnectionRefusedError())
    assert "refused the password" in imapmod.plain_error(imapmod.imaplib.IMAP4.error("x"))
    assert "not allowed" in imapmod.plain_error(mailnet.MailTargetRefused("not allowed"))


# --- 5. Review round 2: CRLF/NUL injection, strict sections, link-local, sealed client ----

_INJECTED_FETCH = (
    "(BODY.PEEK[\r\nX1 SELECT INBOX\r\nX2 UID STORE 1:* +FLAGS (\\Deleted)\r\nX3 EXPUNGE\r\n])"
)


@pytest.mark.parametrize(
    ("cmd", "args"),
    [
        ("FETCH", ("1:*", _INJECTED_FETCH)),
        ("SEARCH", ("1:*\r\nX SELECT INBOX\r\nY UID MOVE 1:* Trash",)),
        ("SEARCH", ("ALL\0",)),
        ("FETCH", ("1\0", "(UID)")),
        ("FETCH", ("1", "(UID\0)")),
        ("FETCH\r\nX EXPUNGE", ("1", "(UID)")),
        ("SEARCH", ("ALL\nX EXPUNGE",)),
    ],
)
def test_control_characters_refused_for_every_command(cmd: str, args: tuple[str, ...]) -> None:
    raw = _Raw()
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw).uid(cmd, *args)
    assert raw.calls == []


def test_control_characters_refused_in_login_and_examine() -> None:
    raw = _Raw()
    ro = ReadOnlyClient(raw)
    with pytest.raises((ReadOnlyViolation, ValueError)):
        ro.examine("INBOX\r\nX DELETE INBOX")
    with pytest.raises(ReadOnlyViolation):
        ro.login("u\r\nX EXPUNGE", "p")
    with pytest.raises(ReadOnlyViolation):
        ro.login("u", "p\0")


@pytest.mark.parametrize(
    "items",
    [_INJECTED_FETCH, "(BODY.PEEK[(X)])", "(BODY.PEEK[HEADER.FIELDS (FROM\r\nX)])",
     "(BODY.PEEK[HEADER.FIELDS (FROM) X])", "(BODY.PEEK[HEADER.FIELDS (a_b)])",
     "(BODY.PEEK[HEADER.FIELDS ()])", "(BODY.PEEK[MIME])", "(BODY.PEEK[1.])",
     "(BODY.PEEK[TEXT\tX])", "(BODY.PEEK[]\r\n)", "(BODY.PEEK[\uff11])"],
)  # fmt: skip
def test_fetch_sections_strict_grammar_refuses(items: str) -> None:
    assert not imapmod.fetch_items_allowed(items)


@pytest.mark.parametrize(
    "items",
    ["(BODY.PEEK[])", "(BODY.PEEK[HEADER])", "(BODY.PEEK[TEXT])", "(BODY.PEEK[1])",
     "(BODY.PEEK[1.2.3])", "(BODY.PEEK[2.MIME])", "(BODY.PEEK[1.HEADER])",
     "(UID BODY.PEEK[HEADER.FIELDS (FROM TO Message-ID)])",
     "(BODY.PEEK[HEADER.FIELDS.NOT (Received)]<0.100>)", "(BINARY.PEEK[1]<0>)"],
)  # fmt: skip
def test_fetch_sections_strict_grammar_allows(items: str) -> None:
    assert imapmod.fetch_items_allowed(items)


def test_search_allows_only_literal_space() -> None:
    raw = _Raw()
    ro = ReadOnlyClient(raw)
    ro.uid("SEARCH", "UID 5:*", "SINCE", "01-Nov-2026")
    assert len(raw.calls) == 1
    for bad in ("UID\t5:*", "UID\x0b5:*", "UID\x0c5:*"):
        with pytest.raises(ReadOnlyViolation):
            ro.uid("SEARCH", bad)
    assert len(raw.calls) == 1


@pytest.mark.parametrize(
    "ip",
    ["169.254.169.254", "169.254.170.2", "169.254.0.1", "100.100.100.200", "fe80::1",
     "fd00:ec2::254", "2002:a9fe:a9fe::1", "64:ff9b::a9fe:a9fe", "::ffff:169.254.170.2",
     "2001:0:4136:e378:8000:63bf:5601:5501"],
)  # fmt: skip
def test_link_local_and_metadata_blocked_even_with_opt_in(
    ip: str, real_policy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(mailnet.ALLOW_PRIVATE_ENV, "1")
    _fake_dns(monkeypatch, ip)
    assert not mailnet.address_allowed(ip)
    with pytest.raises(mailnet.MailTargetRefused):
        mailnet.resolve("nas.lan", 993, "imap")
    with pytest.raises(mailnet.MailTargetRefused):
        mailnet.resolve("nas.lan", 587, "smtp")


def test_embedded_private_ipv4_refused(real_policy: None) -> None:
    # 6to4 / NAT64 wrappers of a LAN address are refused like the address itself
    assert not mailnet.address_allowed("2002:c0a8:010a::1")  # 6to4 of 192.168.1.10
    assert not mailnet.address_allowed("64:ff9b::c0a8:010a")  # NAT64 of 192.168.1.10
    assert not mailnet.address_allowed("::ffff:10.0.0.5")
    assert mailnet.address_allowed("93.184.216.34")


def test_smtp_send_refuses_private_host_without_opt_in(real_policy: None) -> None:
    srv = FakeSMTP(starttls=False).start()
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = "a@example.com", "b@example.com", "x"
        msg.set_content("x")
        cfg = {"host": "127.0.0.1", "port": "587", "user": "", "password": ""}
        with pytest.raises(mailnet.MailTargetRefused):
            _smtp_send(cfg, msg)
        assert srv.commands == [] and srv.messages == []
    finally:
        srv.close()


def test_smtp_send_runs_host_check(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, int, str]] = []
    real = mailnet.resolve

    def spy(host: str, port: int, kind: str) -> str:
        seen.append((host, port, kind))
        return real(host, port, kind)

    monkeypatch.setattr(mailnet, "resolve", spy)
    srv = FakeSMTP(starttls=False).start()
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = "a@example.com", "b@example.com", "x"
        msg.set_content("x")
        _smtp_send({"host": "127.0.0.1", "port": str(srv.port), "user": "", "password": ""}, msg)
        assert seen == [("127.0.0.1", srv.port, "smtp")] and srv.messages
    finally:
        srv.close()


def test_wrapper_exposes_no_write_path() -> None:
    raw = _Raw()
    ro = ReadOnlyClient(raw)
    for name in ("append", "store", "copy", "move", "expunge", "select", "delete", "rename",
                 "create", "uid_store", "_client", "client", "__closure__"):  # fmt: skip
        with pytest.raises((ReadOnlyViolation, AttributeError)):
            getattr(ro, name)
    for op in ("append", "store", "copy", "move", "expunge", "select", "delete"):
        with pytest.raises(ReadOnlyViolation):
            ro._call(op, "INBOX")
    for cmd in ("STORE", "COPY", "MOVE", "EXPUNGE", "APPEND", "SELECT", "THREAD", "SORT"):
        with pytest.raises(ReadOnlyViolation):
            ro.uid(cmd, "1")
    # no closure or attribute holds the raw client: only an opaque token
    assert ReadOnlyClient.__slots__ == ("_token",)
    assert getattr(ro._call, "__closure__", None) is None
    assert ro._call.__func__.__closure__ is None
    token = object.__getattribute__(ro, "_token")
    assert type(token) is object and not hasattr(token, "__dict__")
    assert raw.calls == []


def test_examine_is_always_readonly() -> None:
    class Raw:
        def __init__(self) -> None:
            self.untagged_responses = {"UIDVALIDITY": [b"3"]}
            self.kw: list[dict[str, Any]] = []

        def select(self, *a: Any, **kw: Any) -> Any:
            self.kw.append(kw)
            return "OK", [b""]

    raw = Raw()
    assert ReadOnlyClient(raw).examine("INBOX") == 3
    assert raw.kw == [{"readonly": True}]


def test_logout_drops_the_client_from_the_registry() -> None:
    class Raw(_Raw):
        def logout(self) -> None:
            pass

    before = len(imapmod._CLIENTS)
    ro = ReadOnlyClient(Raw())
    assert len(imapmod._CLIENTS) == before + 1
    ro.logout()
    assert len(imapmod._CLIENTS) == before
    with pytest.raises(ReadOnlyViolation):
        ro.uid("SEARCH", "ALL")


def test_append_to_sent_is_the_only_write() -> None:
    srv = FakeIMAP([make_message(1), make_message(2)]).start()
    try:
        conn = imapmod.ImapConnector("live", _cfg(srv.port))
        conn.sync()
        append_sent(_cfg(srv.port), make_message(9))
        verbs = [c.split(" ", 2) for c in srv.commands]
        flat = [" ".join(v[1:3]).upper() if v and v[0].upper() == "UID" else v[0].upper()
                for v in verbs if v]  # fmt: skip
        writes = {"APPEND", "STORE", "COPY", "MOVE", "EXPUNGE", "SELECT", "DELETE", "CREATE",
                  "RENAME", "UID STORE", "UID COPY", "UID MOVE", "UID EXPUNGE"}  # fmt: skip
        assert [w for w in flat if w.split(" ")[0] in writes or w in writes] == ["APPEND"]
        assert len(srv.appended) == 1 and srv.appended[0][0] == "Sent"
    finally:
        srv.close()


# --- 6. MAIL_EXTRA_PORTS: explicit operator opt-in for extra ports ----------------------


def test_extra_port_refused_by_default(real_policy: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(mailnet.EXTRA_PORTS_ENV, raising=False)
    _fake_dns(monkeypatch, "93.184.216.34")
    for kind in ("smtp", "imap"):
        with pytest.raises(mailnet.MailTargetRefused):
            mailnet.resolve("mail.example.com", 2525, kind)


def test_extra_port_allowed_with_opt_in(real_policy: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(mailnet.EXTRA_PORTS_ENV, "2525, 1143")
    _fake_dns(monkeypatch, "93.184.216.34")
    assert mailnet.resolve("mail.example.com", 2525, "smtp") == "93.184.216.34"
    assert mailnet.resolve("mail.example.com", 1143, "imap") == "93.184.216.34"
    assert mailnet.resolve("mail.example.com", 587, "smtp") == "93.184.216.34"  # still adds
    with pytest.raises(mailnet.MailTargetRefused):
        mailnet.resolve("mail.example.com", 2526, "smtp")
    _fake_dns(monkeypatch, "192.168.1.10")  # private still needs its own opt-in
    with pytest.raises(mailnet.MailTargetRefused):
        mailnet.resolve("nas.lan", 2525, "smtp")


@pytest.mark.parametrize(
    "value",
    ["abc", "0", "65536", "-25", "25.5", "0x50", "2525a", "1e3", "999999",
     "\uff12\uff15\uff12\uff15",
     " ; rm -rf /", "+2525"],
)  # fmt: skip
def test_extra_ports_garbage_ignored(
    value: str, real_policy: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv(mailnet.EXTRA_PORTS_ENV, f"{value},2525,")
    with caplog.at_level("WARNING", logger="core.tools.mailnet"):
        assert mailnet.extra_ports() == frozenset({2525})
    assert "ignored 1 invalid" in caplog.text
    assert value.strip() not in caplog.text


def test_metadata_blocked_with_both_opt_ins(
    real_policy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(mailnet.ALLOW_PRIVATE_ENV, "1")
    monkeypatch.setenv(mailnet.EXTRA_PORTS_ENV, "80,2525")
    for ip in ("169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254",
               "fe80::1", "64:ff9b::a9fe:a9fe"):  # fmt: skip
        _fake_dns(monkeypatch, ip)
        for port in (80, 2525):
            with pytest.raises(mailnet.MailTargetRefused):
                mailnet.resolve("nas.lan", port, "smtp")


# --- 7. Review round 3: every path into the raw client runs the full checks ---------------


class _Recorder:
    """A raw client that records every attribute access and call; nothing must reach it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.kwargs: list[dict[str, Any]] = []
        self.untagged_responses: dict[str, list[bytes]] = {"UIDVALIDITY": [b"1"]}

    def __getattr__(self, name: str) -> Any:
        def rec(*a: Any, **k: Any) -> Any:
            self.calls.append((name, a))
            self.kwargs.append(k)
            return "OK", [b""]

        return rec


@pytest.mark.parametrize(
    "args",
    [("uid", "STORE", "1", "+FLAGS", "(\\Deleted)"), ("uid", "EXPUNGE"),
     ("uid", "COPY", "1", "Trash"), ("uid", "MOVE", "1", "Trash"), ("select", "INBOX"),
     ("uid", "store", "1", "+FLAGS", "(\\Deleted)"), ("uid", "\u017ftore", "1", "+FLAGS", "x"),
     ("uid", "FETCH", "1", "(RFC822)"), ("uid", "FETCH", "1", "(BODY[])"),
     ("uid", "SEARCH", "ALL\r\nX EXPUNGE"), ("uid",), ("append", "Sent", "", "", b"x"),
     ("examine", "INBOX"), ("examine", '"INBOX"', "extra"), ("login", "u"),
     ("logout", "x"), ("expunge",), ("store", "1", "+FLAGS", "(\\Deleted)"),
     ("copy", "1", "Trash"), ("move", "1", "Trash"), ("delete", "INBOX"), (None,)],
)  # fmt: skip
def test_private_call_runs_full_checks(args: tuple[Any, ...]) -> None:
    raw = _Recorder()
    with pytest.raises(ReadOnlyViolation):
        ReadOnlyClient(raw)._call(*args)
    assert raw.calls == []


def test_every_callable_attribute_never_reaches_raw_with_write_args() -> None:
    write_args: list[tuple[Any, ...]] = [
        ("STORE", "1", "+FLAGS", "(\\Deleted)"), ("EXPUNGE",), ("COPY", "1", "Trash"),
        ("MOVE", "1", "Trash"), ("\u017ftore", "1"), ("APPEND", "Sent"),
        ("uid", "STORE", "1", "+FLAGS", "(\\Deleted)"), ("uid", "EXPUNGE"),
        ("select", "INBOX"), ("FETCH", "1", "(RFC822)"), ("FETCH", "1", "(RFC822.\u017fIZE)"),
        ("INBOX\r\nX DELETE INBOX",),
    ]  # fmt: skip
    names = {n for n in dir(ReadOnlyClient) if not n.startswith("__")} | {
        "append", "store", "copy", "move", "expunge", "select", "delete", "rename", "create",
        "_client", "_raw", "client", "uid_store", "_simple_command", "send", "socket",
    }  # fmt: skip
    for name in sorted(names):
        raw = _Recorder()
        ro = ReadOnlyClient(raw)
        try:
            attr = getattr(ro, name)
        except (ReadOnlyViolation, AttributeError):
            continue
        if not callable(attr):
            assert attr is not raw
            continue
        for args in write_args:
            with contextlib.suppress(ReadOnlyViolation, ValueError, TypeError):
                attr(*args)
        # only harmless ops may reach raw: login/logout, and select ONLY as readonly EXAMINE
        # (a folder literally named "EXPUNGE" may be opened read-only); never UID writes
        for (op, _), kw in zip(raw.calls, raw.kwargs, strict=True):
            assert op in {"login", "logout", "select"}, (name, raw.calls)
            if op == "select":
                assert kw == {"readonly": True}, (name, raw.calls)
        assert not any(c[0] == "uid" for c in raw.calls), (name, raw.calls)


def test_unicode_case_folding_cannot_fool_allow_lists() -> None:
    assert "\u017f".upper() == "S"  # the trick: U+017F upper-cases to ASCII S
    assert not imapmod.fetch_items_allowed("(RFC822.\u017fIZE)")
    assert not imapmod.fetch_items_allowed("(UID FLAG\u017f)")
    raw = _Recorder()
    ro = ReadOnlyClient(raw)
    for cmd in ("\u017ftore", "\u017fEARCH", "FETCH\u212a"):
        with pytest.raises(ReadOnlyViolation):
            ro.uid(cmd, "1", "+FLAGS", "(\\Deleted)")
    with pytest.raises(ReadOnlyViolation):
        ro.uid("\u017fearch", "ALL")
    assert raw.calls == []


def test_allowed_paths_still_reach_raw_with_checked_args() -> None:
    raw = _Recorder()
    ro = ReadOnlyClient(raw)
    ro.login("u", "p")
    assert ro.examine("[Gmail]/All Mail") == 1
    ro.uid("search", "UID 1:*")
    ro.uid("FETCH", "1:5", "(UID RFC822.SIZE BODY.PEEK[])")
    ro.logout()
    assert [c[0] for c in raw.calls] == ["login", "select", "uid", "uid", "logout"]
    assert raw.calls[2][1][0] == "SEARCH"  # normalised command forwarded
    with pytest.raises(ReadOnlyViolation):
        ro.uid("SEARCH", "ALL")  # closed: no client left in the registry


# --- 8. Review round 4: exact str only; subclasses cannot fake their checked value -------


def test_str_subclass_with_fake_str_is_refused() -> None:
    class Sneaky(str):
        def __str__(self) -> str:
            return "UID"

    smuggled = Sneaky("UID)\r\nA9 UID STORE 1 +FLAGS (\\Deleted)")
    raw = _Recorder()
    ro = ReadOnlyClient(raw)
    with pytest.raises(ReadOnlyViolation):
        ro.uid("FETCH", "1", smuggled)
    with pytest.raises(ReadOnlyViolation):
        ro._call("uid", Sneaky("FETCH"), "1", "(UID)")
    with pytest.raises(ReadOnlyViolation):
        ro._call(Sneaky("uid"), "FETCH", "1", "(UID)")
    with pytest.raises(ReadOnlyViolation):
        ro.login(Sneaky("u"), "p")
    with pytest.raises(ReadOnlyViolation):
        ro._call("examine", Sneaky('"INBOX"'))
    assert raw.calls == []


def test_bytes_subclass_with_fake_str_is_refused() -> None:
    class SneakyBytes(bytes):
        def __str__(self) -> str:
            return "ALL"

    raw = _Recorder()
    ro = ReadOnlyClient(raw)
    with pytest.raises(ReadOnlyViolation):
        ro.uid("SEARCH", SneakyBytes(b"ALL\r\nA9 EXPUNGE"))  # type: ignore[arg-type]
    with pytest.raises(ReadOnlyViolation):
        ro.uid("SEARCH", b"ALL")  # type: ignore[arg-type]
    with pytest.raises(ReadOnlyViolation):
        ro._call("logout", SneakyBytes(b"x"))
    assert raw.calls == []


def test_plain_str_arguments_still_work_and_are_sent_as_plain_str() -> None:
    raw = _Recorder()
    ro = ReadOnlyClient(raw)
    ro.login("u", "p")
    assert ro.examine("INBOX") == 1
    ro.uid("SEARCH", "UID 1:*")
    ro.uid("FETCH", "1", "(UID BODY.PEEK[HEADER])")
    ro.logout()
    assert [c[0] for c in raw.calls] == ["login", "select", "uid", "uid", "logout"]
    for _, args in raw.calls:
        assert all(type(a) is str for a in args)
