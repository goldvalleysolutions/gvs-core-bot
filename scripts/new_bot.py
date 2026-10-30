#!/usr/bin/env python3
"""Create a whole Gold Valley Bot repo (Dockerfile, bot/, Makefile, manual-only CI).

Usage:
  python scripts/new_bot.py <slug>
  python scripts/new_bot.py <slug> --dest ../gvs-<slug>-bot
  make new-bot SLUG=<slug> DEST=../gvs-<slug>-bot

The generated tree is a minimal valid bot (not a Hello clone): copy-only
Dockerfile with ``ARG CORE_IMAGE``, schema-valid ``bot/bot.yaml``, ``role.md``,
one skill, empty ``tools/``, ``demo/scenario.yaml``, Makefile, and a manual-only
(workflow_dispatch) CI. A freshly
generated repo is meant to pass ``make lint-bot``, pytest (lane + admin),
``make build CORE_IMAGE=bot-core:<X.Y>``, and ``docker run`` → ``/setup``.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SLUG_MAX = 40
TEMPLATES = Path(__file__).resolve().parent / "new_bot_templates"


class NewBotError(ValueError):
    """User-facing generator error (bad slug, existing dest, wrong root)."""


def title_from_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("-")) + " Bot"


def core_pin(root: Path) -> str:
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    major, minor, *_ = version.split(".")
    return f"{major}.{minor}"


def render(text: str, mapping: dict[str, str]) -> str:
    for key, value in mapping.items():
        text = text.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[A-Z0-9_]+\}\}", text)
    if leftover:
        raise NewBotError(f"unreplaced template keys: {', '.join(sorted(set(leftover)))}")
    return text


def validate_slug(slug: str) -> None:
    if not slug or not SLUG_RE.fullmatch(slug) or len(slug) > SLUG_MAX:
        raise NewBotError(
            f"slug {slug!r} must match {SLUG_RE.pattern} and be at most {SLUG_MAX} characters"
        )


def validate_root(root: Path) -> None:
    if not (root / "VERSION").is_file() or not (root / "schema" / "bot.schema.json").is_file():
        raise NewBotError(f"{root} is not a gvs-bot-core checkout (missing VERSION or schema)")


def create_bot(slug: str, *, root: Path, dest: Path | None = None, force: bool = False) -> Path:
    """Write a whole bot repo from the bundled templates. Return that path."""
    validate_slug(slug)
    validate_root(root)
    dest = (dest or (Path.cwd() / f"gvs-{slug}-bot")).resolve()
    if dest.exists():
        if not force:
            raise NewBotError(f"{dest} already exists (pass --force to replace it)")
        shutil.rmtree(dest)
    mapping = {
        "SLUG": slug,
        "NAME": title_from_slug(slug),
        "CORE": core_pin(root),
        "VERSION": "0.1.0",
        "REPO": f"gvs-{slug}-bot",
        "IMAGE": f"{slug}-bot",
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
        prog="new-bot",
        description="Create a whole Gold Valley Bot repo (Dockerfile, bot/, Makefile, manual CI).",
    )
    parser.add_argument("slug", help="bot id, e.g. demo → gvs-demo-bot and demo-bot")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="gvs-bot-core checkout (default: this repo)",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="output directory (default: ./gvs-<slug>-bot)",
    )
    parser.add_argument("--force", action="store_true", help="replace an existing dest")
    args = parser.parse_args(argv)
    try:
        dest = create_bot(args.slug, root=args.root.resolve(), dest=args.dest, force=args.force)
    except NewBotError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    print(f"OK wrote {dest}  ({title_from_slug(args.slug)})")
    pin = core_pin(args.root.resolve())
    print(f"Next: make lint-bot BOT={dest}/bot && make build CORE_IMAGE=bot-core:{pin}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
