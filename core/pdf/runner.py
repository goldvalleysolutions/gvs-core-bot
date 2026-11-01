"""Run :func:`core.pdf.extract.pdf_text` in a resource-limited child process.

The child (``python -m core.pdf.worker``) gets the PDF on stdin and returns text on
stdout. It has a hard wall-clock timeout (killed and reaped on expiry, no zombies),
RLIMIT_CPU and RLIMIT_AS. Any failure raises :class:`PdfExtractError` with a
user-safe message naming the file; only the file name is logged, never content.
"""

from __future__ import annotations

import asyncio
import logging
import math
import subprocess
import sys
from pathlib import Path

from core.pdf.cmap import MAX_TEXT
from core.pdf.worker import EXIT_MEMORY, EXIT_TOO_LARGE

log = logging.getLogger("gvs.pdf")
DEFAULT_TIMEOUT = 5.0  # seconds, wall clock
DEFAULT_MEMORY = 512 * 1024 * 1024  # RLIMIT_AS for the child
_ROOT = Path(__file__).resolve().parents[2]  # the folder holding the ``core`` package


class PdfExtractError(ValueError):
    """The PDF could not be read. ``str(err)`` is safe to show to the user."""

    def __init__(self, message: str, name: str = "") -> None:
        super().__init__(message)
        self.name = name


class PdfExtractTimeout(PdfExtractError):
    """The child ran past its wall-clock or CPU limit and was killed."""


class PdfExtractTooLarge(PdfExtractError):
    """The PDF's streams inflate past the 32 MB cap (likely a decompression bomb)."""


def _label(name: str) -> str:
    return f"'{name}'" if name else "this PDF"


def extract_pdf_text(
    data: bytes,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_text: int = MAX_TEXT,
    memory: int = DEFAULT_MEMORY,
    name: str = "",
) -> str:
    """Text of a text PDF, at most ``max_text`` characters, extracted in a child
    process limited to ``timeout`` seconds (wall and CPU) and ``memory`` bytes.

    Raises :class:`PdfExtractTimeout`, :class:`PdfExtractTooLarge` or
    :class:`PdfExtractError`. Blocking: from async code use
    :func:`extract_pdf_text_async`.
    """
    cpu = max(1, math.ceil(timeout))
    cmd = [sys.executable, "-E", "-s", "-m", "core.pdf.worker", str(max_text), str(cpu)]
    proc = subprocess.Popen(  # noqa: S603 — fixed argv, our own interpreter and module
        [*cmd, str(memory)],
        cwd=_ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        out, _ = proc.communicate(data, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()  # reap: no zombie
        log.warning("pdf extract timed out after %.1fs: %s", timeout, name or "-")
        raise PdfExtractTimeout(
            f"Could not read {_label(name)}: it took too long to process.", name
        ) from None
    except BaseException:
        proc.kill()
        proc.communicate()
        raise
    code = proc.returncode
    if code == 0:
        return out.decode("utf-8", errors="replace")
    if code == EXIT_TOO_LARGE:
        log.warning("pdf refused (inflates past cap): %s", name or "-")
        raise PdfExtractTooLarge(
            f"Could not read {_label(name)}: it expands to more than 32 MB of data.", name
        )
    if code < 0 or code == EXIT_MEMORY:  # killed by a signal (SIGXCPU, SIGKILL) or OOM
        log.warning("pdf extract hit a resource limit (exit %s): %s", code, name or "-")
        raise PdfExtractTimeout(
            f"Could not read {_label(name)}: it needs too much time or memory to process.",
            name,
        )
    log.warning("pdf extract failed (exit %s): %s", code, name or "-")
    raise PdfExtractError(f"Could not read {_label(name)}: the file could not be parsed.", name)


async def extract_pdf_text_async(
    data: bytes,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_text: int = MAX_TEXT,
    memory: int = DEFAULT_MEMORY,
    name: str = "",
) -> str:
    """:func:`extract_pdf_text` in a worker thread, so the event loop keeps running."""
    return await asyncio.to_thread(
        extract_pdf_text, data, timeout=timeout, max_text=max_text, memory=memory, name=name
    )
