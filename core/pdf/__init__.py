"""Shared, hardened PDF text extraction for every bot.

Public API::

    extract_pdf_text(data, *, timeout=5.0, max_text=2*1024*1024, memory=512 MiB, name="")
    await extract_pdf_text_async(...)        # same, off the event loop

Both run the parser in a child process (minimal environment, no secrets) with a
wall-clock timeout plus RLIMIT_CPU and RLIMIT_AS, at most ``MAX_CHILDREN`` at once,
and raise :class:`PdfExtractError` (subclasses :class:`PdfExtractTimeout`,
:class:`PdfExtractTooLarge`, :class:`PdfExtractBusy`) with a user-safe message naming
the file. The in-process parser (``core.pdf.extract.pdf_text``, ``core.pdf.cmap``) has
no timeout and is deliberately not exported here: it is for core's own tests only.
"""

from core.pdf.cmap import MAX_TEXT
from core.pdf.extract import MAX_INFLATED
from core.pdf.runner import (
    DEFAULT_MEMORY,
    DEFAULT_TIMEOUT,
    PdfExtractBusy,
    PdfExtractError,
    PdfExtractTimeout,
    PdfExtractTooLarge,
    extract_pdf_text,
    extract_pdf_text_async,
    set_max_children,
)

__all__ = [
    "DEFAULT_MEMORY",
    "DEFAULT_TIMEOUT",
    "MAX_INFLATED",
    "MAX_TEXT",
    "PdfExtractBusy",
    "PdfExtractError",
    "PdfExtractTimeout",
    "PdfExtractTooLarge",
    "extract_pdf_text",
    "extract_pdf_text_async",
    "set_max_children",
]
