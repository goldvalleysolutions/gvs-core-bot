"""Theme tokens plus the fixed GVS footer (cannot be hidden)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_THEME = "gvs"
FOOTER_TEXT = "Powered by Gold Valley Solutions"
# Palette from https://www.goldvalleysolutions.com/assets/css/tailwind.css
# (brand gold rgb(237 170 75), body bg-white text-slate-900, font Inter).
DEFAULTS = {
    "brand_name": "Gold Valley Solutions",
    "colors": {"accent": "#EDAA4B", "background": "#FFFFFF", "text": "#0F172A"},
    "font": "Inter",
}
_LAYOUT_CSS = Path(__file__).with_name("gvs.css").read_text(encoding="utf-8")


def load_theme(yaml_text: str) -> dict[str, Any]:
    data = yaml.safe_load(yaml_text) or {}
    if not isinstance(data, dict):
        data = {}
    colors = {**DEFAULTS["colors"], **(data.get("colors") or {})}
    return {
        "brand_name": data.get("brand_name") or DEFAULTS["brand_name"],
        "colors": colors,
        "font": data.get("font") or DEFAULTS["font"],
        "logo": data.get("logo") or "",
    }


def theme_css(yaml_text: str) -> str:
    theme = load_theme(yaml_text)
    c = theme["colors"]
    font = theme["font"]
    root = (
        f":root{{--accent:{c['accent']};--bg:{c['background']};--text:{c['text']};"
        f"--font:{font},ui-sans-serif,system-ui,sans-serif}}"
    )
    return root + _LAYOUT_CSS
