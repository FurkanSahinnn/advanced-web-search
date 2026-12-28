"""What the endpoints of research runs and repo searches have in common."""

from __future__ import annotations

from typing import AsyncIterator, Callable, Optional

from fastapi import Request
from sse_starlette.sse import EventSourceResponse

from ..models.schemas import ResumeRequest

# Seconds between comments that keep proxies from closing a quiet stream.
_PING = 15


def event_stream(
    request: Request, follow: Callable[[int], AsyncIterator[dict]], after: int
) -> EventSourceResponse:
    """Stream ``follow(after)``. Frames carry their seq as the SSE id.

    A browser that reconnects by itself repeats the original URL and adds the
    last id it saw as a header, so the higher of the two is where it is.
    """
    last_id = request.headers.get("last-event-id", "")
    if last_id.isascii() and last_id.isdigit():
        after = max(after, int(last_id))

    async def gen() -> AsyncIterator[dict]:
        async for row in follow(after):
            frame = {"data": row["payload"]}
            if row["seq"]:
                frame["id"] = str(row["seq"])
            yield frame

    return EventSourceResponse(gen(), ping=_PING)


def resume_options(body: Optional[ResumeRequest]) -> dict:
    """Arguments for ``runner.resume``: an absent backend is not the same as null."""
    if body is None or "active_llm" not in body.model_fields_set:
        return {}
    return {"active_llm": body.active_llm.model_dump() if body.active_llm else None}
