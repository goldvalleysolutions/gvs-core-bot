"""Admin API with two levels: box admin (client) and root (GVS ``root-gvs``).

Permission checks live in the API (one check per route), not only in the UI (PR 2).
Root is GVS-only key-pair login and is invisible to clients.
"""
