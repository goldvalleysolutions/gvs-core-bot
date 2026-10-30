"""Tool registry, allowlist and core built-ins (clock, notes, email.send).

email.send is only in a bot's tool list when the bot declares email.
"""

from core.tools import builtins as _builtins  # noqa: F401 — register built-ins
from core.tools.registry import (
    BUILTIN_TOOLS,
    Blocked,
    ToolSpec,
    call,
    get_spec,
    registered,
    schemas_for,
    tool,
)

__all__ = [
    "BUILTIN_TOOLS",
    "Blocked",
    "ToolSpec",
    "call",
    "get_spec",
    "registered",
    "schemas_for",
    "tool",
]
