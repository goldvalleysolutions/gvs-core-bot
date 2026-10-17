"""Placeholder for users and sessions (PR 2).

Box-admin accounts are created on first-boot ``/setup``. Root is ``root-gvs``
(GVS-only key-pair login; see ``core.auth.token``). There is no root password.
"""

from core.auth.token import ROOT_USERNAME

BOX_ADMIN_ROLE = "box_admin"
ROOT_ROLE = "root"

__all__ = ["BOX_ADMIN_ROLE", "ROOT_ROLE", "ROOT_USERNAME"]
