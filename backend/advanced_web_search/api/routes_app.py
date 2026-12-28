"""About the app itself: its version, and what a run will probably use."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Query

from .. import __version__, mcp_clients, mcp_server, version_check
from ..config import MAX_REPORT_LANGUAGES
from ..graph.estimate import estimate
from ..models.schemas import McpInfo, SearchDepth, UsageEstimate, VersionCheck, VersionInfo

router = APIRouter(tags=["app"])


@router.get("/estimate", response_model=UsageEstimate)
async def get_estimate(
    depth: SearchDepth,
    languages: int = Query(default=1, ge=1, le=MAX_REPORT_LANGUAGES),
    second_opinion: bool = False,
    run_id: Optional[int] = None,
) -> UsageEstimate:
    """For a new run; with ``run_id``, for what is left of that run."""
    return await asyncio.to_thread(estimate, depth, languages, second_opinion, run_id)


@router.get("/settings/mcp", response_model=McpInfo)
async def get_mcp() -> McpInfo:
    """How to add this app to Claude Code, Codex and OpenCode as an MCP server."""
    major = await mcp_clients.opencode_major()
    return McpInfo(**await asyncio.to_thread(mcp_clients.info, major), tools=mcp_server.describe_tools())


@router.get("/version", response_model=VersionInfo)
async def get_version() -> VersionInfo:
    return VersionInfo(current=__version__)


@router.post("/version/check", response_model=VersionCheck)
async def check_version() -> VersionCheck:
    """Ask GitHub for the latest release. A POST, so that nothing triggers it by loading."""
    return VersionCheck(**await version_check.check())
