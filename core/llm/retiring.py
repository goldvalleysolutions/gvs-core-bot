"""Provider-agnostic map of models with an announced retirement date.

Any provider adapter can add entries; the model picker reads this map to show a
warning in the option label while the option value stays the plain model id.
"""

from __future__ import annotations

# model id -> retirement date (ISO). Source: provider deprecation pages.
RETIRING_MODELS: dict[str, str] = {
    # https://platform.claude.com/docs/en/about-claude/model-deprecations
    "claude-sonnet-4-5": "2026-11-30",
    "claude-sonnet-4-5-20250929": "2026-11-30",
}

# model id -> suggested replacement id (optional; no entry means no suggestion).
REPLACEMENTS: dict[str, str] = {
    "claude-sonnet-4-5": "claude-sonnet-5-5",
    "claude-sonnet-4-5-20250929": "claude-sonnet-5-5",
}


def retirement_date(model_id: str) -> str | None:
    return RETIRING_MODELS.get(model_id)


def model_label(model_id: str) -> str:
    """Display label for a model id, e.g. ``claude-sonnet-4-5 (retires 2026-11-30)``."""
    date = retirement_date(model_id)
    return f"{model_id} (retires {date})" if date else model_id


def retiring_hint(model_id: str) -> str:
    """One-line notice for a retiring model, or ``""`` when the model is not retiring."""
    date = retirement_date(model_id)
    if not date:
        return ""
    text = f"This model retires on {date}."
    swap = REPLACEMENTS.get(model_id)
    return f"{text} Consider {swap}." if swap else text
