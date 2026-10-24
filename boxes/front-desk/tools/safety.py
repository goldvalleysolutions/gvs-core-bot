"""Rules-first safety gate for Front Desk in a Box.

Deterministic. Runs before any model. The AI may upgrade a ticket to
EMERGENCY but this classifier never downgrades an emergency or an
unsure leak. Rebuilt from the Resident Front Desk spec (behavior only).
"""

from __future__ import annotations

import json
import re
from typing import Any

from core.sdk import tool
from core.tools.registry import registered

EMERGENCY = "EMERGENCY"
URGENT = "URGENT"
ROUTINE = "ROUTINE"
RANK = {ROUTINE: 0, URGENT: 1, EMERGENCY: 2}

_DANGER = (
    (
        r"\b(gas leak|smell(?:s|ing)?\s+gas|odor of gas|natural gas|propane leak|huele a gas)\b",
        "gas",
    ),
    (r"\b(fire|smoke|flames?|burning smell)\b", "fire/smoke"),
    (r"\b(carbon monoxide|\bco alarm|\bco detector)\b", "carbon monoxide"),
    (r"\b(sparks?|arcing|electrical (?:spark|fire))\b", "electrical sparks"),
    (r"\b(sewage|sewer backup|raw sewage)\b", "sewage backup"),
    (
        r"\b(no heat|no heating|heat is out|furnace (?:is )?out|heat(?:ing)? (?:went|is) out)\b",
        "no heat",
    ),
)

_WATER = re.compile(
    r"\b(water|leak|leaking|leaks|drip|dripping|flood|flooding|pipe)\b",
    re.I,
)
_UNCONTAINED = re.compile(
    r"\b(ceiling|flood(?:ing)?|spreading|coming through|pouring|everywhere|"
    r"uncontained|active leak|basement filling)\b",
    re.I,
)
_CONTAINED = re.compile(
    r"\b(bucket|under the cabinet|contained|dripping into|catching (?:it|the))\b",
    re.I,
)


def classify(text: str) -> dict[str, Any]:
    """Return priority, reason, and whether a warm hand-off is required."""
    blob = (text or "").strip()
    if not blob:
        return {
            "priority": ROUTINE,
            "reason": "empty report",
            "handoff": False,
            "policy": {
                "doc": "maple-court-desk",
                "section": "safety",
                "quote": "Empty text is not an emergency.",
            },
        }
    for pattern, label in _DANGER:
        if re.search(pattern, blob, flags=re.I):
            return {
                "priority": EMERGENCY,
                "reason": label,
                "handoff": True,
                "policy": {
                    "doc": "maple-court-desk",
                    "section": "safety",
                    "quote": "Gas, fire, CO, sparks, sewage, or no heat is an emergency.",
                },
            }
    if _WATER.search(blob):
        contained = bool(_CONTAINED.search(blob))
        uncontained = bool(_UNCONTAINED.search(blob))
        if uncontained or not contained:
            why = "uncontained leak" if uncontained else "water, containment unclear"
            return {
                "priority": EMERGENCY,
                "reason": why,
                "handoff": True,
                "policy": {
                    "doc": "maple-court-desk",
                    "section": "safety",
                    "quote": "If water may not be contained, treat it as an emergency.",
                },
            }
        return {
            "priority": URGENT,
            "reason": "contained drip",
            "handoff": False,
            "policy": {
                "doc": "maple-court-desk",
                "section": "safety",
                "quote": "A contained drip is urgent, same-day, no transfer.",
            },
        }
    return {
        "priority": ROUTINE,
        "reason": "no emergency or leak keywords",
        "handoff": False,
        "policy": {
            "doc": "maple-court-desk",
            "section": "safety",
            "quote": "No danger words; agent triage may still raise priority.",
        },
    }


def merge_priority(safety_priority: str, requested: str | None) -> str:
    """AI may upgrade, never downgrade."""
    want = (requested or "").strip().upper()
    if want not in RANK:
        return safety_priority
    if RANK[want] < RANK[safety_priority]:
        return safety_priority
    return want


def safety_classify(store: Any = None, text: str = "", actor: str = "", **_: Any) -> str:
    return json.dumps(classify(text), sort_keys=True)


if "safety.classify" not in registered():
    tool(
        "safety.classify",
        schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        kind="read",
        expose=["chat", "mcp"],
    )(safety_classify)
