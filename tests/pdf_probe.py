"""Test-only stand-in for ``core.pdf.worker`` (run as a real child process).

stdin ``ENV``: print the child's environment variable names. ``SLEEP``: sleep a
little, then print ``ok``. ``FAIL``: exit like an unparseable PDF.
Used by tests/test_pdf_extract.py via ``runner.WORKER``.
"""

from __future__ import annotations

import os
import sys
import time

if __name__ == "__main__":
    cmd = sys.stdin.buffer.read()
    if cmd == b"ENV":
        sys.stdout.write("\n".join(sorted(os.environ)))
    elif cmd == b"FAIL":
        sys.exit(5)  # the worker's "could not parse" exit code
    elif cmd == b"SLEEP":
        time.sleep(0.4)
        sys.stdout.write("ok")
