"""Load ``/bot``: validate the pin, register tools, services, jobs, wizard steps, panels."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import yaml

from core.config import ManifestError, load_manifest
from core.jobs import as_jobs
from core.sdk.service import mount_path
from core.tools.registry import registered

LOAD_ORDER: tuple[str, ...] = ("tools", "services", "connectors", "wizard", "admin_panels")


def _load_py(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"bot_{path.stem}_{id(path)}", path)
    if spec is None or spec.loader is None:
        raise ManifestError(path, [f"cannot load {path}"])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_bot(bot_dir: Path, core_version: str) -> dict[str, Any]:
    """Validate ``bot.yaml``, import ``/bot/tools/*.py``, collect extra routers."""
    manifest = load_manifest(bot_dir, core_version=core_version)
    tools_dir = bot_dir / manifest["tools"]
    for path in sorted(tools_dir.glob("*.py")):
        _load_py(path)
    missing = [n for n in manifest["tools_allowed"] if n not in registered()]
    if missing:
        raise ManifestError(
            bot_dir / "bot.yaml",
            [f"tools_allowed name {n!r} is not registered" for n in missing],
        )
    routers = []
    jobs = []
    services = manifest.get("services")
    if services:
        for path in sorted((bot_dir / services).glob("*.py")):
            module = _load_py(path)
            if getattr(module, "router", None) is not None:
                routers.append((mount_path(manifest["slug"]), module.router))
            try:
                jobs.extend(as_jobs(getattr(module, "jobs", None) or []))
            except (TypeError, ValueError, AttributeError) as exc:
                raise ManifestError(path, [f"jobs: {exc}"]) from exc
    wizard = []
    for step in manifest.get("wizard") or []:
        path = bot_dir / "wizard" / f"{step}.yaml"
        if path.is_file():
            wizard.append({"name": step, **(yaml.safe_load(path.read_text()) or {})})
        else:
            wizard.append({"name": step, "title": step})
    panels = []
    for rel in manifest.get("admin_panels") or []:
        path = bot_dir / rel
        if path.is_file():
            panels.append(yaml.safe_load(path.read_text()) or {})
    names = [j.name for j in jobs]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ManifestError(bot_dir / manifest["services"], [f"duplicate job {n!r}" for n in dupes])
    return {
        "manifest": manifest,
        "routers": routers,
        "jobs": jobs,
        "wizard": wizard,
        "panels": panels,
    }
