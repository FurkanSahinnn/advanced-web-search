"""
GitHub repo-discovery API: smart search (F2), trending (F1), history, detail,
collections, export, and README-grounded "ask this repo" Q&A.

Same conventions as the other routers: no prefix (``/api`` added in main.py),
async handlers wrapping sync repo fns in ``asyncio.to_thread``, ``response_model``
DTOs, local row->DTO mappers, and the shared SSE ``{data: <json>}`` frame shape.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sse_starlette.sse import EventSourceResponse

from .. import github
from ..config import language_name
from ..db import repositories
from ..graph.nodes.common import text_limit
from ..graph.repo import runner as repo_runner
from ..llm.errors import LLMError
from ..llm.provider import chat
from ..models.schemas import (
    AskAnswerOut,
    RepoAskRequest,
    RepoCardOut,
    RepoCollectionCreate,
    RepoCollectionItemCreate,
    RepoCollectionItemOut,
    RepoCollectionOut,
    RepoSearchCreate,
    RepoSearchDetail,
    RepoSearchOut,
    ResumeRequest,
)
from ..retrieval import vector_store
from ..retrieval.evidence import UNTRUSTED_RULE, excerpts_by_source
from ..utils.text import detect_language
from .streaming import event_stream, resume_options

_ASK_TOP_K = 6
_ASK_CONTEXT_CHARS = 12_000
_ASK_MAX_TOKENS = 800
_CITE_RE = re.compile(r"\[(\d+)\]")

# Per-search lock so concurrent /ask calls can't double-index a README or orphan
# a lazily-created project/run (the check-and-mark in _ensure_indexed spans awaits).
_ASK_LOCKS: dict[int, "asyncio.Lock"] = {}


def _ask_lock(search_id: int) -> "asyncio.Lock":
    lock = _ASK_LOCKS.get(search_id)
    if lock is None:
        lock = asyncio.Lock()
        _ASK_LOCKS[search_id] = lock
    return lock

router = APIRouter(tags=["repo"])


# --------------------------------------------------------------------------- #
# Row -> DTO mappers
# --------------------------------------------------------------------------- #

def _parse_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return default
    return default


def repo_search_out(row: dict) -> RepoSearchOut:
    filters = _parse_json(row.get("filters"), {})
    comparison = _parse_json(row.get("comparison"), None)
    return RepoSearchOut(
        id=int(row["id"]),
        mode=row.get("mode") or "search",
        query=row.get("query"),
        intent=row.get("intent"),
        filters=filters if isinstance(filters, dict) else {},
        ui_language=row.get("ui_language") or "tr",
        status=row.get("status") or "created",
        error=row.get("error"),
        run_id=row.get("run_id"),
        comparison=comparison if isinstance(comparison, dict) else None,
        tokens_in=int(row.get("tokens_in") or 0),
        tokens_out=int(row.get("tokens_out") or 0),
        cost_usd=float(row.get("cost_usd") or 0.0),
        llm_calls=int(row.get("llm_calls") or 0),
        created_at=row.get("created_at"),
    )


def repo_card_out(row: dict) -> RepoCardOut:
    topics = _parse_json(row.get("topics"), [])
    score = _parse_json(row.get("score"), {})
    return RepoCardOut(
        id=int(row["id"]),
        full_name=row.get("full_name") or "",
        url=row.get("url") or "",
        description=row.get("description"),
        stars=int(row.get("stars") or 0),
        forks=int(row.get("forks") or 0),
        open_issues=int(row.get("open_issues") or 0),
        language=row.get("language"),
        topics=topics if isinstance(topics, list) else [],
        license=row.get("license"),
        pushed_at=row.get("pushed_at"),
        created_at_gh=row.get("created_at_gh"),
        momentum=row.get("momentum"),
        readme_excerpt=row.get("readme_excerpt"),
        ai_summary=row.get("ai_summary"),
        ai_problem=row.get("ai_problem"),
        ai_how=row.get("ai_how"),
        ai_when=row.get("ai_when"),
        ai_maturity=row.get("ai_maturity"),
        why_relevant=row.get("why_relevant"),
        score=score if isinstance(score, dict) else {},
        ord=int(row.get("ord") or 0),
    )


def repo_search_detail(row: dict) -> RepoSearchDetail:
    base = repo_search_out(row)
    cards = [repo_card_out(c) for c in (row.get("cards") or [])]
    return RepoSearchDetail(**base.model_dump(), cards=cards)


def repo_collection_out(row: dict, with_items: bool = False) -> RepoCollectionOut:
    items = (
        [RepoCollectionItemOut(
            id=int(i["id"]), full_name=i.get("full_name") or "",
            url=i.get("url"), note=i.get("note"), added_at=i.get("added_at"),
        ) for i in (row.get("items") or [])]
        if with_items else []
    )
    return RepoCollectionOut(
        id=int(row["id"]),
        name=row.get("name") or "",
        created_at=row.get("created_at"),
        item_count=int(row.get("item_count") or len(items)),
        items=items,
    )


# --------------------------------------------------------------------------- #
# Searches
# --------------------------------------------------------------------------- #

@router.post("/repo/searches")
async def create_repo_search(body: RepoSearchCreate) -> dict:
    """Create a search and start it. The depth applies to this search only."""
    if body.mode == "search" and not (body.query or "").strip():
        raise HTTPException(status_code=422, detail="a query is required for smart search")
    sid = await asyncio.to_thread(
        repositories.create_repo_search,
        mode=body.mode, query=(body.query or None), filters=dict(body.filters or {}) or None,
        ui_language=body.ui_language, config={"depth": body.depth} if body.depth else None,
    )
    repo_runner.start(sid)
    row = await asyncio.to_thread(repositories.get_repo_search, sid, False)
    return {"search": repo_search_out(row)}


@router.post("/repo/trending")
async def start_trending(
    language: Optional[str] = Query(default=None),
    min_stars: Optional[int] = Query(default=None),
    ui_language: str = Query(default="tr"),
) -> dict:
    """Create and start a ``mode='trending'`` search, which the client then streams."""
    filters: dict[str, Any] = {}
    if language:
        filters["language"] = language
    if min_stars is not None:
        filters["min_stars"] = int(min_stars)
    sid = await asyncio.to_thread(
        repositories.create_repo_search,
        mode="trending", query=None, filters=filters or None, ui_language=ui_language,
    )
    repo_runner.start(sid)
    row = await asyncio.to_thread(repositories.get_repo_search, sid, False)
    return {"search": repo_search_out(row)}


@router.get("/repo/trending")
async def latest_trending(language: Optional[str] = Query(default=None)) -> dict:
    """The latest trending search (for ``language``), or null. Starts nothing."""
    rows = await asyncio.to_thread(repositories.list_repo_searches, 500)
    row = next((r for r in rows if r.get("mode") == "trending"
                and (_parse_json(r.get("filters"), {}).get("language") or None) == (language or None)), None)
    return {"search": repo_search_out(row) if row else None}


@router.get("/repo/searches", response_model=list[RepoSearchOut])
async def list_repo_searches(limit: int = Query(default=100, le=500)) -> list[RepoSearchOut]:
    rows = await asyncio.to_thread(repositories.list_repo_searches, limit)
    return [repo_search_out(r) for r in rows]


@router.get("/repo/searches/{search_id}", response_model=RepoSearchDetail)
async def get_repo_search(search_id: int) -> RepoSearchDetail:
    row = await asyncio.to_thread(repositories.get_repo_search, search_id, True)
    if not row:
        raise HTTPException(status_code=404, detail="search not found")
    return repo_search_detail(row)


@router.get("/repo/searches/{search_id}/stream")
async def stream_repo_search(
    request: Request, search_id: int, after: int = Query(default=0, ge=0)
) -> EventSourceResponse:
    """The search's events after ``after``, stored and live, until it ends."""
    if not await asyncio.to_thread(repositories.get_repo_search, search_id, False):
        raise HTTPException(status_code=404, detail="search not found")
    return event_stream(request, lambda seq: repo_runner.follow(search_id, seq), after)


@router.post("/repo/searches/{search_id}/resume", response_model=RepoSearchOut)
async def resume_repo_search(search_id: int, body: ResumeRequest | None = None) -> RepoSearchOut:
    """Run a failed search again, optionally with another model backend."""
    await repo_runner.resume(search_id, **resume_options(body))
    return repo_search_out(await asyncio.to_thread(repositories.get_repo_search, search_id, False))


@router.post("/repo/searches/{search_id}/cancel")
async def cancel_repo_search(search_id: int) -> dict:
    await repo_runner.cancel(search_id)
    return {"ok": True}


@router.delete("/repo/searches/{search_id}")
async def delete_repo_search(search_id: int) -> dict:
    await repo_runner.delete(search_id)
    return {"ok": True}


@router.get("/repo/searches/{search_id}/export")
async def export_repo_search(
    search_id: int, format: str = Query(default="markdown"),
) -> PlainTextResponse:
    row = await asyncio.to_thread(repositories.get_repo_search, search_id, True)
    if not row:
        raise HTTPException(status_code=404, detail="search not found")
    cards = [repo_card_out(c) for c in (row.get("cards") or [])]

    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["full_name", "url", "stars", "language", "license",
                    "summary", "why_relevant"])
        for c in cards:
            w.writerow([c.full_name, c.url, c.stars, c.language or "",
                        c.license or "", (c.ai_summary or "").replace("\n", " "),
                        (c.why_relevant or "").replace("\n", " ")])
        return PlainTextResponse(
            buf.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="repo-search-{search_id}.csv"'},
        )

    # markdown
    lines = [f"# Repo discovery — {row.get('query') or row.get('mode')}", ""]
    if row.get("intent"):
        lines += [f"_{row['intent']}_", ""]
    for c in cards:
        lines.append(f"## [{c.full_name}]({c.url}) — ⭐ {c.stars}")
        meta = " · ".join(x for x in [c.language, c.license] if x)
        if meta:
            lines.append(f"`{meta}`")
        for label, val in (("What", c.ai_summary), ("Problem", c.ai_problem),
                           ("How", c.ai_how), ("When", c.ai_when),
                           ("Why relevant", c.why_relevant)):
            if val:
                lines.append(f"- **{label}:** {val}")
        lines.append("")
    md = "\n".join(lines)
    return PlainTextResponse(
        md, media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="repo-search-{search_id}.md"'},
    )


# --------------------------------------------------------------------------- #
# Ask this repo (README-grounded Q&A, reuses the vector/ask stack)
# --------------------------------------------------------------------------- #

def _indexed_key(search_id: int) -> str:
    return f"repo_ask_indexed:{search_id}"


async def _ensure_indexed(search: dict, card: dict) -> Optional[int]:
    """Lazily create a run for the search + index the card's README as a source.

    Call it with the lock of the search held. Returns the run_id to query, or None if
    there's no README to index.
    """
    search_id = int(search["id"])
    # Read again: a request that held the lock before may have created the run. The run
    # is gone if its project was deleted, and what was indexed in it with it.
    current = await asyncio.to_thread(repositories.get_repo_search, search_id)
    run_id = (current or search).get("run_id")
    if run_id and not await asyncio.to_thread(repositories.get_run, int(run_id)):
        run_id = None
    if not run_id:
        await asyncio.to_thread(repositories.delete_setting, _indexed_key(search_id))
        title = f"Repo Q&A: {search.get('query') or card.get('full_name')}"
        project_id = await asyncio.to_thread(
            repositories.create_project, title, card.get("full_name") or "repo", "auto"
        )
        run = await asyncio.to_thread(repositories.create_run, project_id)
        run_id = run["id"]
        await asyncio.to_thread(repositories.set_run_status, run_id, "done")
        await asyncio.to_thread(repositories.update_repo_search, search_id, run_id=run_id)

    indexed = await asyncio.to_thread(repositories.get_setting, _indexed_key(search_id)) or []
    full_name = card.get("full_name") or ""
    if full_name in indexed:
        return int(run_id)

    readme = card.get("readme_excerpt") or ""
    if not readme:
        owner, _, short = full_name.partition("/")
        if owner and short:
            readme = await github.fetch_readme(owner, short) or ""
    if not readme:
        return int(run_id)

    source_id = await asyncio.to_thread(repositories.upsert_source, int(run_id), {
        "canonical_id": f"url:{card.get('url')}#readme",
        "kind": "code", "provider": "github",
        "title": f"{full_name} README", "url": card.get("url"),
        "full_text": readme,
    })
    try:
        await vector_store.index_sources(int(run_id), [
            {"id": source_id, "title": f"{full_name} README", "full_text": readme},
        ])
    except Exception:
        pass
    indexed.append(full_name)
    await asyncio.to_thread(repositories.set_setting, _indexed_key(search_id), indexed)
    return int(run_id)


@router.post("/repo/searches/{search_id}/ask", response_model=AskAnswerOut)
async def ask_repo(search_id: int, body: RepoAskRequest) -> AskAnswerOut:
    """Answer a follow-up grounded ONLY in a saved repo's README."""
    search = await asyncio.to_thread(repositories.get_repo_search, search_id, True)
    if not search:
        raise HTTPException(status_code=404, detail="search not found")
    question = (body.question or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="empty question")

    cards = search.get("cards") or []
    if not cards:
        raise HTTPException(status_code=404, detail="no repos to ask")
    card = None
    if body.full_name:
        card = next((c for c in cards if c.get("full_name") == body.full_name), None)
    card = card or cards[0]

    full_name = card.get("full_name") or ""

    async def _persist(answer: str, references: list[int], grounded: bool) -> int:
        return await asyncio.to_thread(
            repositories.add_repo_ask, search_id, full_name, question, answer,
            references or None, grounded,
        )

    # Serialize the lazy run-create + README-index per search so concurrent asks
    # can't double-index or orphan a project/run.
    async with _ask_lock(search_id):
        run_id = await _ensure_indexed(search, card)
    if not run_id:
        aid = await _persist("", [], False)
        return AskAnswerOut(id=aid, question=question, answer="", references=[], grounded=False)

    lang_code = (body.language or "").strip()
    if not lang_code:
        try:
            lang_code = detect_language(question)
        except Exception:
            lang_code = "en"
    lang = language_name(lang_code)

    try:
        # The READMEs of all repos asked about in this search share one run.
        rows = await asyncio.to_thread(repositories.get_sources, run_id)
        own = [int(r["id"]) for r in rows if r.get("title") == f"{full_name} README"]
        hits = await vector_store.hybrid_search(question, run_id, _ASK_TOP_K, own)
    except Exception:
        hits = []

    context, order_sids = excerpts_by_source(
        hits, {h["source_id"]: full_name for h in hits},
        text_limit("repo_explainer", _ASK_CONTEXT_CHARS),
    )
    if not order_sids:
        aid = await _persist("", [], False)
        return AskAnswerOut(id=aid, question=question, answer="", references=[], grounded=False)

    system = (
        "You answer a question about a GitHub repository using ONLY the provided "
        "README excerpts. Cite factual sentences with an inline [n] marker matching "
        "the excerpts. If the excerpts don't contain the answer, say so — NEVER use "
        "outside knowledge. " + UNTRUSTED_RULE
    )
    user = (
        f"QUESTION:\n{question}\n\nREADME EXCERPTS:\n{context}\n\n"
        f"Answer in {lang}. Cite the excerpts you use with [n]. If they don't address "
        "the question, say so."
    )
    try:
        answer = await chat(
            "repo_explainer",
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=_ASK_MAX_TOKENS,
        )
    except LLMError as exc:
        # "The sources do not answer this" would be the wrong thing to report.
        raise HTTPException(status_code=502, detail=exc.message) from exc
    except Exception:
        answer = ""
    answer = (answer or "").strip()

    cited_ns = {int(x) for x in _CITE_RE.findall(answer)}
    grounded = bool(answer) and any(1 <= n <= len(order_sids) for n in cited_ns)
    references = order_sids if grounded else []
    aid = await _persist(answer, references, grounded)
    return AskAnswerOut(id=aid, question=question, answer=answer,
                        references=references, grounded=grounded)


@router.get("/repo/searches/{search_id}/asks", response_model=list[AskAnswerOut])
async def list_repo_asks(
    search_id: int, full_name: Optional[str] = Query(default=None),
) -> list[AskAnswerOut]:
    """Q&A history for a saved search (optionally scoped to one repo)."""
    rows = await asyncio.to_thread(repositories.get_repo_asks, search_id, full_name)
    out: list[AskAnswerOut] = []
    for r in rows:
        refs = _parse_json(r.get("ref_ids"), [])
        out.append(AskAnswerOut(
            id=int(r["id"]), question=r.get("question") or "",
            answer=r.get("answer") or "",
            references=[int(x) for x in refs if isinstance(x, int)],
            grounded=bool(r.get("grounded")), created_at=r.get("created_at"),
        ))
    return out


# --------------------------------------------------------------------------- #
# Collections
# --------------------------------------------------------------------------- #

@router.get("/repo/collections", response_model=list[RepoCollectionOut])
async def list_collections() -> list[RepoCollectionOut]:
    rows = await asyncio.to_thread(repositories.list_collections)
    return [repo_collection_out(r) for r in rows]


@router.post("/repo/collections")
async def create_collection(body: RepoCollectionCreate) -> dict:
    cid = await asyncio.to_thread(repositories.create_collection, body.name.strip())
    row = await asyncio.to_thread(repositories.get_collection, cid)
    return {"collection": repo_collection_out(row, with_items=True)}


@router.get("/repo/collections/{collection_id}", response_model=RepoCollectionOut)
async def get_collection(collection_id: int) -> RepoCollectionOut:
    row = await asyncio.to_thread(repositories.get_collection, collection_id)
    if not row:
        raise HTTPException(status_code=404, detail="collection not found")
    return repo_collection_out(row, with_items=True)


@router.delete("/repo/collections/{collection_id}")
async def delete_collection(collection_id: int) -> dict:
    await asyncio.to_thread(repositories.delete_collection, collection_id)
    return {"ok": True}


@router.post("/repo/collections/{collection_id}/items")
async def add_collection_item(collection_id: int, body: RepoCollectionItemCreate) -> dict:
    coll = await asyncio.to_thread(repositories.get_collection, collection_id)
    if not coll:
        raise HTTPException(status_code=404, detail="collection not found")
    await asyncio.to_thread(
        repositories.add_collection_item, collection_id,
        body.full_name.strip(), body.url, body.note,
    )
    row = await asyncio.to_thread(repositories.get_collection, collection_id)
    return {"collection": repo_collection_out(row, with_items=True)}


@router.delete("/repo/collections/{collection_id}/items/{item_id}")
async def delete_collection_item(collection_id: int, item_id: int) -> dict:
    await asyncio.to_thread(repositories.delete_collection_item, item_id)
    return {"ok": True}


@router.get("/repo/collections/{collection_id}/export")
async def export_collection(
    collection_id: int, format: str = Query(default="markdown"),
) -> PlainTextResponse:
    row = await asyncio.to_thread(repositories.get_collection, collection_id)
    if not row:
        raise HTTPException(status_code=404, detail="collection not found")
    items = row.get("items") or []
    name = row.get("name") or "collection"

    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["full_name", "url", "note"])
        for it in items:
            w.writerow([it.get("full_name") or "", it.get("url") or "",
                        (it.get("note") or "").replace("\n", " ")])
        return PlainTextResponse(
            buf.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="collection-{collection_id}.csv"'},
        )

    lines = [f"# {name}", ""]
    for it in items:
        fn = it.get("full_name") or ""
        url = it.get("url") or f"https://github.com/{fn}"
        note = it.get("note")
        lines.append(f"- [{fn}]({url})" + (f" — {note}" if note else ""))
    md = "\n".join(lines) + "\n"
    return PlainTextResponse(
        md, media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="collection-{collection_id}.md"'},
    )
