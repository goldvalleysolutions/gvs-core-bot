"""Retention settings (Advanced → Data) save, and the bot.db size readout shows."""

from __future__ import annotations

import re

from tests.e2e.helpers import admin_login, table_rows


def test_retention_settings_save_and_db_size(page, ready, project) -> None:
    admin_login(page, ready.url)
    page.check("#advanced")
    page.wait_for_function("() => !document.getElementById('tab-data').hidden")
    page.click("#tab-data")
    assert page.input_value("#retention_visitor_days") == "90"
    assert page.input_value("#retention_admin_days") == "0"
    assert page.input_value("#retention_log_days") == "365"
    assert re.fullmatch(r"\d+(\.\d)? (bytes|KB|MB|GB)", page.inner_text("#db-size"))
    counts = dict((r[0], r[1]) for r in table_rows(page, "#db-counts"))
    assert {"Conversations", "Messages", "Log rows"} <= set(counts)
    page.fill("#retention_visitor_days", "30")
    page.fill("#retention_admin_days", "180")
    page.fill("#retention_log_days", "400")
    page.click("text=Save retention")
    page.wait_for_url("**/admin?tab=data&saved=1")
    assert "Retention saved" in page.inner_text("#panel-data")
    assert page.input_value("#retention_visitor_days") == "30"
    store = ready.store
    assert store.retention_days("retention_admin_days") == 180
    assert store.retention_days("retention_log_days") == 400
