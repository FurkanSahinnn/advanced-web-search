"""Finalizer node — mark the repo search done and emit the closing frame."""

from __future__ import annotations

import asyncio

from ....db import repositories
from ...events import emit


async def finalizer(state: dict) -> dict:
    search_id = state["search_id"]
    try:
        await asyncio.to_thread(repositories.set_repo_search_status, search_id, "done")
    except Exception:
        pass
    count = len(state.get("cards") or [])
    emit("repo_finished", search_id, node="finalizer", message="Search complete",
         status="done", count=count)
    return {}
