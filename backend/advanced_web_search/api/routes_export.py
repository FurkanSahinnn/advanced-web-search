"""Citation & report export endpoints.

GET /runs/{run_id}/export       -> bibtex | ris | csl | markdown | html (file download)
GET /sources/{source_id}/cite   -> bibtex | ris (text/plain) for a single source
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
from typing import Optional

from fastapi import APIRouter, HTTPException, Response

from .. import export as export_mod
from ..db import repositories
from ..graph.nodes.second_opinion import is_split, primary_verdict
from ..graph.run_manager import load_json

router = APIRouter(tags=["export"])


# format -> (renderer, media_type, file extension)
_FORMATS = {
    "bibtex": (export_mod.to_bibtex, "application/x-bibtex; charset=utf-8", "bib"),
    "ris": (export_mod.to_ris, "application/x-research-info-systems; charset=utf-8", "ris"),
    "csl": (export_mod.to_csl_json, "application/json; charset=utf-8", "json"),
    "markdown": (None, "text/markdown; charset=utf-8", "md"),
    "html": (None, "text/html; charset=utf-8", "html"),
}


async def _review(run: Optional[dict]) -> Optional[dict]:
    """The run's latest second opinion, with the claims it disagrees on."""
    summary = load_json((run or {}).get("second_opinion"))
    if not run or not summary.get("checked"):
        return None
    splits = []
    for claim in await asyncio.to_thread(repositories.get_claims, run["id"]):
        first = primary_verdict(claim)
        for r in claim["reviews"]:
            if r["model"] == summary["model"] and is_split(first, r["verdict"]):
                splits.append({"text": claim["text"], "first": first, "second": r["verdict"],
                               "rationale": r["rationale"]})
    return {**summary, "splits": splits}


@router.get("/runs/{run_id}/export")
async def export_run(
    run_id: int,
    format: str = "markdown",
    kept_only: bool = True,
    print: bool = False,
    lang: Optional[str] = None,
) -> Response:
    fmt = (format or "").lower().strip()
    if fmt not in _FORMATS:
        raise HTTPException(status_code=415, detail=f"unknown export format: {format!r}")

    # Document formats (markdown/html) are language-aware: ``lang`` selects which
    # language's report to export. Reference formats (bibtex/ris/csl) describe the
    # sources only and are language-independent, so they ignore ``lang``.
    doc_lang = lang if fmt in ("markdown", "html") else None

    report = await asyncio.to_thread(repositories.get_report, run_id, doc_lang)

    # Document formats (markdown/html) number their bibliography to match the
    # inline [n] markers, so every numbered source must be resolvable. When the
    # report carries a [n]->source mapping, fetch ALL sources (ignoring
    # kept_only) so a dropped-but-cited source still lands in the list at its
    # number. Reference formats and older (unmapped) reports keep kept_only.
    use_all_sources = fmt in ("markdown", "html") and bool(
        export_mod.report_references(report)
    )
    sources = await asyncio.to_thread(
        repositories.get_sources, run_id, False if use_all_sources else kept_only
    )

    project: Optional[dict] = None
    run = await asyncio.to_thread(repositories.get_run, run_id)
    if run and run.get("project_id") is not None:
        project = await asyncio.to_thread(repositories.get_project, int(run["project_id"]))
    project = project or {}

    # When format=html&print=true we serve the document INLINE (no attachment
    # disposition) with an auto-print script so the browser renders it and opens
    # the print dialog → the user saves as PDF. Everything else downloads.
    inline_print = fmt == "html" and bool(print)

    renderer, media_type, ext = _FORMATS[fmt]
    if fmt == "markdown":
        body = export_mod.report_to_markdown(report, sources, project, await _review(run))
    elif fmt == "html":
        body = export_mod.to_html(
            report, sources, project, auto_print=inline_print, review=await _review(run))
    else:
        body = renderer(sources)

    if inline_print:
        # The app's own policy forbids inline scripts; this page has exactly one.
        digest = base64.b64encode(hashlib.sha256(export_mod.PRINT_SCRIPT.encode()).digest()).decode()
        return Response(content=body, media_type="text/html; charset=utf-8", headers={
            "Content-Security-Policy": (
                f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
        })

    if doc_lang:
        filename = f"advanced-web-search-{run_id}-{doc_lang}.{ext}"
    else:
        filename = f"advanced-web-search-{run_id}.{ext}"
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sources/{source_id}/cite")
async def cite_source(source_id: int, format: str = "bibtex") -> Response:
    fmt = (format or "").lower().strip()
    if fmt not in ("bibtex", "ris"):
        raise HTTPException(status_code=415, detail=f"unknown citation format: {format!r}")

    src = await asyncio.to_thread(repositories.get_source, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="source not found")

    body = export_mod.single_citation(src, fmt)
    return Response(content=body, media_type="text/plain; charset=utf-8")
