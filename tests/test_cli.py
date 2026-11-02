"""gvs-root CLI signs a bot-bound token (CI test key)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import TEST_KEY

CLI = Path(__file__).resolve().parents[1] / "cli" / "gvs-root"


def test_gvs_root_cli(capsys: object) -> None:
    import runpy

    ns = runpy.run_path(str(CLI))
    code = ns["main"](
        ["login", "http://127.0.0.1:8080", "--bot-id", "bot-1", "--key", str(TEST_KEY)]
    )
    assert code == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "/gvs/login?token=" in out


def test_gvs_root_cli_default_key_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: object
) -> None:
    import runpy

    ns = runpy.run_path(str(CLI))
    with pytest.raises(SystemExit) as exc:
        ns["main"](["--help"])
    assert exc.value.code == 0
    help_out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "~/.ssh/gvs_root" in help_out
    assert "gvs_root_ed25519" not in help_out

    home = tmp_path / "home"
    keyfile = home / ".ssh" / "gvs_root"
    keyfile.parent.mkdir(parents=True)
    keyfile.write_bytes(TEST_KEY.read_bytes())
    monkeypatch.setenv("HOME", str(home))
    code = ns["main"](["login", "http://127.0.0.1:8080", "--bot-id", "bot-1"])
    assert code == 0
    assert "/gvs/login?token=" in capsys.readouterr().out  # type: ignore[attr-defined]
