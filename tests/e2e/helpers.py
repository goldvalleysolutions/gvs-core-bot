"""Small page helpers shared by the e2e tests (and the next PRs' tests)."""

from __future__ import annotations

from typing import Any

from tests.e2e.conftest import ADMIN_PW


def admin_login(page: Any, base: str, password: str = ADMIN_PW) -> None:
    page.goto(base + "/admin/login")
    page.fill("input[name=username]", "admin")
    page.fill("input[name=password]", password)
    page.locator("form button:not(.password-toggle)").last.click()
    page.wait_for_url(base + "/admin*")


def send(page: Any, text: str) -> None:
    """Send one chat message and wait for the bot's reply bubble."""
    before = page.locator(".chat-log li.msg.bot:not(.thinking)").count()
    page.fill("#text", text)
    page.press("#text", "Enter")
    page.wait_for_function(
        "n => document.querySelectorAll('.chat-log li.msg.bot:not(.thinking)').length > n",
        arg=before,
    )


def wait_hint(page: Any, pattern: str) -> str:
    page.wait_for_function(
        "p => new RegExp(p).test(document.getElementById('model-hint').textContent)",
        arg=pattern,
    )
    return page.inner_text("#model-hint")


def model_options(page: Any) -> list[str]:
    return page.eval_on_selector_all("#model-pick option", "os => os.map(o => o.value)")


def wait_status(page: Any) -> str:
    page.wait_for_function(
        "() => { const s = document.getElementById('model-status');"
        " return s && s.textContent && !/Testing/.test(s.textContent); }"
    )
    return page.inner_text("#model-status")


def visible_tabs(page: Any) -> list[str]:
    return page.eval_on_selector_all(
        "[role=tab]", "ts => ts.filter(t => !t.hidden).map(t => t.textContent)"
    )


def scroll_state(page: Any) -> dict[str, float]:
    return page.eval_on_selector(
        "#chat-scroll",
        "e => ({top: e.scrollTop, max: e.scrollHeight - e.clientHeight, h: e.clientHeight})",
    )


def mcp_call(url: str, token: str, name: str, args: dict[str, Any] | None = None) -> Any:
    """Real MCP ``initialize`` + ``tools/call``; returns the tool's JSON result."""
    import json

    return json.loads(_mcp(url, token, ("call", name, args or {})))


def mcp_tools(url: str, token: str) -> list[str]:
    """Real MCP ``initialize`` + ``tools/list`` with a bearer token (raises if refused).

    Runs in its own thread: Playwright's sync API already owns this thread's event loop.
    """
    return _mcp(url, token, ("list",))


def _mcp(url: str, token: str, op: tuple[Any, ...]) -> Any:
    import asyncio
    import threading

    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    out: dict[str, Any] = {}

    async def go() -> Any:
        headers = {"Authorization": f"Bearer {token}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=15) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            if op[0] == "list":
                tools = await client.list_tools()
                return [t.name for t in tools.tools]
            result = await client.call_tool(op[1], op[2])
            return result.content[0].text

    def run() -> None:
        try:
            out["tools"] = asyncio.run(go())
        except BaseException as exc:  # surfaced below, never with the token
            out["error"] = type(exc).__name__

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(30)
    if "tools" not in out:
        raise RuntimeError(f"MCP refused or failed: {out.get('error', 'timeout')}")
    return out["tools"]


def table_rows(page: Any, selector: str) -> list[list[str]]:
    return page.eval_on_selector_all(
        f"{selector} tbody tr", "rs => rs.map(r => [...r.cells].map(c => c.innerText.trim()))"
    )
