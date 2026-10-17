"""gvs-root CLI signs a box-bound token (CI test key)."""

from __future__ import annotations

from tests.conftest import TEST_KEY


def test_gvs_root_cli(capsys: object) -> None:
    import runpy
    from pathlib import Path

    ns = runpy.run_path(str(Path(__file__).resolve().parents[1] / "cli" / "gvs-root"))
    code = ns["main"](
        ["login", "http://127.0.0.1:8080", "--box-id", "box-1", "--key", str(TEST_KEY)]
    )
    assert code == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "/gvs/login?token=" in out
