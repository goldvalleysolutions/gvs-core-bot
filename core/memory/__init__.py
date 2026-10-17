"""Memory is always on. Three layers, all in the one SQLite DB under ``/data``:

- short-term: recent turns in the current conversation
- long-term: rolling summaries of older conversation
- user facts: durable facts about the person the box is helping

Image ``role.md`` and ``skills/*/SKILL.md`` are seeded into the same DB on first boot.
"""
