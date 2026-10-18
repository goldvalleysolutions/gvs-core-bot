"""Load ``/box``: validate the pin, register tools, services, wizard steps, panels."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import yaml

from core.config import ManifestError, load_manifest
from core.sdk.service import mount_path
from core.tools.registry import registered

LOAD_ORDER: tuple[str, ...] = ("tools", "services", "connectors", "wizard", "admin_panels")


def _load_py(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"box_{path.stem}_{id(path)}", path)
    if spec is None or spec.loader is None:
        raise ManifestError(path, [f"cannot load {path}"])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_box(box_dir: Path, core_version: str) -> dict[str, Any]:
    """Validate ``box.yaml``, import ``/box/tools/*.py``, collect extra routers."""
    manifest = load_manifest(box_dir, core_version=core_version)
    tools_dir = box_dir / manifest["tools"]
    for path in sorted(tools_dir.glob("*.py")):
        _load_py(path)
    missing = [n for n in manifest["tools_allowed"] if n not in registered()]
    if missing:
        raise ManifestError(
            box_dir / "box.yaml",
            [f"tools_allowed name {n!r} is not registered" for n in missing],
        )
    routers = []
    services = manifest.get("services")
    if services:
        for path in sorted((box_dir / services).glob("*.py")):
            module = _load_py(path)
            if getattr(module, "router", None) is not None:
                routers.append((mount_path(manifest["slug"]), module.router))
    wizard = []
    for step in manifest.get("wizard") or []:
        path = box_dir / "wizard" / f"{step}.yaml"
        if path.is_file():
            wizard.append({"name": step, **(yaml.safe_load(path.read_text()) or {})})
        else:
            wizard.append({"name": step, "title": step})
    panels = []
    for rel in manifest.get("admin_panels") or []:
        path = box_dir / rel
        if path.is_file():
            panels.append(yaml.safe_load(path.read_text()) or {})
    return {"manifest": manifest, "routers": routers, "wizard": wizard, "panels": panels}
