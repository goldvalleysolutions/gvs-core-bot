"""Admin-panel contract for optional role-defined screens.

``/box/admin/<panel>.yaml`` lists fields and ``level: box_admin|root``; listed in
``box.yaml`` under ``admin_panels``. The core Settings page renders them. Built-in
box-admin screens (LLM, SMTP, email allowlist, spend cap, Approvals) are not yaml.
The activity log is GVS-only.
"""

from __future__ import annotations

from typing import Any

from core.ui.html import esc

LEVELS: tuple[str, ...] = ("box_admin", "root")


def render_panels(
    panels: list[dict[str, Any]],
    is_gvs: bool,
    values: dict[str, str] | None = None,
) -> str:
    values = values or {}
    bits: list[str] = []
    for panel in panels:
        level = panel.get("level") or "box_admin"
        if level == "root" and not is_gvs:
            continue
        title = panel.get("title") or panel.get("name") or "Panel"
        bits.append(f"<h2>{esc(title)}</h2>")
        for field in panel.get("fields") or []:
            name = field.get("name") or "field"
            label = field.get("label") or name
            fid = f"panel_{esc(name)}"
            current = values.get(fid) or values.get(name) or ""
            val = f" value='{esc(current)}'" if current else ""
            bits.append(
                f"<p><label for={fid}>{esc(label)}</label><input id={fid} name='{fid}'{val}></p>"
            )
    return "".join(bits)
