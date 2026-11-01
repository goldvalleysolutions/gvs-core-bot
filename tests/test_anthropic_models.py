"""Exact curated Anthropic list, order and default (Tests lens, PR #37)."""

from __future__ import annotations

from core.llm.anthropic import CURATED_MODELS
from core.llm.providers import suggestions

EXPECTED = [
    "claude-sonnet-5-5",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-haiku-5-5",
    "claude-haiku-4-5",
    "claude-sonnet-4-5",
]


def test_curated_anthropic_models_exact_order_and_default() -> None:
    assert CURATED_MODELS == EXPECTED
    assert suggestions("anthropic") == EXPECTED
    assert suggestions("anthropic")[0] == "claude-sonnet-5-5"
    for retired in ("claude-3-5-haiku-latest", "claude-opus-4-1"):
        assert retired not in CURATED_MODELS
