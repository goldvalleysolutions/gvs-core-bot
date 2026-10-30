"""Friendly model and mail labels. Internal ids stay stub / openai_compat / SMTP_*.

Social login (Google and the like) is planned later. Setup username stays ``admin``.
Do not add OAuth in this module.
"""

from __future__ import annotations

import json

from core.llm.providers import PEER_IDS, PEERS, normalize, suggestions
from core.ui.html import esc, labeled, select_field

# Username is fixed to admin until social login ships. Do not implement OAuth here.
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_SMTP_PORT = "587"

PROVIDERS = PEERS  # peers: OpenRouter, OpenAI, Anthropic (Claude), xAI (Grok), stub
SMTP_FIELDS: tuple[tuple[str, str, str, str], ...] = (
    ("SMTP_HOST", "Mail server", "smtp.example.com", "Host name from your mail provider."),
    ("SMTP_PORT", "Port", DEFAULT_SMTP_PORT, "587 is the usual submission port."),
    ("SMTP_USER", "Sign-in name", "", "Often the same as the from address."),
    ("SMTP_PASSWORD", "Sign-in password", "", "Leave blank to keep the current password."),
    ("SMTP_FROM", "From address", "you@example.com", "Shown as the sender."),
)


def models_for(provider: str, preset: str = "") -> list[tuple[str, str]]:
    """Suggested model ids for a provider (old ``openai_compat`` + preset still works)."""
    return [(name, name) for name in suggestions(normalize(provider, preset))]


def catalog_payload() -> dict[str, list[str]]:
    return {peer: suggestions(peer) for peer in PEER_IDS}


def catalog_json() -> str:
    return json.dumps(catalog_payload(), separators=(",", ":"))


def _datalist(names: list[str], current: str) -> str:
    if current and current not in names:
        names = [*names, current]
    items = "".join(f"<option value='{esc(name)}'>" for name in names)
    return f"<datalist id=model-options>{items}</datalist>"


def model_fields(
    provider: str = "openrouter",
    preset: str = "",
    model: str = "",
    spend_cap: str = "25",
    *,
    key_saved: bool = False,
    key_value: str = "",
    token: str = "",
) -> str:
    """Select model provider (peers), Select model (typed id + suggestions), key, cap.

    ``key_value`` is only set when the same no-JS form posts back after Test model, so
    the key the user typed is not lost; it is never logged and never put anywhere else.
    A saved key is never rendered: the field shows a placeholder instead.
    """
    peer = normalize(provider, preset)
    if not model:
        model = suggestions(peer)[0]
    hide_key = " hidden" if peer == "stub" else ""
    hide_load = " hidden" if peer != "openrouter" else ""
    placeholder = "Saved key kept (type a new one to replace it)" if key_saved else ""
    key_hint = (
        "A key is saved and hidden. Leave blank to keep it. Stored encrypted."
        if key_saved
        else "Stored encrypted. Never shown again after saving."
    )
    return (
        f"<script type=application/json id=model-catalog>{catalog_json()}</script>"
        + select_field("provider", "Select model provider", PEERS, peer)
        + "<p><label for=model>Select model</label>"
        + "<span class=model-row>"
        + f"<input id=model name=model type=text list=model-options value='{esc(model)}' "
        + "autocomplete=off spellcheck=false placeholder='e.g. openai/gpt-4o-mini'>"
        + f"<button type=button id=load-models class=secondary{hide_load}>Load models</button>"
        + "</span>"
        + _datalist(suggestions(peer), model)
        + "<small class=hint id=model-hint>Pick a suggestion or type any model id your "
        + "provider supports.</small></p>"
        + f"<div id=api-key-wrap{hide_key}>"
        + labeled(
            "api_key",
            "API key",
            kind="password",
            value=key_value or None,
            placeholder=placeholder,
            extra="autocomplete=off spellcheck=false",
            hint=key_hint,
            toggle_label="key",
        )
        + "</div>"
        + f"<input type=hidden name=model_token id=model_token value='{esc(token)}'>"
        + labeled("spend_cap", "Monthly spending limit (USD)", value=spend_cap)
    )


def model_buttons(save_label: str, *, enabled: bool, test_url: str, saved_ok: bool = False) -> str:
    """Test model + Save side by side. Save stays disabled until a test passes."""
    disabled = "" if enabled else " disabled aria-disabled=true"
    return (
        f"<div class=btn-row data-model-gate data-test-url='{esc(test_url)}'"
        f"{' data-saved-ok' if saved_ok else ''}>"
        "<button type=submit name=action value=test class=secondary id=test-model>"
        "Test model</button>"
        f"<button type=submit id=save-model{disabled}>{esc(save_label)}</button></div>"
        # Status sits below the buttons so a message appearing on blur never moves them
        # between mousedown and click (found in the live pass).
        "<p id=model-status class=model-status role=status aria-live=polite></p>"
        "<p class='hint gate-hint' id=gate-hint>Save unlocks after the model answers a test. "
        "The test model (stub) needs no test.</p>"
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
