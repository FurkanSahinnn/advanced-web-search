"""Small asyncio helpers."""

from __future__ import annotations

import asyncio
from typing import Any, Coroutine


async def gather_or_cancel(*coros: Coroutine[Any, Any, Any]) -> list[Any]:
    """``asyncio.gather`` that does not leave siblings running after a failure.

    Plain ``gather`` propagates the first exception while the other coroutines
    carry on in the background (and keep calling the model). Here they are
    cancelled and awaited first.
    """
    tasks = [asyncio.ensure_future(c) for c in coros]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


async def gather_limited(
    limit: int, *coros: Coroutine[Any, Any, Any], return_exceptions: bool = False,
) -> list[Any]:
    """``gather_or_cancel`` with at most ``limit`` coroutines running at a time."""
    sem = asyncio.Semaphore(max(1, limit))

    async def _run(coro: Coroutine[Any, Any, Any]) -> Any:
        try:
            async with sem:
                return await coro
        finally:
            coro.close()  # no "never awaited" warning when cancelled while queued

    if return_exceptions:
        return await asyncio.gather(*(_run(c) for c in coros), return_exceptions=True)
    return await gather_or_cancel(*(_run(c) for c in coros))
