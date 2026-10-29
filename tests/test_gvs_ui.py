"""Box chrome matches docs/gvs-ui-style-guide.md (live goldvalleysolutions.com)."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import HELLO, app_client, complete_setup, html_post


def _css(client) -> str:  # type: ignore[no-untyped-def]
    return client.get("/static/theme.css").text


def _compact(css: str) -> str:
    return css.replace(" ", "").replace("\n", "")


def test_theme_tokens_match_live_site(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    css = _css(client)
    compact = _compact(css)
    assert "--accent:#EDAA4B" in compact
    assert "rgb(237,170,75)" in compact.replace(" ", "") or "rgb(237 170 75)" in css
    assert "Inter" in css
    assert "/static/brand/gvs-bg.jpg" in css
    assert "background-attachment:fixed" in compact or "background-attachment: fixed" in css
    assert "backdrop-filter:blur(12px)" in compact or "backdrop-filter: blur(12px)" in css


def test_controls_use_site_radius_not_pills(tmp_path: Path) -> None:
    css = _css(app_client(HELLO, tmp_path / "data"))
    assert "button, .btn" in css or "button,.btn" in css.replace(" ", "")
    assert "border-radius: 0.5rem" in css
    assert "border-radius: 1rem" in css
    # Pills were the 7fb9547 miss vs the site.
    assert "border-radius: 999px" not in css
    assert "border-radius:999px" not in css.replace(" ", "")


def test_header_is_full_width_bar_not_floating_pill(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    css = _css(client)
    setup = client.get("/setup").text
    assert 'id="navToggle"' in setup or "id=navToggle" in setup
    assert 'aria-controls="mobileMenu"' in setup or "aria-controls=mobileMenu" in setup
    assert "header.site" in css
    assert "position: sticky" in css
    assert "top: 0" in css
    assert "rgba(0, 0, 0, 0.9)" in css or "rgba(0,0,0,.9)" in css.replace(" ", "")
    assert "border-radius: 1.25rem" not in css


def test_footer_is_full_width_black_bar(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    css = _css(client)
    setup = client.get("/setup").text
    footer = setup.split("<footer", 1)[1]
    assert "Powered by Gold Valley Solutions" in footer
    assert "gvs-mark.png" in footer
    compact = _compact(css)
    assert "footer.site{position:fixed" not in compact
    assert "footer.site{border-radius:999px" not in compact
    assert "background:#000" in compact or "background:#000000" in compact


def test_password_has_show_hide_toggle(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    setup = client.get("/setup").text
    assert "data-password-toggle" in setup
    assert 'aria-label="Show password"' in setup or "aria-label='Show password'" in setup
    assert "aria-pressed=false" in setup or 'aria-pressed="false"' in setup
    assert 'type="button"' in setup or "type=button" in setup
    complete_setup(client)
    login = client.get("/admin/login").text
    assert "data-password-toggle" in login
    assert "aria-pressed" in login


def test_api_is_admin_tab_not_top_nav_and_has_no_summary_cards(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    home = client.get("/").text
    assert "href=/reference" not in home.replace("'", "").replace('"', "")
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    admin = client.get("/admin").text
    assert "href=/reference" not in admin.replace("'", "").replace('"', "")
    assert "data-tab=api" in admin
    assert "role=tablist" in admin
    assert "src=/docs" in admin.replace('"', "")
    assert "api-card" not in admin
    assert "api-grid" not in admin
    ref = client.get("/reference")
    assert ref.status_code == 200
    assert "api-card" not in ref.text
    assert "api-grid" not in ref.text
    assert "src=/docs" in ref.text.replace('"', "")
    assert "href=/docs>API" not in home
    assert "href=/docs>API" not in admin


def test_admin_tabs_are_real_tabs_not_page_buttons(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    admin = client.get("/admin").text
    assert "role=tablist" in admin
    for name in ("model", "email", "look", "box", "logs", "api", "approvals", "mcp"):
        assert f"data-tab={name}" in admin
        assert "role=tab" in admin
        assert f"id=panel-{name}" in admin
    js = client.get("/static/box.js").text
    assert "ArrowRight" in js
    assert "ArrowLeft" in js
    assert "Home" in js
    assert "End" in js
    assert "aria-pressed" in js or "password-toggle" in js or "data-password-toggle" in js
    # Header is Chat + Admin, not Settings/Approvals/MCP/API page buttons.
    header = admin.split("</header>", 1)[0]
    assert "href=/admin/approvals" not in header.replace("'", "")
    assert "href=/admin/mcp" not in header.replace("'", "")
    assert "href=/reference" not in header.replace("'", "")


def test_static_serves_background_photo(tmp_path: Path) -> None:
    client = app_client(HELLO, tmp_path / "data")
    bg = client.get("/static/brand/gvs-bg.jpg")
    assert bg.status_code == 200
    assert bg.content[:2] == b"\xff\xd8"
    assert "image/jpeg" in bg.headers["content-type"]
