"""Default GVS theme tokens match goldvalleysolutions.com; CSS stays offline."""

from __future__ import annotations

from pathlib import Path

from core.ui.theme import DEFAULTS, theme_css
from tests.conftest import HELLO, app_client, complete_setup, html_post


def test_default_palette_matches_gvs_site() -> None:
    colors = DEFAULTS["colors"]
    assert colors["accent"].upper() == "#EDAA4B"
    assert colors["background"].upper() == "#FFFFFF"
    assert colors["text"].upper() == "#0F172A"
    assert DEFAULTS["font"] == "Inter"


def test_theme_css_is_offline_and_uses_tokens() -> None:
    css = theme_css("")
    compact = css.replace(" ", "").replace("\n", "")
    assert "--accent:#EDAA4B" in compact
    assert "--bg:#FFFFFF" in compact
    assert "--text:#0F172A" in compact
    assert "Inter" in css
    assert "googleapis" not in css.lower()
    assert "cdn." not in css.lower()
    assert "gstatic" not in css.lower()
    assert ".card" in css
    assert ":focus-visible" in css


def test_box_theme_yaml_overrides_accent(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    html_post(client, "/admin/settings", {"theme": "colors: {accent: '#ff00aa'}\n"})
    css = client.get("/static/theme.css").text
    assert "#ff00aa" in css
