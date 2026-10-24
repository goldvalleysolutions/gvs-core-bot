#!/usr/bin/env python3
"""Prove a generated role image serves a green first-boot /setup (stub only).

Usage:
  python scripts/scaffold_setup.py --image scaffold-smoke-in-a-box:local
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import httpx2  # noqa: E402

from tests.mcp_helpers import complete_setup_http  # noqa: E402


def wait_health(url: str, timeout: int) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = httpx2.get(f"{url}/health", timeout=2.0)
            if resp.status_code == 200:
                return
        except httpx2.HTTPError:
            time.sleep(0.5)
    raise SystemExit(f"FAIL /health not 200 within {timeout}s")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="scaffold-smoke-in-a-box:local")
    parser.add_argument("--port", type=int, default=18083)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--name", default="")
    args = parser.parse_args()
    name = args.name or f"scaffold-setup-{os.getpid()}"
    vol = f"{name}-data"
    base = f"http://127.0.0.1:{args.port}"

    def run(cmd: list[str]) -> None:
        subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    run(["docker", "rm", "-f", name])
    run(["docker", "volume", "rm", vol])
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "-p",
            f"127.0.0.1:{args.port}:8080",
            "-v",
            f"{vol}:/data",
            args.image,
        ],
        check=True,
    )
    try:
        wait_health(base, args.timeout)
        setup = httpx2.get(f"{base}/setup", follow_redirects=True, timeout=10.0)
        if setup.status_code != 200:
            raise SystemExit(f"FAIL /setup status {setup.status_code}")
        if "Set up" not in setup.text or "in a Box" not in setup.text:
            raise SystemExit("FAIL /setup is missing the box title")
        if "Powered by Gold Valley Solutions" not in setup.text:
            raise SystemExit("FAIL /setup is missing the GVS footer")
        print("OK /setup 200 on a fresh volume")
        client = complete_setup_http(base)
        health = client.get("/health")
        health.raise_for_status()
        if health.json().get("setup_complete") is not True:
            raise SystemExit(f"FAIL setup not complete: {health.text}")
        after = client.get("/setup", follow_redirects=False)
        if after.status_code not in {303, 302}:
            raise SystemExit(
                f"FAIL /setup after self-test should redirect, got {after.status_code}"
            )
        print("OK /setup self-test green; setup_complete=true")
    finally:
        run(["docker", "rm", "-f", name])
        run(["docker", "volume", "rm", vol])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
