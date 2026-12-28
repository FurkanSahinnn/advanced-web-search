"""FastAPI application factory.

Serves the JSON+SSE API under `/api` and the built SPA from `/` (history
fallback). When the SPA has not been built yet, the catch-all returns a short
HTML hint instead.
"""

from __future__ import annotations

import asyncio
import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import advanced_web_search

from ..config import get_settings
from ..db import database
from ..graph import builder, runner
from ..graph.repo import runner as repo_runner
from ..graph.run_manager import RunNotFoundError, RunStateError, manager
from ..llm import agent_cli
from ..llm.provider import role_overrides
from ..utils import http
from .routes_app import router as app_router
from .routes_export import router as export_router
from .routes_library import router as library_router
from .routes_projects import router as projects_router
from .routes_repo import router as repo_router
from .routes_research import router as research_router
from .routes_settings import router as settings_router
from .routes_sources import router as sources_router
from .security import (
    DEV_ORIGINS,
    AccessGuardMiddleware,
    SecurityHeadersMiddleware,
    allowed_hosts_from_env,
)

log = logging.getLogger("advanced_web_search.api")

WEB_DIR = Path(advanced_web_search.__file__).parent / "web"

_DEV_HINT = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Advanced Web Search</title>
<style>body{font-family:system-ui,sans-serif;max-width:42rem;margin:4rem auto;padding:0 1rem;
line-height:1.6;color:#222}code{background:#f3f3f3;padding:.15rem .35rem;border-radius:.25rem}</style>
</head><body>
<h1>Advanced Web Search</h1>
<p>The frontend has not been built yet. Build the SPA and reload:</p>
<pre><code>cd frontend
pnpm install
pnpm build</code></pre>
<p>Or run the dev servers with hot reload:</p>
<pre><code>python scripts/dev.py</code></pre>
<p>The API is live at <a href="/api/health">/api/health</a>.</p>
</body></html>"""


# On Windows these come from the registry, where other programs overwrite them;
# with `nosniff` a wrong type means the browser refuses the file.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Process-wide startup and shutdown.

    Anything that outlives a request (background run tasks, child processes)
    is started after `init_db` and stopped first in the `finally` block, while
    the database and the HTTP clients still work.
    """
    await asyncio.to_thread(database.init_db)
    # Runs a one-time migration. Left to the first run, it would write from the event
    # loop, which then waits for a checkpoint that only the event loop can commit.
    await asyncio.to_thread(role_overrides)
    if manager.lock_data_dir():
        await runner.recover()
        await repo_runner.recover()
    else:
        log.warning("another server uses this data directory; leaving its runs alone")
    try:
        yield
    finally:
        await manager.shutdown()
        await builder.reset()
        try:
            await agent_cli.shutdown()
        except Exception as exc:
            log.warning("stopping the CLI processes failed: %s", exc)
        try:
            await http.close_client()
        except Exception as exc:  # e.g. a client bound to an already closed loop
            log.debug("closing the HTTP clients failed: %s", exc)


def _static_file(web_dir: Path, path: str) -> Path | None:
    """The file `path` names inside `web_dir`, or None when there is none.

    Raises 404 for a path that leaves the directory, also through a symlink.
    """
    if path.startswith("/") or ".." in PurePosixPath(path).parts:
        raise HTTPException(status_code=404, detail="Not Found")
    # No built file has these. On Windows, merely resolving a UNC path or a drive
    # letter would reach out to the network or another disk.
    if any(c in path for c in "\\:\0"):
        return None
    root = web_dir.resolve()
    try:
        candidate = (root / path).resolve()
        if not candidate.is_relative_to(root):
            raise HTTPException(status_code=404, detail="Not Found")
        return candidate if candidate.is_file() else None
    except (OSError, RuntimeError):  # name too long, symlink loop
        return None


def create_app(bind_host: str | None = None) -> FastAPI:
    """Build the app. `bind_host` is the address the server listens on; a
    specific one (not 0.0.0.0) is accepted as a Host. Default: AWSEARCH_HOST."""
    app = FastAPI(
        title="Advanced Web Search",
        version=advanced_web_search.__version__,
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(DEV_ORIGINS),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Added last = outermost: the guard runs before CORS and routing, and its own
    # 403s carry the security headers too.
    app.add_middleware(
        AccessGuardMiddleware,
        bind_host=bind_host or get_settings().host,
        allowed_hosts=allowed_hosts_from_env(),
    )
    app.add_middleware(SecurityHeadersMiddleware)

    @app.exception_handler(RunNotFoundError)
    async def not_found(request: Request, exc: RunNotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(RunStateError)
    async def wrong_state(request: Request, exc: RunStateError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok", "version": advanced_web_search.__version__}

    # API routers (registered BEFORE the SPA catch-all so /api 404s normally).
    for r in (app_router, settings_router, projects_router, research_router, sources_router,
              export_router, repo_router, library_router):
        app.include_router(r, prefix="/api")

    # --- Serve the built SPA from the same origin ---
    index_file = WEB_DIR / "index.html"
    assets_dir = WEB_DIR / "assets"
    if index_file.exists():
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str):
            # Let unmatched /api routes fall through to a normal 404.
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="Not Found")
            # Serve a real static file when one exists (favicon, manifest, ...).
            return FileResponse(str(_static_file(WEB_DIR, full_path) or index_file))
    else:
        @app.get("/{full_path:path}", include_in_schema=False)
        async def dev_hint(full_path: str):
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="Not Found")
            return HTMLResponse(_DEV_HINT)

    return app


app = create_app()
