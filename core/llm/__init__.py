"""LLM adapters behind one small ``LLMAdapter`` interface.

- ``stub`` (default, $0): canned replies; used by CI and the first-run wizard.
- ``openai_compat``: any OpenAI-compatible Chat Completions API, picked by ``base_url``
  presets (OpenRouter, OpenAI, xAI Grok); only the base URL and key change.
- ``anthropic``: native Anthropic Messages API.
- ``spend``: monthly spend cap (default $25, admin may override); at the cap the box
  falls back to ``stub``.

PR 1 is the layout plus a minimal stdlib-only ``openai_compat.chat`` (tested with mocked
HTTP only). No vendor SDKs, and no provider keys anywhere except the box's own ``/data``.
"""

from core.llm.base import LLMAdapter, Message, Reply, Usage, adapter_names, get_adapter

__all__ = ["LLMAdapter", "Message", "Reply", "Usage", "adapter_names", "get_adapter"]
