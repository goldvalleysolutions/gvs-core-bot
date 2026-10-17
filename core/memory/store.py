"""Placeholder for the one SQLite store (PR 2).

Path: ``/data/box.sqlite3``. Holds settings, encrypted secrets, seeded role and
skill text, memory (short-term, long-term summaries, user facts), chat history
and logs. There is no second database and no Postgres in this design.
"""

from core.config import DEFAULT_DB_NAME

__all__ = ["DEFAULT_DB_NAME"]
