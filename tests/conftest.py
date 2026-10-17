"""Shared fixtures."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from core.config import Settings

REPO = Path(__file__).resolve().parents[1]
HELLO = REPO / "boxes" / "hello"


@pytest.fixture
def hello_copy(tmp_path: Path) -> Path:
    """A writable copy of Hello in a Box, for tests that break its manifest."""
    dest = tmp_path / "hello"
    shutil.copytree(HELLO, dest)
    return dest


def make_settings(box_dir: Path, tmp_path: Path) -> Settings:
    return Settings(version="0.1.0", image_tag="test:1", box_dir=box_dir, data_dir=tmp_path)
