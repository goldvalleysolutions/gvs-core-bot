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


def test_model_label_direct() -> None:
    from core.llm.retiring import model_label

    assert model_label("claude-sonnet-4-5") == "claude-sonnet-4-5 (retires 2026-11-30)"
    assert model_label("claude-sonnet-5-5") == "claude-sonnet-5-5"
    assert model_label("") == ""


def test_retiring_hint_rendering() -> None:
    from core.setup.catalog import retiring_hint_html

    on = retiring_hint_html("claude-sonnet-4-5")
    assert "id=model-retiring-hint" in on and "aria-live=polite" in on
    assert "This model retires on 2026-11-30. Consider claude-sonnet-5-5." in on
    assert " hidden" not in on
    off = retiring_hint_html("claude-sonnet-5-5")
    assert "id=model-retiring-hint" in off and " hidden>" in off and "retires" not in off


def test_model_fields_renders_hint_for_stored_retiring_model() -> None:
    from core.setup.catalog import model_fields

    html = model_fields("anthropic", model="claude-sonnet-4-5")
    assert "This model retires on 2026-11-30." in html
    assert "id=model-retiring-hint aria-live=polite hidden" in model_fields(
        "anthropic", model="claude-sonnet-5-5"
    )
