"""Theme tokens plus the fixed GVS footer (cannot be hidden)."""

from __future__ import annotations

from typing import Any

import yaml

DEFAULT_THEME = "gvs"
FOOTER_TEXT = "Powered by Gold Valley Solutions"
DEFAULTS = {
    "brand_name": "Gold Valley Solutions",
    "colors": {"accent": "#2F6FED", "background": "#0F1115", "text": "#F5F5F5"},
    "font": "Inter",
}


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
    return (
        f"html{{--accent:{c['accent']};--bg:{c['background']};--text:{c['text']};"
        f"font-family:{theme['font']},system-ui,sans-serif;"
        "background:var(--bg);color:var(--text);margin:0}}"
        "body{margin:0;min-height:100vh;display:flex;flex-direction:column}"
        "main{flex:1;padding:1.5rem;max-width:52rem}"
        "a{color:var(--accent)}"
        "button,input,select,textarea{font:inherit}"
        "button{background:var(--accent);color:#fff;border:0;padding:.4rem .8rem}"
        "input,select,textarea{background:#1a1d24;color:var(--text);border:1px solid #333;"
        "padding:.35rem .5rem}"
        f"footer{{margin-top:auto;padding:1rem 1.5rem;border-top:1px solid #333;"
        "font-size:.85rem;opacity:.9}}"
    )
