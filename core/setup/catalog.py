"""Friendly model and mail labels. Internal ids stay stub / openai_compat / SMTP_*.

Social login (Google and the like) is planned later. Setup username stays ``admin``.
Do not add OAuth in this module.
"""

from __future__ import annotations

import json

from core.llm.anthropic import CURATED_MODELS as ANTHROPIC_MODELS
from core.llm.openai_compat import CURATED_MODELS as COMPAT_MODELS
from core.ui.html import esc, labeled, select_field

# Username is fixed to admin until social login ships. Do not implement OAuth here.
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_SMTP_PORT = "587"

PROVIDERS: tuple[tuple[str, str], ...] = (
    ("stub", "Built-in (no account needed)"),
    ("openai_compat", "Chat service (OpenAI, OpenRouter, or xAI)"),
    ("anthropic", "Claude"),
)
PRESETS: tuple[tuple[str, str], ...] = (
    ("openrouter", "OpenRouter"),
    ("openai", "OpenAI"),
    ("xai", "xAI"),
)
SMTP_FIELDS: tuple[tuple[str, str, str, str], ...] = (
    ("SMTP_HOST", "Mail server", "smtp.example.com", "Host name from your mail provider."),
    ("SMTP_PORT", "Port", DEFAULT_SMTP_PORT, "587 is the usual submission port."),
    ("SMTP_USER", "Sign-in name", "", "Often the same as the from address."),
    ("SMTP_PASSWORD", "Sign-in password", "", "Leave blank to keep the current password."),
    ("SMTP_FROM", "From address", "you@example.com", "Shown as the sender."),
)


def models_for(provider: str, preset: str = "openrouter") -> list[tuple[str, str]]:
    if provider == "stub":
        return [("stub", "Built-in demo")]
    if provider == "anthropic":
        return [(name, name) for name in ANTHROPIC_MODELS]
    names = COMPAT_MODELS.get(preset, COMPAT_MODELS["openrouter"])
    return [(name, name) for name in names]


def catalog_payload() -> dict[str, dict[str, list[list[str]]]]:
    compat = {preset: [[n, n] for n in names] for preset, names in COMPAT_MODELS.items()}
    return {
        "stub": {"": [["stub", "Built-in demo"]]},
        "openai_compat": compat,
        "anthropic": {"": [[n, n] for n in ANTHROPIC_MODELS]},
    }


def catalog_json() -> str:
    return json.dumps(catalog_payload(), separators=(",", ":"))


def _with_current(options: list[tuple[str, str]], current: str) -> list[tuple[str, str]]:
    if current and current not in {value for value, _label in options}:
        return [*options, (current, current)]
    return options


def _datalist(options: list[tuple[str, str]]) -> str:
    items = "".join(f"<option value='{esc(value)}'>" for value, _label in options)
    return f"<datalist id=model-options>{items}</datalist>"


def model_fields(
    provider: str = "stub",
    preset: str = "openrouter",
    model: str = "stub",
    spend_cap: str = "25",
) -> str:
    """Provider, preset, a typed model id (datalist of suggestions), key and spend cap.

    The model is free text so any id the provider supports works; the curated lists in
    ``core/llm/*`` are only suggestions. OpenRouter can also load its public model list.
    """
    options = _with_current(models_for(provider, preset), model)
    hide_preset = " hidden" if provider != "openai_compat" else ""
    hide_key = " hidden" if provider == "stub" else ""
    hide_load = " hidden" if not (provider == "openai_compat" and preset == "openrouter") else ""
    return (
        f"<script type=application/json id=model-catalog>{catalog_json()}</script>"
        + select_field("provider", "Who should answer?", PROVIDERS, provider)
        + f"<div id=preset-wrap{hide_preset}>"
        + select_field("preset", "Which chat service?", PRESETS, preset)
        + "</div>"
        + "<p><label for=model>Which model?</label>"
        + "<span class=model-row>"
        + f"<input id=model name=model type=text list=model-options value='{esc(model)}' "
        + "autocomplete=off spellcheck=false placeholder='e.g. openai/gpt-4o-mini'>"
        + f"<button type=button id=load-models class=secondary{hide_load}>Load models</button>"
        + "</span>"
        + _datalist(options)
        + "<small class=hint id=model-hint>Pick a suggestion or type any model id your "
        + "service supports.</small></p>"
        + f"<div id=api-key-wrap{hide_key}>"
        + labeled(
            "api_key",
            "Account key",
            kind="password",
            extra="autocomplete=off",
            hint="Leave blank to keep the key already saved. Stored encrypted.",
        )
        + "</div>"
        + labeled("spend_cap", "Monthly spending limit (USD)", value=spend_cap)
    )


def smtp_fields(values: dict[str, str] | None = None) -> str:
    values = values or {}
    bits: list[str] = []
    for name, label, placeholder, hint in SMTP_FIELDS:
        if name == "SMTP_PASSWORD":
            bits.append(labeled(name, label, kind="password", placeholder=placeholder, hint=hint))
            continue
        default = DEFAULT_SMTP_PORT if name == "SMTP_PORT" else ""
        bits.append(
            labeled(
                name,
                label,
                value=values.get(name) or default,
                placeholder=placeholder,
                hint=hint,
            )
        )
    return "".join(bits)
