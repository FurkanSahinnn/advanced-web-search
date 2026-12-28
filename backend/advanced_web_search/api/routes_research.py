"""Run control + the live SSE agent-trace stream."""

from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, HTTPException, Query, Request
from sse_starlette.sse import EventSourceResponse

from ..config import language_name
from ..db import repositories
from ..graph import runner
from ..graph.nodes.common import text_limit
from ..graph.run_manager import load_json
from ..llm.errors import LLMError
from ..llm.provider import chat
from ..models.schemas import (
    ApprovalDecision,
    AskAnswerOut,
    AskRequest,
    ResumeRequest,
    RunOut,
    SecondOpinionRequest,
)
from ..retrieval import vector_store
from ..retrieval.evidence import UNTRUSTED_RULE, excerpts_by_source
from ..sources import integrity
from ..utils.text import detect_language
from .routes_projects import _run_out
from .streaming import event_stream, resume_options

# Ask-the-Report retrieval/answer budget.
_ASK_TOP_K = 8
_ASK_CONTEXT_CHARS = 12_000
_ASK_MAX_TOKENS = 800
_CITE_RE = re.compile(r"\[(\d+)\]")

router = APIRouter(tags=["research"])


async def _get_run(run_id: int) -> dict:
    row = await asyncio.to_thread(repositories.get_run, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="run not found")
    return row


@router.get("/runs/{run_id}/stream")
async def stream_run(
    request: Request, run_id: int, after: int = Query(default=0, ge=0)
) -> EventSourceResponse:
    """The run's events after ``after``, stored and live, until it settles.

    Only watches: runs are started by the POST endpoints.
    """
    await _get_run(run_id)
    return event_stream(request, lambda seq: runner.follow(run_id, seq), after)


@router.post("/runs/{run_id}/approve")
async def approve_run(run_id: int, body: ApprovalDecision) -> dict:
    await runner.approve(run_id, body.model_dump())
    return {"ok": True}


@router.post("/runs/{run_id}/resume", response_model=RunOut)
async def resume_run(run_id: int, body: ResumeRequest | None = None) -> RunOut:
    """Continue a paused or failed run, optionally with another model backend."""
    await runner.resume(run_id, **resume_options(body))
    return _run_out(await _get_run(run_id))


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: int) -> dict:
    await runner.cancel(run_id)
    return {"ok": True}


@router.post("/runs/{run_id}/second-opinion", status_code=202)
async def second_opinion(run_id: int, body: SecondOpinionRequest | None = None) -> dict:
    """Have another model check the claims of a finished report, in the background.

    Its progress is part of the run's event stream.
    """
    await runner.start_second_opinion(run_id, body.model if body else None)
    return {"status": "running"}


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: int) -> RunOut:
    return _run_out(await _get_run(run_id))


@router.post("/runs/{run_id}/ask", response_model=AskAnswerOut)
async def ask_run(run_id: int, body: AskRequest) -> AskAnswerOut:
    """Answer a follow-up question grounded ONLY in this run's gathered sources.

    Retrieves the most relevant chunks from the run's own hybrid index, numbers
    their sources [1..k], and asks the LLM to answer using only those excerpts and
    cite [n]. No new web calls; if nothing relevant is indexed the answer is
    flagged ungrounded rather than guessed. The Q&A is persisted so a reopened run
    keeps its history.
    """
    run = await asyncio.to_thread(repositories.get_run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="run not found")
    question = (body.question or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="empty question")

    lang_code = (body.language or "").strip()
    if not lang_code:
        try:
            lang_code = detect_language(question)
        except Exception:
            lang_code = "en"
    lang = language_name(lang_code)

    # --- retrieve from THIS run's own indexed chunks ---
    try:
        hits = await vector_store.hybrid_search(question, run_id, top_k=_ASK_TOP_K)
    except Exception:
        hits = []

    # Source titles for the numbered excerpt block. Defensive like the rest of
    # this handler: a DB read hiccup degrades to blank titles, never a 500.
    titles: dict[int, str] = {}
    for sid in {h["source_id"] for h in hits}:
        try:
            row = await asyncio.to_thread(repositories.get_source, sid)
        except Exception:
            row = None
        titles[sid] = (row or {}).get("title") or ""
        if integrity.status_of(load_json((row or {}).get("integrity"))) == "retracted":
            titles[sid] = f"RETRACTED by its publisher: {titles[sid]}"
    context, order_sids = excerpts_by_source(
        hits, titles, text_limit("synthesizer", _ASK_CONTEXT_CHARS)
    )

    if not order_sids:
        # Nothing relevant in this run's sources — be honest, don't hallucinate.
        ask_id = await asyncio.to_thread(
            repositories.add_run_ask, run_id, question, "", [], False
        )
        return AskAnswerOut(id=ask_id, question=question, answer="",
                            references=[], grounded=False)

    system = (
        "You answer a follow-up question using ONLY the provided numbered source "
        "excerpts from a research run. Cite every factual sentence with an inline "
        "[n] marker matching the excerpts. If the excerpts do not contain the "
        "answer, say so plainly — NEVER use outside knowledge. " + UNTRUSTED_RULE
    )
    user = (
        f"QUESTION:\n{question}\n\nSOURCE EXCERPTS:\n{context}\n\n"
        f"Answer in {lang}. Cite the excerpts you use with their [n] markers. If "
        "the excerpts do not address the question, say that they do not."
    )
    try:
        answer = await chat(
            "synthesizer",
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
    # references[i] is the source for inline marker [i+1] (dense, self-contained
    # numbering for this answer). Empty for an ungrounded "not found" answer.
    references = order_sids if grounded else []

    ask_id = await asyncio.to_thread(
        repositories.add_run_ask, run_id, question, answer, references, grounded
    )
    return AskAnswerOut(id=ask_id, question=question, answer=answer,
                        references=references, grounded=grounded)
