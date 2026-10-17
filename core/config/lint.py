"""CLI behind ``make lint-box BOX=<slug>``: validate one box manifest and its core pin.

Usage: ``python -m core.config.lint boxes/<slug>``. Exit 0 if valid, 1 with a
list of problems otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path

from core.config.loader import ManifestError, load_manifest, read_version


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m core.config.lint boxes/<slug>", file=sys.stderr)
        return 2
    box_dir = Path(args[0])
    try:
        manifest = load_manifest(box_dir, core_version=read_version())
    except ManifestError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    print(
        f"OK {box_dir / 'box.yaml'}: '{manifest['slug']}' v{manifest['version']} is valid "
        f"(core pin {manifest['core']!r} satisfied by {read_version()})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
