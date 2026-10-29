"""Extension points (core.sdk): tools, services, connectors, wizard steps, admin panels."""

from __future__ import annotations

import json

import pytest

from core.sdk import ENTRY_POINT_GROUP, tool
from core.sdk.admin_panel import LEVELS, render_panels
from core.sdk.connector import MODES, Connector
from core.sdk.service import SERVICES_KEY, mount_path
from core.sdk.wizard import BASE_STEPS
from core.tools import registry
from tests.conftest import REPO

SCHEMA = json.loads((REPO / "schema" / "bot.schema.json").read_text())


def test_tool_decorator_registers_once() -> None:
    @tool("test.echo")
    def echo(text: str) -> str:
        return text

    assert "test.echo" in registry.registered()
    with pytest.raises(ValueError, match="already registered"):
        tool("test.echo")(echo)


def test_tool_entry_point_group() -> None:
    assert ENTRY_POINT_GROUP == "gvs_bot_core.tools"


def test_services_are_optional_and_mounted_per_slug() -> None:
    assert SERVICES_KEY in SCHEMA["properties"] and SERVICES_KEY not in SCHEMA["required"]
    assert mount_path("hello") == "/r/hello/"


def test_connector_modes_match_schema() -> None:
    schema_modes = SCHEMA["properties"]["connectors"]["additionalProperties"]["properties"]
    assert tuple(schema_modes["mode"]["enum"]) == MODES
    assert Connector.mode == "stub"


def test_wizard_base_steps_and_admin_levels() -> None:
    assert BASE_STEPS[0] == "bot_admin" and BASE_STEPS[-1] == "self_test"
    assert LEVELS == ("bot_admin", "root")
    assert "admin_panels" in SCHEMA["properties"]


def test_admin_panel_labels_are_tied_to_inputs() -> None:
    html = render_panels(
        [{"title": "Hours", "fields": [{"name": "hours", "label": "Hours of work"}]}],
        False,
    )
    assert "<label for=panel_hours>Hours of work</label>" in html
    assert "id=panel_hours" in html
    assert "name='panel_hours'" in html
    filled = render_panels(
        [{"title": "Hours", "fields": [{"name": "hours", "label": "Hours of work"}]}],
        False,
        values={"panel_hours": "9-5"},
    )
    assert "value='9-5'" in filled
