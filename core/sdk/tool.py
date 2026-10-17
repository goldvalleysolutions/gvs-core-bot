"""Tool contract: ``@tool("name")`` on a function in ``/box/tools/*.py``.

Packaged tools may also register through the ``gvs_box_base.tools`` entry-point group.
Only names listed in ``tools_allowed`` are offered to the LLM.
"""

from core.tools.registry import ENTRY_POINT_GROUP, tool

__all__ = ["ENTRY_POINT_GROUP", "tool"]
