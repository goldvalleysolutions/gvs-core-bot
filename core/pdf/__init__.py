"""Shared, hardened PDF text extraction for every bot.

Public API::

    extract_pdf_text(data, *, timeout=5.0, max_text=2*1024*1024, memory=512 MiB, name="")
    await extract_pdf_text_async(...)        # same, off the event loop

Both run the parser in a child process with a wall-clock timeout plus RLIMIT_CPU and
RLIMIT_AS, and raise :class:`PdfExtractError` (subclasses :class:`PdfExtractTimeout`,
:class:`PdfExtractTooLarge`) with a user-safe message naming the file. The pure
in-process helpers (``pdf_text``, ``parse_cmap``, ``no_surrogates``) are for tests.
"""

from core.pdf.cmap import MAX_TEXT, Budget, CMap, no_surrogates, parse_cmap
from core.pdf.extract import MAX_INFLATED, PdfTooLarge, pdf_text
from core.pdf.runner import (
    DEFAULT_MEMORY,
    DEFAULT_TIMEOUT,
    PdfExtractError,
    PdfExtractTimeout,
    PdfExtractTooLarge,
    extract_pdf_text,
    extract_pdf_text_async,
)

__all__ = [
    "DEFAULT_MEMORY",
    "DEFAULT_TIMEOUT",
    "MAX_INFLATED",
    "MAX_TEXT",
    "Budget",
    "CMap",
    "PdfExtractError",
    "PdfExtractTimeout",
    "PdfExtractTooLarge",
    "PdfTooLarge",
    "extract_pdf_text",
    "extract_pdf_text_async",
    "no_surrogates",
    "parse_cmap",
    "pdf_text",
]
