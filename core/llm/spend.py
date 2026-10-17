"""Monthly spend cap (placeholder; PR 2).

Default is ``DEFAULT_MONTHLY_CAP_USD`` ($25). A box admin may override it.
At the cap the box falls back to the stub provider and logs ``cap_reached``.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.config import DEFAULT_MONTHLY_CAP_USD


@dataclass
class SpendCap:
    monthly_cap_usd: float = DEFAULT_MONTHLY_CAP_USD
    spent_usd: float = 0.0

    def reached(self) -> bool:
        return self.spent_usd >= self.monthly_cap_usd
