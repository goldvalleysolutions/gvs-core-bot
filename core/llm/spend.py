"""Monthly spend cap (placeholder; PR 2).

Cost is computed from token usage per call. At the cap the box falls back to the
stub provider and logs ``cap_reached``.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MONTHLY_CAP_USD = 10.0


@dataclass
class SpendCap:
    monthly_cap_usd: float = DEFAULT_MONTHLY_CAP_USD
    spent_usd: float = 0.0

    def reached(self) -> bool:
        return self.spent_usd >= self.monthly_cap_usd
