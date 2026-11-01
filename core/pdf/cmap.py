"""ToUnicode CMaps: glyph codes -> Unicode (bfchar, bfrange, arrays; Identity-H).

Lifted from Manuals Expert's extractor. Parsing is linear (``bytes.find`` blocks and
bounded regexes) and shares one per-file :class:`Budget` across every map in a PDF.
"""

from __future__ import annotations

import re
import sys
from array import array
from itertools import islice, repeat

MAX_TEXT = 2 * 1024 * 1024  # extracted text kept per file
MAX_CMAP = 1024 * 1024  # CMap bytes parsed per FILE (all ToUnicode maps together)
MAX_CMAP_CODES = 65536  # CMap codes kept per FILE (all ToUnicode maps together)


class Budget:
    def __init__(self, codes: int = MAX_CMAP_CODES, size: int = MAX_CMAP) -> None:
        self.codes = codes
        self.bytes = size


class CMap:
    """A font's ToUnicode map: glyph code bytes -> Unicode text."""

    def __init__(self, width: int, codes: dict[int, str]) -> None:
        self.width = width
        self.codes = codes
        self._table: list[str] | None = None

    def decode(self, raw: bytes, limit: int = MAX_TEXT) -> str:
        """Decode at most ``limit`` chars; one code can map to several (up to 8).

        Codes are looked up with ``map`` in C, in chunks, so a long string costs no
        per-code Python work and stops once ``limit`` chars are out."""
        w = self.width
        count = min(len(raw) // w, limit)
        if w == 1:
            if self._table is None:
                self._table = [self.codes.get(i, "") for i in range(256)]
            if count <= 256:  # short string: one join, no chunking
                return "".join(map(self._table.__getitem__, raw[:count]))[:limit]
            codes = map(self._table.__getitem__, raw[:count])
        elif w == 2:
            nums = array("H", raw[: count * 2])
            if sys.byteorder == "little":
                nums.byteswap()
            codes = map(self.codes.get, nums, repeat(""))
        else:
            codes = (
                self.codes.get(int.from_bytes(raw[i : i + w], "big"), "")
                for i in range(0, count * w, w)
            )
        out: list[str] = []
        got = taken = 0
        step = max(256, limit // 8 + 1)
        while got < limit and taken < count:
            part = "".join(islice(codes, step))
            taken += step
            out.append(part)
            got += len(part)
        return "".join(out)[:limit]


MAX_DST_HEX = 32  # CMap destination per code: 32 hex digits = 8 UTF-16 units, rest dropped
_SURROGATE = re.compile("[\ud800-\udfff]")


def no_surrogates(text: str) -> str:
    """Lone UTF-16 surrogates cannot be UTF-8 encoded (pages and replies would 500)."""
    return _SURROGATE.sub("\ufffd", text)


def _char(cp: int) -> str:
    return "\ufffd" if 0xD800 <= cp <= 0xDFFF else chr(cp)


def _utf16(hexd: bytes) -> str:
    try:
        raw = bytes.fromhex(hexd[:MAX_DST_HEX].decode())
    except ValueError:
        return ""
    return no_surrogates(raw.decode("utf-16-be", errors="replace"))


def _blocks(text: bytes, begin: bytes, end: bytes) -> list[bytes]:
    """Bodies between begin/end markers, found with bytes.find (linear)."""
    out, pos = [], 0
    while True:
        i = text.find(begin, pos)
        if i < 0:
            return out
        j = text.find(end, i)
        if j < 0:
            return out
        out.append(text[i + len(begin) : j])
        pos = j + len(end)


def parse_cmap(text: bytes, budget: Budget | None = None) -> CMap | None:
    """bfchar / bfrange entries of a ToUnicode CMap (linear block search, budgeted).

    A bfrange destination is incremented by Unicode code point, so a surrogate-pair
    destination carries correctly (U+1F5FF + 1 = U+1F600).

    ``budget`` is shared across one file: when its codes or bytes run out, parsing
    stops and the map keeps what it has (the file may then be refused as unreadable).
    """
    budget = budget or Budget()
    if budget.bytes <= 0 or budget.codes <= 0:
        return None
    text = text[: budget.bytes]
    budget.bytes -= len(text)
    space = _blocks(text, b"begincodespacerange", b"endcodespacerange")
    first = re.search(rb"<([0-9A-Fa-f]{1,8})>", space[0]) if space else None
    if first is None:  # no codespacerange: infer from the first source code
        first = re.search(rb"begin(?:bfchar|bfrange)\s*<([0-9A-Fa-f]{1,8})>", text)
    width = max(1, len(first.group(1)) // 2) if first else 1
    codes: dict[int, str] = {}

    def room() -> bool:
        return budget.codes > 0

    def put(code: int, value: str) -> None:
        codes[code] = value
        budget.codes -= 1

    for block in _blocks(text, b"beginbfchar", b"endbfchar"):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]{1,8})>\s*<([0-9A-Fa-f]{0,256})>", block):
            if not room():
                break
            put(int(src, 16), _utf16(dst))
    for block in _blocks(text, b"beginbfrange", b"endbfrange"):
        for lo, hi, dst, arr in re.findall(
            rb"<([0-9A-Fa-f]{1,8})>\s*<([0-9A-Fa-f]{1,8})>\s*(?:<([0-9A-Fa-f]{1,256})>|\[([^\[\]]{0,65536})\])",
            block,
        ):
            if not room():
                break
            lo_i = int(lo, 16)
            hi_i = min(int(hi, 16), lo_i + budget.codes - 1)
            if arr:
                for k, d in enumerate(re.findall(rb"<([0-9A-Fa-f]{0,256})>", arr)):
                    if lo_i + k > hi_i or not room():
                        break
                    put(lo_i + k, _utf16(d))
            else:
                base = _utf16(dst)
                if not base:
                    continue
                head, cp0 = base[:-1], ord(base[-1])
                n = min(hi_i - lo_i + 1, 0x10FFFF - cp0 + 1, budget.codes)
                codes.update((lo_i + k, head + _char(cp0 + k)) for k in range(n))
                budget.codes -= n
    return CMap(width, codes) if codes else None
