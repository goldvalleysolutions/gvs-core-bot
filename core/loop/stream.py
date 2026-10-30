"""Server-sent events for one chat turn: live activity steps, then the reply.

``event: step`` carries ``{type, label, detail, kind, status}`` from the agent loop
(``thinking`` or ``tool``). ``event: reply`` carries ``{text, error}`` and ends the
stream. Steps are built by ``core.tools.registry.describe``: friendly labels and
summaries only, never raw arguments, tool results, or secrets.
"""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Callable, Iterator
from typing import Any

from fastapi.responses import StreamingResponse

_DONE = object()


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def stream_turn(run: Callable[[Callable[[dict[str, Any]], None]], dict[str, Any]]) -> Iterator[str]:
    """Run ``run(on_event)`` in a thread and yield SSE frames as events arrive."""
    events: queue.Queue[Any] = queue.Queue()

    def worker() -> None:
        try:
            result = run(events.put)
        except Exception:  # run_turn already maps adapter errors; this is a last guard
            result = {
                "text": "Something went wrong while the bot was answering.",
                "error": "unexpected",
            }
        events.put({"__reply__": result})
        events.put(_DONE)

    threading.Thread(target=worker, daemon=True).start()
    yield ": stream open\n\n"
    while True:
        item = events.get()
        if item is _DONE:
            return
        if "__reply__" in item:
            reply = item["__reply__"]
            yield _sse(
                "reply", {"text": reply.get("text") or "", "error": reply.get("error") or ""}
            )
            continue
        keys = ("type", "label", "detail", "kind", "status", "id")
        safe = {k: str(item.get(k) or "") for k in keys}
        yield _sse("step", safe)


def sse_response(
    run: Callable[[Callable[[dict[str, Any]], None]], dict[str, Any]],
) -> StreamingResponse:
    return StreamingResponse(
        stream_turn(run),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
