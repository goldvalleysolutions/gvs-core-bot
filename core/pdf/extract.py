"""``pdf_text``: best-effort text from a text PDF, in-process (no timeout here).

Callers should use :func:`core.pdf.extract_pdf_text`, which runs this in a
resource-limited child process. Flate or plain streams, no OCR. Caps: MAX_INFLATED
decompressed bytes (PdfTooLarge), MAX_STREAMS streams, MAX_TEXT characters, one CMap
Budget and one Work budget per file.
"""

from __future__ import annotations

import bisect
import re
import zlib

from core.pdf.cmap import MAX_TEXT, Budget, CMap, no_surrogates, parse_cmap
from core.pdf.strings import Work, _pdf_strings

MAX_INFLATED = 32 * 1024 * 1024  # total decompressed stream bytes per file (bomb cap)
MAX_STREAMS = 5000
TOO_BIG = "That PDF expands to more than 32 MB of data."


class PdfTooLarge(ValueError):
    """The PDF's streams inflate past MAX_INFLATED (likely a decompression bomb)."""


def _streams(data: bytes):
    """(offset, raw body) of each stream, found with bytes.find (linear), <= MAX_STREAMS."""
    pos = 0
    for _ in range(MAX_STREAMS):
        i = data.find(b"stream", pos)
        if i < 0:
            return
        start = i + 6
        if data[start : start + 2] == b"\r\n":
            start += 2
        elif data[start : start + 1] in (b"\n", b"\r"):
            start += 1
        else:
            pos = start
            continue
        end = data.find(b"endstream", start)
        if end < 0:
            return
        yield i, data[start:end].rstrip(b"\r\n")
        pos = end + 9


_OBJ = re.compile(rb"(\d{1,10})\s+\d{1,5}\s+obj\b")
_REF = rb"(\d{1,10})\s+\d{1,5}\s+R"


def _font_names(data: bytes, objs: dict[int, bytes]) -> dict[bytes, int]:
    """Resource name (``/F1``) -> font object number, from every ``/Font <<..>>`` dict."""
    names: dict[bytes, int] = {}
    bodies = [m.group(1) for m in re.finditer(rb"/Font\s*<<([^<>]{0,8192})>>", data)]
    for m in re.finditer(rb"/Font\s+" + _REF, data):
        body = objs.get(int(m.group(1)), b"")
        inner = re.search(rb"<<([^<>]{0,8192})>>", body)
        if inner:
            bodies.append(inner.group(1))
    for body in bodies:
        for name, num in re.findall(rb"(/[^\s/<>\[\]()%{}]+)\s+" + _REF, body):
            names.setdefault(name, int(num))
    return names


_USED_FONT = re.compile(rb"(/[^\s/<>\[\]()%{}]+)\s+[-+]?[\d.]+\s+Tf")


def pdf_text(data: bytes, max_text: int = MAX_TEXT, work: Work | None = None) -> str:
    """Best-effort text from a text PDF (Flate or plain streams, no OCR).

    Fonts with a ToUnicode CMap (LibreOffice/Word subset TrueType, Identity-H) are
    decoded through it. Only the ToUnicode streams of fonts the page content actually
    selects (``/F1 10 Tf``) are parsed, under one per-file Budget. Every stream body,
    compressed or not, counts against MAX_INFLATED (raises PdfTooLarge); streams are
    capped at MAX_STREAMS and the extracted text at MAX_TEXT characters.
    """
    starts = [(m.start(), int(m.group(1))) for m in _OBJ.finditer(data)]
    objs: dict[int, bytes] = {}
    for k, (pos, num) in enumerate(starts):  # object dict text (stream data excluded)
        end = starts[k + 1][0] if k + 1 < len(starts) else len(data)
        body = data[pos:end]
        cut = body.find(b"stream")
        objs[num] = body[: cut if cut >= 0 else 4096][:4096]
    offsets = [p for p, _ in starts]
    budget = MAX_INFLATED
    streams: list[tuple[int, bytes]] = []  # (object number or -1, decoded body)
    for at, raw in _streams(data):
        try:
            inflater = zlib.decompressobj()
            out = inflater.decompress(raw, budget + 1)
            if len(out) > budget or inflater.unconsumed_tail:
                raise PdfTooLarge(TOO_BIG)
            raw = out
        except zlib.error:
            if len(raw) > budget:  # plain streams count too
                raise PdfTooLarge(TOO_BIG) from None
        budget -= len(raw)
        k = bisect.bisect_right(offsets, at) - 1
        streams.append((starts[k][1] if k >= 0 else -1, raw))
    # Fonts first: which ToUnicode objects do the selected fonts point at?
    names = _font_names(data, objs)
    used: set[bytes] = set()
    for _num, raw in streams:
        used.update(m.group(1) for m in _USED_FONT.finditer(raw))
    want: dict[int, list[bytes]] = {}
    for name in used:
        font_num = names.get(name)
        tu = re.search(rb"/ToUnicode\s+" + _REF, objs.get(font_num, b"")) if font_num else None
        if tu:
            want.setdefault(int(tu.group(1)), []).append(name)
    fonts: dict[bytes, CMap] = {}
    cmap_budget = Budget()
    contents: list[bytes] = []
    for num, raw in streams:
        if num in want:
            parsed = parse_cmap(raw, cmap_budget)  # stops (partial/None) when over budget
            if parsed:
                for name in want.pop(num):
                    fonts[name] = parsed
        elif b"BT" in raw:
            contents.append(raw)
    texts: list[str] = []
    left = max_text
    work = work if work is not None else Work()
    for raw in contents:
        for t in _pdf_strings(raw, left, fonts, work):
            if t.strip():
                texts.append(t)
                left -= len(t) + 1
        if left <= 0 or work.left <= 0:
            break
    return no_surrogates("\n".join(texts)[:max_text])
