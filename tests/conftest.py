"""Shared fixtures."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.app import create_app
from core.config import Settings

REPO = Path(__file__).resolve().parents[1]
HELLO = REPO / "boxes" / "hello"
TEST_KEY = REPO / "tests" / "fixtures" / "gvs_test_ed25519"


@pytest.fixture
def hello_copy(tmp_path: Path) -> Path:
    """A writable copy of Hello in a Box, for tests that break its manifest."""
    dest = tmp_path / "hello"
    shutil.copytree(HELLO, dest)
    return dest


def make_settings(box_dir: Path, tmp_path: Path) -> Settings:
    return Settings(version="0.1.0", image_tag="test:1", box_dir=box_dir, data_dir=tmp_path)


def app_client(box_dir: Path, data_dir: Path, follow: bool = False) -> TestClient:
    return TestClient(create_app(make_settings(box_dir, data_dir)), follow_redirects=follow)


def complete_setup(
    client: TestClient,
    email: str = "admin@example.com",
    smtp: dict[str, str] | None = None,
) -> None:
    client.post(
        "/setup",
        data={"step": "box_admin", "username": "admin", "password": "secret12", "email": email},
    )
    client.post(
        "/setup",
        data={"step": "model", "provider": "stub", "model": "stub", "spend_cap": "25"},
    )
    payload = {"step": "connectors"}
    if smtp:
        payload.update(smtp)
    client.post("/setup", data=payload)
    client.post("/setup", data={"step": "self_test"})
