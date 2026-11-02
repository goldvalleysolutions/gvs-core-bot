"""Content-stream text: literal/hex strings shown by Tj/TJ/'/" inside BT..ET.

``_TOK`` is searched (not matched) so runs of numbers, whitespace and brackets are
skipped in C; only escapes, string openers, names and operators come back to Python.
Literal strings are collected with ``_LIT_RUN`` (possessive, no backtracking) jumping
from paren to paren, and hex strings with one ``_HEX_END`` search. Every token, string,
escape and nested paren is charged to a per-file :class:`Work` budget; the subprocess
timeout in :mod:`core.pdf.runner` is the CPU backstop behind it.
"""

from __future__ import annotations

import re

from core.pdf.cmap import MAX_TEXT, CMap

_TOK = re.compile(rb"\\[\s\S]|[(<]|/[^\s/<>\[\]()%{}]*|[A-Za-z*'\"]+")
_LIT_RUN = re.compile(rb"(?:[^\\()]++|\\[\s\S])*+")
_HEX_END = re.compile(rb"[<>]")
_NO_PAREN_ESC = re.compile(rb"[^\\()]*\Z")
# Loose enough for long kerned manuals (one string per glyph) to reach MAX_TEXT;
# about 25 units per glyph there, so 2 MiB of text needs ~55M of 128M.
MAX_STRING_WORK = 128 * 1024 * 1024  # work units per FILE
TOKEN_COST = 4  # per token handled in Python (operators, names, strings)
STRING_COST = 16  # per string, on top of its bytes
ESCAPE_COST = 16  # work units per backslash escape (each is a Python call)
PAREN_COST = 4  # per nested paren step inside a literal string


class Work:
    """Per-file budget for string work, so strings that decode to nothing still stop."""

    def __init__(self, units: int = MAX_STRING_WORK) -> None:
        self.left = units


def _plain(raw: bytes) -> str:
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    return raw.decode("latin-1")


def _hex_bytes(raw: bytes) -> bytes | None:
    if re.search(rb"[^0-9A-Fa-f\s]", raw):
        return None  # a <<dict>> or junk, not a hex string
    hexd = re.sub(rb"\s", b"", raw)
    if len(hexd) % 2:
        hexd += b"0"
    return bytes.fromhex(hexd.decode())


def _pdf_strings(
    content: bytes,
    limit: int = MAX_TEXT,
    fonts: dict[bytes, CMap] | None = None,
    work: Work | None = None,
) -> list[str]:
    """Text of each BT..ET block, from (literal) and <hex> strings shown by Tj/TJ/'/".

    ``fonts`` maps resource names (``/F1``) to ToUnicode CMaps; strings drawn in such a
    font are decoded through it (subset TrueType / Identity-H fonts), else as Latin-1.
    Stops as soon as ``limit`` chars are collected or ``work`` runs out.
    """
    fonts = fonts or {}
    work = work if work is not None else Work()
    out: list[str] = []
    line: list[str] = []
    pending: list[str] = []
    in_bt = False
    used = 0
    pend_n = 0  # chars in ``pending`` (not yet in ``used``)
    cmap: CMap | None = None
    last_name = b""
    n = len(content)
    pos = 0
    search = _TOK.search
    while pos < n and used + pend_n < limit and work.left > 0:
        m = search(content, pos)
        if m is None:
            break
        pos = m.end()
        tok = m.group()
        work.left -= TOKEN_COST
        if tok == b"(":
            start, depth = pos, 1
            close = content.find(b")", pos)
            if close >= 0 and _NO_PAREN_ESC.match(content, pos, close):
                buf, pos, depth = (
                    content[pos:close],
                    close + 1,
                    0,
                )  # plain (text) string
            while depth:
                work.left -= PAREN_COST  # nested parens: each step is a Python loop turn
                if work.left <= 0:
                    buf = content[start:pos]
                    break
                pos = _LIT_RUN.match(content, pos).end()
                if pos >= n:
                    buf = content[start:n]
                    break
                c = content[pos]
                if c == 0x5C:  # lone backslash at the very end
                    buf, pos = content[start:pos], n
                    break
                pos += 1
                depth += 1 if c == 0x28 else -1
                if not depth:
                    buf = content[start : pos - 1]
                    break
            room = limit - used - pend_n
            width = cmap.width if cmap is not None else 2
            cut = min(len(buf), room * width * 4 + 8)
            escapes = buf.count(b"\\", 0, cut)  # each one is a Python call in unescape
            if escapes * ESCAPE_COST > work.left:
                cut = cut * max(work.left, 0) // (escapes * ESCAPE_COST)
                escapes = buf.count(b"\\", 0, cut)
            work.left -= cut + STRING_COST + escapes * ESCAPE_COST
            if in_bt:
                seg = buf[:cut] if cut < len(buf) else buf
                raw = _pdf_unescape_bytes(seg, room * width + 2) if escapes else seg
                if cmap is not None:
                    text = cmap.decode(raw[: room * width], room)
                else:
                    text = _plain(raw[: room * 2 + 2])[:room]
                pending.append(text)
                pend_n += len(text)
        elif tok == b"<":
            j = _HEX_END.search(content, pos)
            end = j.start() if j else n
            room = limit - used - pend_n
            width = cmap.width if cmap is not None else 2
            cut = min(end - pos, room * width * 4 + 8)
            work.left -= cut + STRING_COST
            if in_bt and end > pos:
                raw = _hex_bytes(content[pos : pos + cut])
                if raw:
                    if cmap is not None:
                        text = cmap.decode(raw[: room * width], room)
                    else:
                        text = _plain(raw[: room * 2 + 2])[:room]
                    pending.append(text)
                    pend_n += len(text)
            pos = end + 1
        elif tok[0] == 0x2F:  # /Name
            last_name = tok
        elif tok == b"Tf":
            cmap = fonts.get(last_name)
        elif not in_bt:
            in_bt = tok == b"BT"
            line, pending, pend_n = [], [], 0
        elif tok == b"ET":
            if line:  # empty blocks add nothing (pdf_text drops blank strings anyway)
                out.append("".join(line))
                used += len(out[-1])
            in_bt = False
        elif tok in (b"Tj", b"TJ", b"'", b'"'):
            if tok in (b"'", b'"'):
                line.append("\n")
            line.extend(pending)
            used += pend_n
            pending, pend_n = [], 0
        elif tok in (b"T*", b"Td", b"TD"):
            line.append("\n")
    capped = used + pend_n >= limit or work.left <= 0
    if capped and in_bt and (line or pending):  # stopped mid-block: keep what was shown
        out.append("".join(line + pending))
    return out


_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"(": b"(", b")": b")", b"\\": b"\\"}


_UNESC_RE = re.compile(rb"\\(?:[0-7]{1,3}|[nrt()\\])?")
_UNESC = {b"\\" + k: v for k, v in _ESC.items()}
_UNESC.update(
    {
        b"\\" + format(i, "o").zfill(w).encode(): bytes([i & 0xFF])
        for w in (1, 2, 3)
        for i in range(8**w)
    }
)


def _pdf_unescape_bytes(raw: bytes, limit: int | None = None) -> bytes:
    """Unescape a literal string (``\\n \\r \\t \\( \\) \\\\``, octal; any other backslash
    is dropped, a trailing lone one kept) in one regex scan, producing at most ``limit``
    bytes. Each output byte uses at most 4 input bytes, so the input is cut first."""
    if limit is not None and len(raw) > limit * 4 + 4:
        raw, end = raw[: limit * 4 + 4], -1
    else:
        end = len(raw)
    get = _UNESC.get
    res = bytearray()  # built in place: memory stays O(output), not one piece per escape
    last = 0
    for m in _UNESC_RE.finditer(raw):
        res += raw[last : m.start()]
        last = m.end()
        res += get(m.group()) or (b"\\" if last == end else b"")
    res += raw[last:]
    return bytes(res if limit is None else res[:limit])


def _pdf_unescape(raw: bytes) -> str:
    return _pdf_unescape_bytes(raw).decode("latin-1")
