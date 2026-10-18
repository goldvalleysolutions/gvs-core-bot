"""Monthly spend cap. Default $25. At the cap the box falls back to stub."""

from __future__ import annotations

from dataclasses import dataclass

from core.config import DEFAULT_MONTHLY_CAP_USD

__all__ = ["DEFAULT_MONTHLY_CAP_USD", "SpendCap"]


@dataclass
class SpendCap:
    monthly_cap_usd: float = DEFAULT_MONTHLY_CAP_USD
    spent_usd: float = 0.0

    def reached(self) -> bool:
        return self.spent_usd >= self.monthly_cap_usd
