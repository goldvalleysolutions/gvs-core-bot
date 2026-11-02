"""Child process: ``python -m core.pdf.worker MAX_TEXT CPU_S MEM_BYTES``.

Reads PDF bytes on stdin, writes UTF-8 text on stdout. Sets RLIMIT_CPU and RLIMIT_AS
on itself before parsing anything. Exit codes: 0 ok, 3 too large (bomb cap),
4 out of memory, 5 any other parse failure. Never prints PDF content to stderr.
"""

from __future__ import annotations

import resource
import sys

EXIT_TOO_LARGE, EXIT_MEMORY, EXIT_FAILED = 3, 4, 5


def limit(cpu_s: int, mem: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
    if mem > 0:
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))


def main(argv: list[str]) -> int:
    max_text, cpu_s, mem = (int(a) for a in argv[:3])
    limit(cpu_s, mem)
    data = sys.stdin.buffer.read()
    from core.pdf.extract import PdfTooLarge, pdf_text

    try:
        text = pdf_text(data, max_text)
    except PdfTooLarge:
        return EXIT_TOO_LARGE
    except MemoryError:
        return EXIT_MEMORY
    except Exception:  # a malformed PDF must refuse, not crash the bot
        return EXIT_FAILED
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
