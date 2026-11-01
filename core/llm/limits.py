"""Shared LLM output limit: one default, overridable by ``GVS_LLM_MAX_TOKENS``."""

from __future__ import annotations

import logging

from core.config.loader import llm_max_tokens_env

log = logging.getLogger(__name__)

DEFAULT_MAX_TOKENS = 1024
MAX_TOKENS_CEILING = 8192
ENV_VAR = "GVS_LLM_MAX_TOKENS"


def resolve_max_tokens(value: object = None) -> int:
    """Return a valid max_tokens: explicit value, else env var, else the default.

    Anything that is not an integer in 1..8192 falls back to the default with a warning.
    """
    source = "max_tokens"
    if value is None:
        value = llm_max_tokens_env()
        source = ENV_VAR
        if value is None or str(value).strip() == "":
            return DEFAULT_MAX_TOKENS
    try:
        if isinstance(value, bool):
            raise ValueError
        number = int(str(value).strip())
    except (TypeError, ValueError):
        number = 0
    if 1 <= number <= MAX_TOKENS_CEILING:
        return number
    log.warning(
        "%s must be an integer 1-%d; using default %d",
        source,
        MAX_TOKENS_CEILING,
        DEFAULT_MAX_TOKENS,
    )
    return DEFAULT_MAX_TOKENS
