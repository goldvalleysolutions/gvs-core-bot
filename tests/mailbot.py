"""A Sample Bot copy that declares an ``imap`` connector and one scheduled job."""

from __future__ import annotations

import shutil
from pathlib import Path

from tests.conftest import SAMPLE_BOT

JOB = """
from core.sdk.jobs import Job

def brief(ctx):
    return None

jobs = [Job("daily_brief", brief, schedule="daily 07:00")]
"""
IMAP = """  imap:
    mode: live
    secrets: [IMAP_HOST, IMAP_PORT, IMAP_SENT]
"""


def mail_bot(tmp_path: Path) -> Path:
    bot = tmp_path / "mail-bot"
    shutil.copytree(SAMPLE_BOT, bot)
    text = (bot / "bot.yaml").read_text().replace("wizard: [hours]", "wizard: []")
    text = text.replace("connectors:\n", "connectors:\n" + IMAP)
    (bot / "bot.yaml").write_text(text + "services: services/\n")
    (bot / "services").mkdir()
    (bot / "services" / "brief.py").write_text(JOB)
    return bot
