"""Friendly model and mail labels. Internal ids stay stub / openai_compat / SMTP_*.

Social login (Google and the like) is planned later. Setup username stays ``admin``.
Do not add OAuth in this module.
"""

from __future__ import annotations

import json

from core.llm.providers import PEER_IDS, PEERS, normalize, suggestions
from core.llm.providers import label as peer_label
from core.llm.retiring import REPLACEMENTS, RETIRING_MODELS, model_label, retiring_hint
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


def retiring_json() -> str:
    return json.dumps(RETIRING_MODELS, separators=(",", ":"))


def replacements_json() -> str:
    return json.dumps(REPLACEMENTS, separators=(",", ":"))


def retiring_hint_html(model: str) -> str:
    """Hint under the picker: the full retirement date, which a narrow select truncates."""
    text = retiring_hint(model)
    hidden = "" if text else " hidden"
    return f"<small class=hint id=model-retiring-hint aria-live=polite{hidden}>{esc(text)}</small>"


def _datalist(names: list[str], current: str) -> str:
    if current and current not in names:
        names = [*names, current]
    items = "".join(
        f"<option value='{esc(name)}' label='{esc(model_label(name))}'>" for name in names
    )
    return f"<datalist id=model-options>{items}</datalist>"


def _options(names: list[str], current: str) -> str:
    if current and current not in names:
        names = [current, *names]
    return "".join(
        f"<option value='{esc(n)}'{' selected' if n == current else ''}>"
        f"{esc(model_label(n))}</option>"
        for n in names
    )


SAVED_KEY_HINT = "A key is saved. Click the eye to show it; type a new one to replace it."
NEW_KEY_HINT = "Stored encrypted. Never shown again after saving."


def _env_key_hints(env_peers: frozenset[str] | set[str], peer: str) -> str:
    """One hint per provider whose key env var is set (presence only, never the value);
    ``bot.js`` shows the one for the selected provider."""
    return "".join(
        f"<small class=hint data-env-key-hint={esc(p)}{'' if p == peer else ' hidden'}>"
        f"A key for {esc(peer_label(p))} is set on this computer, but setup still needs you to "
        "paste it here.</small>"
        for p in sorted(env_peers)
        if p in PEER_IDS and p != "stub"
    )


def model_fields(
    provider: str = "openrouter",
    preset: str = "",
    model: str = "",
    spend_cap: str = "25",
    *,
    key_saved: bool = False,
    key_value: str = "",
    token: str = "",
    models_url: str = "",
    reveal_url: str = "",
    env_peers: frozenset[str] | set[str] = frozenset(),
    key_for: str = "",
) -> str:
    """Select model provider (peers), Choose a model (live list) or type an id, key, cap.

    ``key_value`` is only set when the same no-JS form posts back after Test model, so
    the key the user typed is not lost; it is never logged and never put anywhere else.
    A saved key is never rendered: the field shows ``******`` until the eye toggle is
    clicked; then ``bot.js`` fetches it from ``reveal_url`` (admin only, never logged).
    ``bot.js`` POSTs the provider to ``models_url`` to get THAT provider's model list.
    """
    peer = normalize(provider, preset)
    if not model:
        model = suggestions(peer)[0]
    hide_key = " hidden" if peer == "stub" else ""
    # The saved-key look (******, hint, reveal) only for the provider it was saved for;
    # bot.js switches it on provider change (data-key-for, data-reveal-base).
    key_for = key_for or (peer if key_saved else "")
    here = bool(key_saved) and key_for == peer
    placeholder = "******" if here else ""
    reveal = ""
    if key_saved and reveal_url:
        reveal = (
            f"data-key-for='{esc(key_for)}' data-reveal-base='{esc(reveal_url)}' "
            f"data-hint-saved='{esc(SAVED_KEY_HINT)}' data-hint-new='{esc(NEW_KEY_HINT)}' "
        )
        if here:
            reveal += f"data-reveal-url='{esc(reveal_url)}?provider={esc(peer)}' "
    key_hint = SAVED_KEY_HINT if here else NEW_KEY_HINT
    return (
        f"<script type=application/json id=model-catalog>{catalog_json()}</script>"
        + f"<script type=application/json id=model-retiring>{retiring_json()}</script>"
        + f"<script type=application/json id=model-replacements>{replacements_json()}</script>"
        + select_field("provider", "Select model provider", PEERS, peer)
        + f"<div class=model-picker data-models-url='{esc(models_url)}'>"
        + "<p><label for=model-pick>Choose a model</label>"
        + "<select id=model-pick aria-describedby=model-hint>"
        + _options(suggestions(peer), model)
        + "</select>"
        + retiring_hint_html(model)
        + "</p>"
        + "<p><label for=model>Model id</label>"
        + f"<input id=model name=model type=text list=model-options value='{esc(model)}' "
        + "autocomplete=off spellcheck=false placeholder='e.g. openai/gpt-4o-mini'>"
        + _datalist(suggestions(peer), model)
        + "<small class=hint id=model-hint role=status aria-live=polite>Suggestions for "
        + "this provider. Its full list loads automatically; you can also type any id."
        + "</small></p></div>"
        + f"<div id=api-key-wrap{hide_key}>"
        + labeled(
            "api_key",
            "API key",
            kind="password",
            value=key_value or None,
            placeholder=placeholder,
            extra=reveal + "autocomplete=off spellcheck=false",
            hint=key_hint,
            toggle_label="key",
        )
        + _env_key_hints(env_peers, peer)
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


PASSWORD_ENTERED = "Entered — re-enter to change."  # noqa: S105 - a hint, not a secret


def smtp_fields(
    values: dict[str, str] | None = None, *, first_setup: bool = False, entered: bool = False
) -> str:
    """SMTP inputs. The password is never written back into the page: after Test
    connection it is kept server-side and the hint says it was entered."""
    values = values or {}
    bits: list[str] = []
    for name, label, placeholder, hint in SMTP_FIELDS:
        if name == "SMTP_PASSWORD":
            if entered:
                hint = PASSWORD_ENTERED
            elif first_setup:
                hint = "An app password from your mail provider."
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
