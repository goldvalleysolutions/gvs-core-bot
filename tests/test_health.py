"""GET /health (AC-1 support): version, image tag, model and connectors."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.app import create_app
from core.config import load_settings
from tests.conftest import REPO, SAMPLE_BOT, make_settings


def test_health_returns_200_with_sample_bot(tmp_path: Path) -> None:
    client = TestClient(create_app(make_settings(SAMPLE_BOT, tmp_path)))
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.2.0"
    assert body["image_tag"] == "test:1"
    assert body["model"]["provider"] == "stub"
    assert body["model"]["status"] == "ok"
    assert body["connectors"] == {"smtp": {"mode": "stub", "status": "not_configured"}}
    assert body["bot"] == {"slug": "sample", "version": "0.2.0", "core": "0.2"}


def test_health_smtp_not_configured_before_setup(tmp_path: Path) -> None:
    body = TestClient(create_app(make_settings(SAMPLE_BOT, tmp_path))).get("/health").json()
    assert body["setup_complete"] is False
    assert body["connectors"]["smtp"]["status"] == "not_configured"


def test_health_base_image_without_bot(tmp_path: Path) -> None:
    client = TestClient(create_app(make_settings(tmp_path / "no-bot", tmp_path)))
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["bot"] is None


def test_health_lists_connectors(tmp_path: Path) -> None:
    body = TestClient(create_app(make_settings(SAMPLE_BOT, tmp_path))).get("/health").json()
    assert body["connectors"] == {"smtp": {"mode": "stub", "status": "not_configured"}}


def test_health_503_when_manifest_invalid(sample_copy: Path, tmp_path: Path) -> None:
    (sample_copy / "bot.yaml").write_text("name: x\n")
    resp = TestClient(create_app(make_settings(sample_copy, tmp_path))).get("/health")
    assert resp.status_code == 503
    assert resp.json()["status"] == "error"


def test_version_comes_from_version_file() -> None:
    settings = load_settings({"GVS_VERSION_FILE": str(REPO / "VERSION")})
    assert settings.version == (REPO / "VERSION").read_text().strip() == "0.2.0"
    assert settings.image_tag == "dev"


def test_health_503_when_core_pin_not_satisfied(tmp_path: Path) -> None:
    settings = make_settings(SAMPLE_BOT, tmp_path)
    settings = type(settings)(**{**settings.__dict__, "version": "0.3.0"})
    resp = TestClient(create_app(settings)).get("/health")
    assert resp.status_code == 503
    assert "bot pins core '0.2'" in resp.json()["error"]
