"""Chat and admin HTML, GVS theme, fixed footer."""

from core.ui.html import mask_secret, page, reference_panel
from core.ui.theme import DEFAULT_THEME, FOOTER_TEXT, GVS_HOME, load_theme, theme_css

__all__ = [
    "DEFAULT_THEME",
    "FOOTER_TEXT",
    "GVS_HOME",
    "load_theme",
    "mask_secret",
    "page",
    "reference_panel",
    "theme_css",
]
