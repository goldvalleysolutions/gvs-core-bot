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
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.pdf.cmap import MAX_TEXT
from core.pdf.worker import EXIT_MEMORY, EXIT_TOO_LARGE

log = logging.getLogger("gvs.pdf")
DEFAULT_TIMEOUT = 5.0  # seconds, wall clock
DEFAULT_MEMORY = 512 * 1024 * 1024  # RLIMIT_AS for the child
_ROOT = Path(__file__).resolve().parents[2]  # the folder holding the ``core`` package
WORKER = "core.pdf.worker"
# The child gets no secrets: a minimal environment, not the bot's (API keys live there).
CHILD_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
BUSY_WAIT = 0.5  # seconds to wait for a free slot before refusing as busy
MAX_CHILDREN = min(os.cpu_count() or 2, 4)
_slots = threading.BoundedSemaphore(MAX_CHILDREN)
_pool = ThreadPoolExecutor(max_workers=MAX_CHILDREN, thread_name_prefix="pdf")


def set_max_children(n: int) -> None:
    """Change how many extraction children may run at once (process-wide).

    Call it at startup (or in tests) only, before any extraction runs: calls already
    holding a slot of the old limit release it to the old semaphore.
    """
    global MAX_CHILDREN, _slots, _pool
    MAX_CHILDREN = max(1, int(n))
    _slots = threading.BoundedSemaphore(MAX_CHILDREN)
    old, _pool = _pool, ThreadPoolExecutor(max_workers=MAX_CHILDREN, thread_name_prefix="pdf")
    old.shutdown(wait=False)


class PdfExtractError(ValueError):
    """The PDF could not be read. ``str(err)`` is safe to show to the user."""

    def __init__(self, message: str, name: str = "") -> None:
        super().__init__(message)
        self.name = name


class PdfExtractTimeout(PdfExtractError):
    """The child ran past its wall-clock or CPU limit and was killed."""


class PdfExtractBusy(PdfExtractError):
    """Every extraction slot is in use; try again shortly."""


class PdfExtractTooLarge(PdfExtractError):
    """The PDF's streams inflate past the 32 MB cap (likely a decompression bomb)."""


def _label(name: str) -> str:
    return f"'{name}'" if name else "this PDF"


SPLIT_HINT = "Try a smaller file, or split it into parts."


def _too_complex(name: str) -> str:
    return f"Could not read {_label(name)}: it is too large or complex to process. {SPLIT_HINT}"


def _busy(name: str) -> PdfExtractBusy:
    log.warning("pdf extract refused, all %d slots busy: %s", MAX_CHILDREN, name or "-")
    return PdfExtractBusy(
        f"Could not read {_label(name)}: the bot is busy processing other files, "
        "please try again in a moment.",
        name,
    )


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

    At most ``MAX_CHILDREN`` children run at once; past that, after waiting up to
    ``BUSY_WAIT`` s, raises :class:`PdfExtractBusy`. Also raises
    :class:`PdfExtractTimeout`, :class:`PdfExtractTooLarge` or :class:`PdfExtractError`.
    Blocking: from async code use :func:`extract_pdf_text_async`.
    """
    slots = _slots
    if not slots.acquire(timeout=BUSY_WAIT):
        raise _busy(name)
    try:
        return _run(data, timeout=timeout, max_text=max_text, memory=memory, name=name)
    finally:
        slots.release()


def _run(
    data: bytes,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_text: int = MAX_TEXT,
    memory: int = DEFAULT_MEMORY,
    name: str = "",
) -> str:
    """One child, no slot handling (callers hold a slot)."""
    cpu = max(1, math.ceil(timeout))
    cmd = [sys.executable, "-E", "-s", "-m", WORKER, str(max_text), str(cpu)]
    proc = subprocess.Popen(  # noqa: S603 — fixed argv, our own interpreter and module
        [*cmd, str(memory)],
        cwd=_ROOT,
        env=dict(CHILD_ENV),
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
        raise PdfExtractTimeout(_too_complex(name), name) from None
    except BaseException:
        proc.kill()
        proc.communicate()
        raise
    code = proc.returncode
    if code == 0:
        return out.decode("utf-8", errors="replace")[:max_text]
    if code == EXIT_TOO_LARGE:
        log.warning("pdf refused (inflates past cap): %s", name or "-")
        raise PdfExtractTooLarge(
            f"Could not read {_label(name)}: it is too large to process. {SPLIT_HINT}", name
        )
    if code < 0 or code == EXIT_MEMORY:  # killed by a signal (SIGXCPU, SIGKILL) or OOM
        log.warning("pdf extract hit a resource limit (exit %s): %s", code, name or "-")
        raise PdfExtractTimeout(_too_complex(name), name)
    log.warning("pdf extract failed (exit %s): %s", code, name or "-")
    raise PdfExtractError(
        f"Could not read {_label(name)}: the file looks damaged or isn't a standard PDF. "
        "Try saving or exporting it as a PDF again and re-upload it.",
        name,
    )


async def extract_pdf_text_async(
    data: bytes,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_text: int = MAX_TEXT,
    memory: int = DEFAULT_MEMORY,
    name: str = "",
) -> str:
    """:func:`extract_pdf_text` on a dedicated small thread pool (one thread per slot),
    so the event loop keeps running and the shared default pool is never used."""
    slots, pool = _slots, _pool
    deadline = time.monotonic() + BUSY_WAIT
    while not slots.acquire(blocking=False):
        if time.monotonic() >= deadline:
            raise _busy(name)
        await asyncio.sleep(0.02)
    try:
        fut = pool.submit(_run, data, timeout=timeout, max_text=max_text, memory=memory, name=name)
    except BaseException:
        slots.release()
        raise
    # The slot is freed when the child is done, not when this coroutine ends: a
    # cancelled caller must not free a slot while its child is still running.
    fut.add_done_callback(lambda _f: slots.release())
    return await asyncio.wrap_future(fut)
