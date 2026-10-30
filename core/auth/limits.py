"""In-process limits: login lockout and the visitor chat rate.

One container runs one process, so a dict is enough; a restart clears it (documented).
"""

from __future__ import annotations

import threading
import time
from collections import deque

LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_S = 15 * 60
DEFAULT_CHAT_PER_MIN = 20  # setting ``chat_rate_per_min``; 0 turns it off


class LoginLimiter:
    """5 failures for one (kind, account, IP) lock that pair for 15 minutes."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES, lock_s: float = LOGIN_LOCK_S):
        self.max_failures = max_failures
        self.lock_s = lock_s
        self._fails: dict[tuple[str, str, str], int] = {}
        self._locked: dict[tuple[str, str, str], float] = {}
        self._mu = threading.Lock()

    def locked_for(self, kind: str, account: str, ip: str, now: float | None = None) -> float:
        """Seconds left on a lock (0 when not locked)."""
        now = time.time() if now is None else now
        with self._mu:
            until = self._locked.get((kind, account.lower(), ip), 0.0)
            if until and until <= now:
                self._locked.pop((kind, account.lower(), ip), None)
                return 0.0
            return max(0.0, until - now)

    def failed(self, kind: str, account: str, ip: str, now: float | None = None) -> bool:
        """Count a failure. True when this failure starts a lock."""
        now = time.time() if now is None else now
        key = (kind, account.lower(), ip)
        with self._mu:
            count = self._fails.get(key, 0) + 1
            if count >= self.max_failures:
                self._fails.pop(key, None)
                self._locked[key] = now + self.lock_s
                return True
            self._fails[key] = count
            return False

    def succeeded(self, kind: str, account: str, ip: str) -> None:
        with self._mu:
            self._fails.pop((kind, account.lower(), ip), None)


class RateLimiter:
    """Sliding one-minute window per key."""

    def __init__(self, window_s: float = 60.0) -> None:
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = {}
        self._mu = threading.Lock()

    def allow(self, key: str, limit: int, now: float | None = None) -> bool:
        if limit <= 0:
            return True
        now = time.time() if now is None else now
        with self._mu:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window_s:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True
