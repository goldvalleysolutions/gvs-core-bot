"""core.pdf: shared PDF text extraction (child process, timeout, rlimits, caps).

Timing asserts use generous margins; budgets are checked with work counters and
``process_time`` where possible, not tight wall-clock bounds."""

from __future__ import annotations

import asyncio
import os
import random
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

import pytest

import core.pdf
from core.pdf import (
    MAX_TEXT,
    PdfExtractBusy,
    PdfExtractError,
    PdfExtractTimeout,
    PdfExtractTooLarge,
    extract_pdf_text,
    extract_pdf_text_async,
    runner,
)
from core.pdf.cmap import Budget, no_surrogates, parse_cmap
from core.pdf.extract import pdf_text
from core.pdf.strings import MAX_STRING_WORK, Work, _pdf_strings

FIXTURE = Path(__file__).parent / "fixtures" / "gameready-cold-unit.pdf"
MAPPED = b"0041" * 64  # 'A' -> 64 x 'A' (CMap expansion)


def make_pdf(content: bytes, cmap: bytes | None = None, fonts: int = 1) -> bytes:
    space = b"begincodespacerange <00> <FF> endcodespacerange "
    cmap = cmap or space + b"beginbfchar <41> <" + MAPPED + b"> endbfchar"
    names = b" ".join(b"/F%d 1 0 R" % i for i in range(1, fonts + 1))
    z = zlib.compress(content, 6)
    return (
        b"%PDF-1.4\n1 0 obj << /Type /Font /ToUnicode 2 0 R >> endobj\n"
        + b"2 0 obj << /Length %d >>\nstream\n" % len(cmap)
        + cmap
        + b"\nendstream\nendobj\n3 0 obj << /Resources << /Font << "
        + names
        + b" >> >> >> endobj\n"
        + b"10 0 obj << /Length %d /Filter /FlateDecode >>\nstream\n" % len(z)
        + z
        + b"\nendstream\nendobj\n"
    )


def kerned_manual(pages: int = 400, lines: int = 60, width: int = 100) -> tuple[bytes, list[str]]:
    """A long manual drawn one glyph per string in kerned TJ arrays."""
    rnd = random.Random(7)  # noqa: S311 — test data
    words = [
        "pressure",
        "valve",
        "compressor",
        "refrigerant",
        "torque",
        "bolt",
        "inspect",
        "replace",
        "filter",
    ]
    parts, expect = [b"%PDF-1.4\n"], []
    for p in range(pages):
        rows = []
        for n in range(lines):
            text = (f"p{p}l{n} " + " ".join(rnd.choice(words) for _ in range(20)))[:width]
            expect.append(text)
            glyphs = b"".join(b"(" + bytes([c]) + b")-12 " for c in text.encode())
            rows.append(b"BT /F1 9 Tf 72 %d Td [" % (800 - n * 12) + glyphs + b"] TJ ET")
        z = zlib.compress(b"\n".join(rows))
        parts.append(
            b"%d 0 obj << /Length %d /Filter /FlateDecode >>\nstream\n" % (p + 10, len(z))
            + z
            + b"\nendstream\nendobj\n"
        )
    return b"".join(parts), expect


# --- pure helpers ------------------------------------------------------------------


def test_libreoffice_fixture_in_process_and_subprocess() -> None:
    data = FIXTURE.read_bytes()
    text = pdf_text(data)
    assert "Section 4: Error E3 (low water)" in text
    assert extract_pdf_text(data, name="gameready-cold-unit.pdf") == text


def test_parse_cmap_and_surrogates() -> None:
    cm = parse_cmap(
        b"begincodespacerange <0000> <FFFF> endcodespacerange "
        b"beginbfchar <0001> <0041> endbfchar "
        b"beginbfrange <0010> <0011> <D83DDDFF> <0020> <0021> [<0042> <0043>] endbfrange"
    )
    assert cm is not None and cm.width == 2
    assert cm.decode(b"\x00\x01\x00\x10\x00\x11\x00\x20\x00\x21") == "A\U0001f5ff\U0001f600BC"
    assert no_surrogates("a\ud800b") == "a\ufffdb"


def test_cmap_destination_cap_and_budget() -> None:
    long_dst = b"0041" * 16  # 64 hex digits
    cm = parse_cmap(b"beginbfchar <01> <" + long_dst + b"> endbfchar")
    assert cm is not None and cm.decode(b"\x01") == "A" * 8  # 32 hex digits kept
    budget = Budget(codes=10)
    big = parse_cmap(b"beginbfrange <0000> <FFFF> <0041> endbfrange", budget)
    assert big is not None and len(big.codes) == 10 and budget.codes == 0


def test_text_cap_stops_quickly_with_unlimited_work() -> None:
    content = b"BT (" + b"x" * (12 * 1024 * 1024) + b") Tj ET"
    work = Work(10**15)
    t = time.process_time()
    out = "".join(_pdf_strings(content, MAX_TEXT, {}, work))
    assert len(out) == MAX_TEXT
    assert 10**15 - work.left < 64 * 1024 * 1024  # stopped at the cap, not the budget
    assert time.process_time() - t < 3.0


def test_long_kerned_manual_reaches_the_text_cap() -> None:
    data, expect = kerned_manual()
    work = Work()
    text = pdf_text(data, work=work)
    assert len(text) == MAX_TEXT
    assert work.left > MAX_STRING_WORK // 4, "the work budget must not be what stops it"
    assert all(line in text for line in expect[:5000])
    assert extract_pdf_text(data) == text  # default 5 s timeout


def test_nested_parens_are_charged_to_the_budget() -> None:
    work = Work(100_000)
    _pdf_strings(b"BT (" + b"(" * 1_000_000, MAX_TEXT, {}, work)
    # stopped inside the paren loop near the budget, not after walking all 1M parens
    assert -200_000 < work.left <= 0


# --- hostile inputs through the child process ---------------------------------------

N = 3_000_000
UNMAPPED = b"BT /F1 1 Tf "
HOSTILE = {
    "deep_parens": b"BT (" + b"(" * (N // 2) + b")" * (N // 2) + b") Tj ET",
    "unterminated_parens": b"BT (" + b"(" * N,
    "open_paren_repeats": b"BT " + b"(B" * (N // 2),
    "escaped_paren_repeats": b"BT " + b"(\\)" * (N // 3),
    "tf_switch_flood": b"BT " + b"/F1 1 Tf " * (N // 9) + b"ET",
    "name_flood": b"BT " + b"/a " * (N // 3) + b"ET",
    "tj_many_strings": b"BT /F1 1 Tf [" + b"(A)" * (N // 3) + b"] TJ ET",
    "escape_flood": UNMAPPED + b"(" + b"\\102" * (N // 4) + b") Tj ET",
    "cmap_expansion": UNMAPPED + b"(" + b"A" * N + b") Tj ET",
}


def _cmap(n: int) -> bytes:
    body = b"begincodespacerange <0000> <FFFF> endcodespacerange\n%d beginbfchar\n" % n
    body += b"".join(b"<%04X><%04X>\n" % (i % 65536, 0x41 + i % 26) for i in range(n))
    return body + b"endbfchar"


def many_cmaps(fonts: int = 40) -> bytes:
    """Many fonts, each with its own 60k-code CMap (amplification)."""
    z = zlib.compress(_cmap(60000))
    out = [b"%PDF-1.4\n1 0 obj << /Font << "]
    out.append(
        b" ".join(b"/F%d %d 0 R" % (i, 2 + 2 * i) for i in range(fonts)) + b" >> >> endobj\n"
    )
    for i in range(fonts):
        out.append(
            b"%d 0 obj << /Type /Font /ToUnicode %d 0 R >> endobj\n" % (2 + 2 * i, 3 + 2 * i)
        )
        out.append(
            b"%d 0 obj << /Filter /FlateDecode >>\nstream\n" % (3 + 2 * i)
            + z
            + b"\nendstream\nendobj\n"
        )
    content = b"BT " + b" ".join(b"/F%d 12 Tf <00010002> Tj" % i for i in range(fonts)) + b" ET"
    out.append(
        b"%d 0 obj << >>\nstream\n" % (3 + 2 * fonts)
        + zlib.compress(content)
        + b"\nendstream\nendobj\n"
    )
    return b"".join(out)


@pytest.mark.parametrize("case", [*HOSTILE, "many_cmaps"])
def test_hostile_input_finishes_or_refuses_in_time(case: str) -> None:
    data = many_cmaps() if case == "many_cmaps" else make_pdf(HOSTILE[case])
    start = time.monotonic()
    try:
        text = extract_pdf_text(data, timeout=5.0, name=f"{case}.pdf")
        assert len(text) <= MAX_TEXT
        text.encode("utf-8")
    except PdfExtractError as err:
        assert f"{case}.pdf" in str(err)
    assert time.monotonic() - start < 5.0 + 3.0


def test_bomb_is_refused_loudly() -> None:
    bomb = make_pdf(b"BT (" + b"A" * (40 * 1024 * 1024) + b") Tj ET")
    with pytest.raises(
        PdfExtractTooLarge,
        match=r"^Could not read 'bomb.pdf': it is too large to process. "
        r"Try a smaller file, or split it into parts.$",
    ):
        extract_pdf_text(bomb, name="bomb.pdf")


# --- timeout, rlimits, no zombies, event loop -------------------------------------


def _zombies() -> list[str]:
    me, found = str(os.getpid()), []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        fields = stat.rsplit(")", 1)[1].split()
        if fields[0] == "Z" and fields[1] == me:
            found.append(entry.name)
    return found


SLOW = make_pdf(b"BT (" + b"(" * 30_000_000)  # ~8 s of CPU in process


def test_timeout_refuses_kills_and_reaps(caplog: pytest.LogCaptureFixture) -> None:
    start = time.monotonic()
    with pytest.raises(PdfExtractTimeout) as err:
        extract_pdf_text(SLOW, timeout=0.5, name="slow-manual.pdf")
    assert time.monotonic() - start < 4.0
    assert str(err.value) == (
        "Could not read 'slow-manual.pdf': it is too large or complex to process. "
        "Try a smaller file, or split it into parts."
    )
    assert "slow-manual.pdf" in caplog.text and "((" not in caplog.text
    assert _zombies() == []


def test_cpu_rlimit_kills_the_child() -> None:
    # Wall timeout far away: the 1 s RLIMIT_CPU in the child is what stops it.
    start = time.monotonic()
    with pytest.raises(PdfExtractTimeout, match="too large or complex"):
        _cpu_only(SLOW)
    assert time.monotonic() - start < 10.0
    assert _zombies() == []


def _cpu_only(data: bytes) -> str:
    from core.pdf import runner

    real = runner.math.ceil
    try:
        runner.math.ceil = lambda _t: 1  # type: ignore[assignment]
        return extract_pdf_text(data, timeout=20.0, name="x.pdf")
    finally:
        runner.math.ceil = real  # type: ignore[assignment]


def test_child_sets_rlimits() -> None:
    code = (
        "import resource; from core.pdf.worker import limit; limit(3, 512*1024*1024);"
        "g = resource.getrlimit;"
        "print(g(resource.RLIMIT_CPU)[0], g(resource.RLIMIT_AS)[0])"
    )
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, check=True)  # noqa: S603
    assert out.stdout.split() == [b"3", str(512 * 1024 * 1024).encode()]


def test_async_keeps_the_event_loop_responsive() -> None:
    async def main() -> tuple[int, BaseException | None]:
        ticks = 0
        done = False

        async def ticker() -> None:
            nonlocal ticks
            while not done:
                ticks += 1
                await asyncio.sleep(0.01)

        task = asyncio.create_task(ticker())
        failure: BaseException | None = None
        try:
            await extract_pdf_text_async(SLOW, timeout=1.0, name="slow.pdf")
        except PdfExtractTimeout as err:
            failure = err
        done = True
        await task
        return ticks, failure

    ticks, failure = asyncio.run(main())
    assert isinstance(failure, PdfExtractTimeout)
    assert ticks >= 20  # ~100 expected in 1 s; the loop was never blocked
    assert _zombies() == []


# --- round 1: no secrets in the child, concurrency limit, exports ---------------------


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "WORKER", "tests.pdf_probe")


def test_child_gets_no_parent_secrets(probe: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "fake-value-for-test")
    monkeypatch.setenv("GVS_FAKE_SECRET", "nope")
    names = extract_pdf_text(b"ENV").split()
    assert "OPENAI_API_KEY" not in names and "GVS_FAKE_SECRET" not in names
    assert set(names) <= {"PATH", "LANG", "LC_CTYPE", "PWD"}


def test_output_truncated_to_max_text_in_parent(probe: None) -> None:
    assert extract_pdf_text(b"SLEEP", max_text=1) == "o"


@pytest.fixture
def two_slots() -> object:
    runner.set_max_children(2)
    yield
    runner.set_max_children(min(os.cpu_count() or 2, 4))


def _count_active(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    seen = {"now": 0, "max": 0}
    lock = threading.Lock()
    real = runner._run

    def counted(*a: object, **k: object) -> str:
        with lock:
            seen["now"] += 1
            seen["max"] = max(seen["max"], seen["now"])
        try:
            return real(*a, **k)
        finally:
            with lock:
                seen["now"] -= 1

    monkeypatch.setattr(runner, "_run", counted)
    return seen


def test_limit_holds_sync(probe: None, two_slots: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "BUSY_WAIT", 30.0)
    seen = _count_active(monkeypatch)
    threads = [threading.Thread(target=extract_pdf_text, args=(b"SLEEP",)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert seen["max"] == 2


def test_limit_holds_async(probe: None, two_slots: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "BUSY_WAIT", 30.0)
    seen = _count_active(monkeypatch)

    async def main() -> list[str]:
        return await asyncio.gather(*(extract_pdf_text_async(b"SLEEP") for _ in range(6)))

    assert asyncio.run(main()) == ["ok"] * 6
    assert seen["max"] == 2


def test_busy_refusal_when_saturated(
    probe: None, two_slots: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "BUSY_WAIT", 0.1)
    for _ in range(2):  # hold both slots
        assert runner._slots.acquire(blocking=False)
    try:
        start = time.monotonic()
        with pytest.raises(PdfExtractBusy, match=r"'x.pdf': the bot is busy"):
            extract_pdf_text(b"SLEEP", name="x.pdf")
        with pytest.raises(PdfExtractBusy):
            asyncio.run(extract_pdf_text_async(b"SLEEP", name="x.pdf"))
        assert time.monotonic() - start < 1.5
    finally:
        runner._slots.release()
        runner._slots.release()
    assert extract_pdf_text(b"SLEEP") == "ok"  # slots free again


def test_in_process_parser_is_not_exported() -> None:
    for helper in ("pdf_text", "parse_cmap", "no_surrogates", "CMap", "Budget"):
        assert not hasattr(core.pdf, helper), helper


# --- round 2: cancelled async calls keep their slot; user messages; stream cap ---------


def _live_workers() -> int:
    n = 0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmd = (entry / "cmdline").read_bytes().split(b"\0")
            stat = (entry / "stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if b"core.pdf.worker" in cmd and stat[1] == str(os.getpid()) and stat[0] != "Z":
            n += 1
    return n


def test_cancelled_async_calls_keep_their_slots(
    two_slots: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "BUSY_WAIT", 0.1)

    async def cancel_two() -> None:
        tasks = [
            asyncio.create_task(extract_pdf_text_async(SLOW, timeout=2.0, name="s.pdf"))
            for _ in range(2)
        ]
        await asyncio.sleep(0.5)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(cancel_two())
    assert _live_workers() == 2  # orphaned children still running...
    with pytest.raises(PdfExtractBusy):  # ...so they still hold both slots
        extract_pdf_text(SLOW, timeout=2.0, name="new.pdf")
    assert _live_workers() <= 2
    deadline = time.monotonic() + 10
    while not runner._slots.acquire(blocking=False):  # freed once the children end
        assert time.monotonic() < deadline
        time.sleep(0.05)
    runner._slots.release()
    assert _live_workers() == 0 and _zombies() == []


def test_message_per_error_type(probe: None) -> None:
    with pytest.raises(PdfExtractError) as err:
        extract_pdf_text(b"FAIL", name="x.pdf")
    assert type(err.value) is PdfExtractError
    assert str(err.value) == (
        "Could not read 'x.pdf': the file looks damaged or isn't a standard PDF. "
        "Try saving or exporting it as a PDF again and re-upload it."
    )
    with pytest.raises(PdfExtractError, match=r"^Could not read this PDF: "):
        extract_pdf_text(b"FAIL")


def test_stream_cap_is_a_silent_cutoff() -> None:
    from core.pdf.extract import MAX_STREAMS

    body = b"".join(
        b"%d 0 obj << >>\nstream\nq Q\nendstream\nendobj\n" % i for i in range(MAX_STREAMS)
    )
    late = b"9999 0 obj << >>\nstream\nBT (after the cap) Tj ET\nendstream\nendobj\n"
    assert "after the cap" not in pdf_text(b"%PDF-1.4\n" + body + late)
    assert "after the cap" in pdf_text(b"%PDF-1.4\n" + late)
