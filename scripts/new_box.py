#!/usr/bin/env python3
"""Create a ready ``boxes/<slug>/`` Role in a Box layout (queue B1).

Usage:
  python scripts/new_box.py <slug>
  make new-box SLUG=<slug>

The generated tree is a minimal valid role (not a Hello clone): copy-only
Dockerfile with ``ARG CORE_IMAGE``, schema-valid ``box.yaml``, ``role.md``,
one skill, empty ``tools/``, ``demo/scenario.yaml``, and a README filled from
the box README template. A freshly generated box is meant to pass
``make lint-box``, pytest (lane + admin), ``make build BOX=<slug>``, and
``docker run`` → ``/setup`` with no hand edits.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SLUG_MAX = 40
RESERVED = frozenset({"hello"})
TEMPLATES = Path(__file__).resolve().parent / "new_box_templates"


class NewBoxError(ValueError):
    """User-facing generator error (bad slug, existing dest, wrong root)."""


def title_from_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("-")) + " in a Box"


def core_pin(root: Path) -> str:
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    major, minor, *_ = version.split(".")
    return f"{major}.{minor}"


def render(text: str, mapping: dict[str, str]) -> str:
    for key, value in mapping.items():
        text = text.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[A-Z0-9_]+\}\}", text)
    if leftover:
        raise NewBoxError(f"unreplaced template keys: {', '.join(sorted(set(leftover)))}")
    return text


def validate_slug(slug: str) -> None:
    if not slug or not SLUG_RE.fullmatch(slug) or len(slug) > SLUG_MAX:
        raise NewBoxError(
            f"slug {slug!r} must match {SLUG_RE.pattern} and be at most {SLUG_MAX} characters"
        )
    if slug in RESERVED:
        raise NewBoxError(f"refusing to overwrite the {slug} reference role")


def validate_root(root: Path) -> None:
    if not (root / "VERSION").is_file():
        raise NewBoxError(f"{root} is not a gvs-box-base checkout (missing VERSION)")


def create_box(slug: str, *, root: Path, force: bool = False) -> Path:
    """Write ``<root>/boxes/<slug>/`` from the bundled templates. Return that path."""
    validate_slug(slug)
    validate_root(root)
    dest = (root / "boxes" / slug).resolve()
    boxes = (root / "boxes").resolve()
    if dest != boxes / slug:
        raise NewBoxError("refusing to write outside boxes/")
    if dest.exists():
        if not force:
            raise NewBoxError(f"{dest} already exists (pass --force to replace it)")
        shutil.rmtree(dest)
    mapping = {
        "SLUG": slug,
        "NAME": title_from_slug(slug),
        "CORE": core_pin(root),
        "VERSION": "0.1.0",
    }
    dest.mkdir(parents=True)
    for src in sorted(TEMPLATES.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(TEMPLATES)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(src.read_text(encoding="utf-8"), mapping), encoding="utf-8")
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="new-box",
        description="Create boxes/<slug>/ — a ready Role in a Box layout.",
    )
    parser.add_argument("slug", help="box id, e.g. demo → boxes/demo/ and demo-in-a-box")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="gvs-box-base checkout (default: this repo)",
    )
    parser.add_argument("--force", action="store_true", help="replace an existing boxes/<slug>/")
    args = parser.parse_args(argv)
    try:
        dest = create_box(args.slug, root=args.root.resolve(), force=args.force)
    except NewBoxError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    print(f"OK wrote {dest}  ({title_from_slug(args.slug)})")
    print(f"Next: make lint-box BOX={args.slug} && make build BOX={args.slug}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
