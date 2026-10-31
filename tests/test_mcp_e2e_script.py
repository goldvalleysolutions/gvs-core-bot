"""Pin scripts/mcp_e2e.py to core's MCP approval contract so the Docker CI job can't drift.

The script runs for real against an in-process core (``--base-url``, no Docker), and the
contract it relies on (core/services/actions.py) is asserted directly.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from core.services.actions import approval_required, get_request
from tests.mcp_helpers import serve_bot

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "mcp_e2e.py"
SAMPLE_BOT = REPO / "tests" / "fixtures" / "sample-bot"


def test_approval_required_shape() -> None:
    out = approval_required("a1", "email.send", "Sending email")
    assert out["status"] == "approval_required"
    assert out["approval_id"] == out["id"] == "a1"
    assert {"tool", "summary", "next"} <= set(out)


def test_get_request_missing_and_fields(tmp_path: Path) -> None:
    from core.store import BotStore

    store = BotStore(tmp_path)
    assert get_request(store, "nope") == {"status": "missing"}


def test_script_matches_contract_text() -> None:
    src = SCRIPT.read_text(encoding="utf-8")
    assert "pending_approval" not in src
    assert '"approval_required"' in src and '["approval_id"]' in src
    assert '"get_request"' in src


def test_script_passes_against_local_core(tmp_path: Path) -> None:
    with serve_bot(SAMPLE_BOT, tmp_path / "data") as (_app, base):
        proc = subprocess.run(  # noqa: S603 - fixed argv: this interpreter + repo script
            [sys.executable, str(SCRIPT), "--base-url", base, "--smtp-host", "127.0.0.1"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=REPO,
        )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK write with approval" in proc.stdout
    assert "OK mcp-e2e all 3 modes" in proc.stdout
