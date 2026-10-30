"""Per-provider model lists from each provider's free list-models endpoint.

Listing never runs a model and costs nothing: OpenRouter ``/models`` (public, no key),
OpenAI ``/v1/models``, Anthropic ``/v1/models`` (works with zero credit) and xAI
``/v1/models``. On any failure, or with no key, the short curated list is returned with
a plain-words reason; the user can always type any model id. The key is never logged,
returned or put in a message; the cache is keyed by a SHA-256 of it.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from typing import Any

from core.llm.check import classify
from core.llm.providers import label, suggestions

MODELS_URLS: dict[str, str] = {
    "openrouter": "https://openrouter.ai/api/v1/models",
    "openai": "https://api.openai.com/v1/models",
    "anthropic": "https://api.anthropic.com/v1/models?limit=1000",
    "xai": "https://api.x.ai/v1/models",
}
KEYLESS = frozenset({"openrouter"})
TIMEOUT_S = 10
CACHE_TTL_S = 10 * 60
_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}


def _headers(peer: str, api_key: str) -> dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "gvs-core-bot"}
    if not api_key:
        return headers
    if peer == "anthropic":
        headers.update({"x-api-key": api_key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def fetch_ids(peer: str, api_key: str = "") -> list[str]:
    """Raw ids from the provider's list endpoint. Raises on any HTTP or parse error."""
    url = MODELS_URLS[peer]
    request = urllib.request.Request(url, headers=_headers(peer, api_key), method="GET")  # noqa: S310
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as resp:  # noqa: S310
        data = json.load(resp)
    ids = sorted(
        {str(m["id"]) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")}
    )
    if not ids:
        raise ValueError("empty model list")
    return ids


def _why(err: BaseException, who: str) -> str:
    kind, code = classify(err)
    if kind == "auth":
        return f"{who} did not accept the key (HTTP {code})"
    if kind == "network":
        return f"could not reach {who}"
    if code:
        return f"{who} returned HTTP {code}"
    return f"{who} sent no usable list"


def list_models(peer: str, api_key: str = "") -> dict[str, Any]:
    """``{provider, models, source, message}``. ``source`` is ``provider`` or ``fallback``."""
    who = label(peer)
    curated = suggestions(peer)
    if peer not in MODELS_URLS:
        return {"provider": peer, "models": curated, "source": "fallback", "message": ""}
    key = "" if peer in KEYLESS else api_key.strip()
    if peer not in KEYLESS and not key:
        msg = f"Add your {who} key to load its full model list. Showing suggestions."
        return {"provider": peer, "models": curated, "source": "fallback", "message": msg}
    slot = (peer, hashlib.sha256(key.encode()).hexdigest())
    hit = _cache.get(slot)
    if hit and time.time() - hit[0] < CACHE_TTL_S:
        ids = hit[1]
    else:
        try:
            ids = fetch_ids(peer, key)
        except Exception as err:  # degrade to suggestions + typed id
            msg = f"Could not load the list ({_why(err, who)}). Pick a suggestion or type an id."
            return {"provider": peer, "models": curated, "source": "fallback", "message": msg}
        _cache[slot] = (time.time(), ids)
    msg = f"Loaded {len(ids)} models from {who}. Pick one or type any id."
    return {"provider": peer, "models": ids, "source": "provider", "message": msg}


def clear_cache() -> None:
    _cache.clear()
