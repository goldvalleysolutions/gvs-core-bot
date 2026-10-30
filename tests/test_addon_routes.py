"""Bot add-on routes (``/r/<slug>/``) are default-deny: bot admin only unless ``@public``."""

from __future__ import annotations

from pathlib import Path

from core.sdk import public
from core.sdk.service import is_public
from tests.conftest import admin_login, app_client, complete_setup

SERVICE = """
from fastapi import APIRouter
from core.sdk import public

router = APIRouter()


@router.get("/tickets")
def tickets() -> dict:
    return {"items": ["secret ticket"]}


@router.post("/hook")
@public
def hook() -> dict:
    return {"ok": True}
"""


def _bot(sample_copy: Path) -> Path:
    (sample_copy / "services").mkdir()
    (sample_copy / "services" / "desk.py").write_text(SERVICE)
    manifest = sample_copy / "bot.yaml"
    manifest.write_text(manifest.read_text() + "services: services/\n")
    return sample_copy


def test_addon_routes_need_admin_unless_public(tmp_path: Path, sample_copy: Path) -> None:
    client = app_client(_bot(sample_copy), tmp_path / "data")
    complete_setup(client)
    anon = client.get("/r/sample/tickets", headers={"accept": "application/json"})
    assert anon.status_code == 404 and "secret ticket" not in anon.text
    assert client.post("/r/sample/hook").json() == {"ok": True}
    admin_login(client)
    assert client.get("/r/sample/tickets").json() == {"items": ["secret ticket"]}


def test_public_marker() -> None:
    def view() -> None: ...

    assert not is_public(view)
    assert public(view) is view and is_public(view)
