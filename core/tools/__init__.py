"""Tool registry and allowlist (extension point).

Tools register with ``@tool("name")`` from ``core.tools.registry``: built-ins live in
``core/tools/``, box tools in ``/box/tools/*.py`` (0-3 files), and packaged tools via
the ``gvs_box_base.tools`` Python entry-point group. Only names in ``tools_allowed``
are offered to the LLM, and every call is checked again at run time; anything else is
refused and logged as blocked (PR 2).
"""
