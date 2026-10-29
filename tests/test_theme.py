"""Default GVS glass theme tokens match goldvalleysolutions.com; CSS stays offline."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from starlette.requests import Request

from core.app import create_app
from core.ui.html import not_found, rejected, server_error
from core.ui.theme import DEFAULTS, GVS_HOME, theme_css
from tests.conftest import SAMPLE_BOT, app_client, complete_setup, html_post, make_settings


def test_default_palette_matches_gvs_site() -> None:
    colors = DEFAULTS["colors"]
    assert colors["accent"].upper() == "#EDAA4B"
    assert colors["background"].upper() == "#000000"
    assert colors["text"].upper() == "#FFFFFF"
    assert DEFAULTS["font"] == "Inter"


def test_theme_css_is_offline_and_uses_tokens() -> None:
    css = theme_css("")
    compact = css.replace(" ", "").replace("\n", "")
    assert "--accent:#EDAA4B" in compact
    assert "--bg:#000000" in compact
    assert "--text:#FFFFFF" in compact
    assert "backdrop-filter" in css
    assert "Inter" in css
    assert "@font-face" in css
    assert "font-display: swap" in css
    assert "/static/fonts/InterVariable.woff2" in css
    assert "googleapis" not in css.lower()
    assert "cdn." not in css.lower()
    assert "gstatic" not in css.lower()
    assert ".card" in css
    assert ":focus-visible" in css


def test_static_serves_inter_and_ofl(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    font = client.get("/static/fonts/InterVariable.woff2")
    assert font.status_code == 200
    assert font.content[:4] == b"wOF2"
    assert "font/woff2" in font.headers["content-type"]
    ofl = (Path(__file__).resolve().parents[1] / "core" / "ui" / "fonts" / "OFL.txt").read_text()
    assert "SIL Open Font License" in ofl
    assert client.get("/static/fonts/missing.woff2").status_code == 404


def test_static_serves_gvs_mark(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    mark = client.get("/static/brand/gvs-mark.png")
    assert mark.status_code == 200
    assert mark.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert "image/png" in mark.headers["content-type"]
    assert client.get("/static/brand/missing.png").status_code == 404
    assert "cdn." not in mark.headers.get("content-type", "")


def test_bot_theme_yaml_overrides_accent(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    html_post(client, "/admin/settings", {"theme": "colors: {accent: '#ff00aa'}\n"})
    css = client.get("/static/theme.css").text
    assert "#ff00aa" in css


def _request_for(app: object) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "app": app,
        }
    )


def test_error_pages_use_bot_name_not_status_word(tmp_path: Path) -> None:
    app = create_app(make_settings(SAMPLE_BOT, tmp_path / "data"))
    request = _request_for(app)
    brand = "<a class=brand href=/>Sample Bot</a>"
    for fn, code, heading in (
        (rejected, 403, "Rejected"),
        (not_found, 404, "Not found"),
        (server_error, 500, "Something went wrong"),
    ):
        resp = fn(request)
        assert resp.status_code == code
        body = bytes(resp.body).decode()
        assert brand in body
        assert heading in body
        assert "Powered by Gold Valley Solutions" in body
        assert "/static/theme.css" in body
        assert "gvs-mark.png" in body
        assert GVS_HOME in body
        assert "<a class=brand href=/>Rejected</a>" not in body
        assert "<a class=brand href=/>Not found</a>" not in body


def test_html_404_for_browsers_json_for_api(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html = client.get("/no-such-page", headers={"accept": "text/html"})
    assert html.status_code == 404
    assert "text/html" in html.headers["content-type"]
    assert "Sample Bot" in html.text
    assert "Not found" in html.text
    assert "Powered by Gold Valley Solutions" in html.text
    json_page = client.get("/no-such-page", headers={"accept": "application/json"})
    assert json_page.status_code == 404
    assert json_page.json()["detail"] == "Not Found"
    api = client.get("/api/no-such", headers={"accept": "text/html"})
    assert api.status_code == 404
    assert api.json()["detail"] == "Not Found"


def test_setup_csrf_reject_keeps_bot_brand(tmp_path: Path) -> None:
    settings = make_settings(SAMPLE_BOT, tmp_path / "data")
    client = TestClient(create_app(settings), follow_redirects=False)
    resp = client.post("/setup", data={"csrf": "nope", "step": "bot_admin"})
    assert resp.status_code == 403
    assert "<a class=brand href=/>Sample Bot</a>" in resp.text
    assert "Rejected" in resp.text
    assert "class=gvs-mark" in resp.text
    assert "class=brand" in resp.text


def test_header_and_footer_brand_gvs(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    setup = client.get("/setup")
    assert setup.status_code == 200
    assert "<a class=brand href=/>Sample Bot</a>" in setup.text
    assert "Gold Valley Solutions" in setup.text
    assert "gvs-mark.png" in setup.text
    assert GVS_HOME in setup.text
    assert "class=auth" in setup.text or "class='auth'" in setup.text
    footer = setup.text.split("<footer", 1)[1]
    assert GVS_HOME in footer
    assert "Powered by Gold Valley Solutions" in footer
    complete_setup(client)
    home = client.get("/")
    assert "<a class=brand href=/>Sample Bot</a>" in home.text
    assert "href=/docs>API" not in home.text
    assert "href=/reference" not in home.text.replace("'", "").replace('"', "")


def test_api_nav_stays_in_product_chrome(tmp_path: Path) -> None:
    client = app_client(SAMPLE_BOT, tmp_path / "data")
    complete_setup(client)
    html_post(client, "/admin/login", {"username": "admin", "password": "secret12"})
    admin = client.get("/admin")
    assert "href=/docs>API" not in admin.text
    assert "data-tab=api" in admin.text
    ref = client.get("/reference")
    assert ref.status_code == 200
    assert "<a class=brand href=/>Sample Bot</a>" in ref.text
    assert "Powered by Gold Valley Solutions" in ref.text
    assert "gvs-mark.png" in ref.text
    assert "/static/theme.css" in ref.text
    assert "src=/docs" not in ref.text.replace("'", "").replace('"', "")
    assert "class=api-table" in ref.text
    assert "api-card" not in ref.text
    docs = client.get("/docs")
    assert docs.status_code == 200
