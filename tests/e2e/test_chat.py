"""Chat: viewport layout, pinned composer, autoscroll + pause, thinking and steps,
history create / reopen / delete, visitor and admin isolation, mobile sidebar."""

from __future__ import annotations

import time
from typing import Any

import pytest

from core.llm import stub
from tests.e2e.helpers import admin_login, scroll_state, send

UID = "e2e-visitor-0001"


def _visitor(context: Any, server: Any, uid: str = UID) -> None:
    context.add_cookies([{"name": "gvs_uid", "value": uid, "url": server.url}])


def _seed(server: Any, owner: str = UID, turns: int = 30, title: str = "Long talk") -> str:
    store = server.store
    cid = store.create_conversation(owner, title)
    for i in range(turns):
        store.add_message(owner, "user", f"question {i} " + "lorem ipsum " * 8, cid)
        store.add_message(owner, "assistant", f"answer {i} " + "dolor sit amet " * 10, cid)
    return cid


def _open_sidebar(page: Any, project: str) -> None:
    if project == "mobile" and not page.is_visible("#chat-side"):
        page.click(".side-toggle")
        page.wait_for_selector("#chat-side", state="visible")


def _near_bottom(page: Any) -> bool:
    s = scroll_state(page)
    return s["max"] - s["top"] <= 50


def test_layout_fills_viewport_and_composer_is_pinned(page, context, ready, project) -> None:
    _visitor(context, ready)
    cid = _seed(ready)
    page.goto(f"{ready.url}/?c={cid}")
    vh = page.evaluate("innerHeight")
    doc = page.evaluate("document.scrollingElement.scrollHeight")
    assert doc <= vh + 1, "the page itself must not scroll; only the message panel does"
    s = scroll_state(page)
    assert s["max"] > 200, "a long conversation scrolls inside the panel"
    assert _near_bottom(page), "opens at the newest message"
    box = page.locator("#chat-form").bounding_box()
    assert box and box["y"] + box["height"] <= vh + 1 and box["y"] > vh * 0.5
    page.eval_on_selector("#chat-scroll", "e => { e.scrollTop = 0; }")
    box2 = page.locator("#chat-form").bounding_box()
    assert box2 == box, "composer stays put while the transcript scrolls"


def test_autoscroll_follows_then_pauses_with_jump_button(
    page, context, ready, project, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = stub.StubAdapter.chat

    def slow(self: Any, *args: Any, **kwargs: Any) -> Any:
        time.sleep(1.0)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(stub.StubAdapter, "chat", slow)
    _visitor(context, ready)
    cid = _seed(ready)
    page.goto(f"{ready.url}/?c={cid}")
    assert page.is_hidden("#jump-latest")
    page.fill("#text", "CALL hours.today {}")
    page.press("#text", "Enter")
    thinking = page.locator(".chat-log li.msg.thinking")
    thinking.wait_for(state="visible")
    assert page.is_visible(".msg.thinking .dots")
    assert _near_bottom(page), "sending follows the newest message"
    # reader scrolls up while the bot is still working
    page.eval_on_selector("#chat-scroll", "e => { e.scrollTop = 0; }")
    page.wait_for_selector("#jump-latest", state="visible")
    page.wait_for_selector(".msg.thinking .activity li.step")  # steps keep growing
    assert scroll_state(page)["top"] < 5, "autoscroll pauses after the user scrolls up"
    page.wait_for_selector(".chat-log li.msg.bot details.steps")
    assert scroll_state(page)["top"] < 5
    page.click("#jump-latest")
    page.wait_for_selector("#jump-latest", state="hidden")
    assert _near_bottom(page)
    # at the bottom again: the next turn is followed automatically
    monkeypatch.setattr(stub.StubAdapter, "chat", original)
    send(page, "and now?")
    assert _near_bottom(page)


def test_history_new_reopen_delete_with_confirm(page, context, ready, project) -> None:
    _visitor(context, ready)
    page.goto(ready.url + "/")
    send(page, "First topic about parking")
    page.wait_for_url("**/?c=*")
    first = page.url.split("c=")[1]
    _open_sidebar(page, project)
    assert page.locator(".conv-title").first.inner_text() == "First topic about parking"
    page.click("a.new-chat")
    page.wait_for_url("**/?new=1")
    assert page.locator(".chat-log li").count() == 0
    send(page, "Second topic about pets")
    page.wait_for_url("**/?c=*")
    second = page.url.split("c=")[1]
    assert second != first
    page.reload()
    _open_sidebar(page, project)
    titles = page.locator(".conv-title").all_inner_texts()
    assert titles[:2] == ["Second topic about pets", "First topic about parking"]
    # reopen the first one
    page.click(f".conv[data-id='{first}'] a")
    page.wait_for_url(f"**/?c={first}")
    assert "First topic about parking" in page.inner_text("#chat-log")
    assert "pets" not in page.inner_text("#chat-log")
    # delete: Cancel keeps it, Delete removes it
    _open_sidebar(page, project)
    page.click(f".conv[data-id='{second}'] .conv-del")
    dialog = page.locator(f"#del-{second}")
    dialog.wait_for(state="visible")
    assert "Delete this chat?" in dialog.inner_text()
    dialog.locator("text=Cancel").click()
    dialog.wait_for(state="hidden")
    assert page.locator(f".conv[data-id='{second}']").count() == 1
    page.click(f".conv[data-id='{second}'] .conv-del")
    dialog.locator("button.danger").click()
    page.wait_for_url("**/?new=1")
    assert page.locator(f".conv[data-id='{second}']").count() == 0
    assert ready.store.get_conversation(UID, second) is None
    assert page.goto(f"{ready.url}/?c={second}").status == 404


def test_visitors_and_admin_are_isolated(page, context, browser, ready, project) -> None:
    _visitor(context, ready)
    page.goto(ready.url + "/")
    send(page, "Alice private question")
    page.wait_for_url("**/?c=*")
    alice_cid = page.url.split("c=")[1]

    bob_ctx = browser.new_context()
    _visitor(bob_ctx, ready, "e2e-visitor-bob")
    bob = bob_ctx.new_page()
    bob.goto(ready.url + "/")
    assert "Alice private question" not in bob.content()
    assert bob.goto(f"{ready.url}/?c={alice_cid}").status == 404

    admin_login(bob, ready.url)
    bob.goto(ready.url + "/")
    assert "Alice private question" not in bob.content()
    send(bob, "Admin-only planning note")
    bob.wait_for_url("**/?c=*")
    admin_cid = bob.url.split("c=")[1]
    assert ready.store.get_conversation("admin:admin", admin_cid)
    bob_ctx.close()

    page.goto(ready.url + "/")
    assert "Admin-only planning note" not in page.content()
    assert page.goto(f"{ready.url}/?c={admin_cid}").status == 404


def test_sidebar_collapses_on_mobile(page, context, ready, project) -> None:
    _visitor(context, ready)
    _seed(ready, turns=2, title="Seeded chat")
    page.goto(ready.url + "/")
    if project == "desktop":
        assert page.is_visible("#chat-side") and page.is_hidden(".side-toggle")
        return
    assert page.is_hidden("#chat-side")
    toggle = page.locator(".side-toggle")
    assert toggle.get_attribute("aria-expanded") == "false"
    toggle.click()
    page.wait_for_selector("#chat-side", state="visible")
    assert toggle.get_attribute("aria-expanded") == "true"
    assert page.locator(".conv-title").first.inner_text() == "Seeded chat"
    page.keyboard.press("Escape")
    page.wait_for_selector("#chat-side", state="hidden")
