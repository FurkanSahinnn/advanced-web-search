"""
Researcher node — parallel retrieval per leaf subtopic.

One LLM call expands the sub-questions selected for THIS round into alternative
search queries (bilingual/paraphrase). For each sub-question the node then fans out
across web + academic providers, dedups, caps to a budget, fetches full text for the
top hits (once per run, also when several sub-questions find the same source),
persists each source, indexes them into the vector store, and marks the subtopic done.

Round awareness:
  * round 1   -> all approved leaf subtopics (the original behaviour).
  * round >1  -> only subtopics in ``gap_subtopic_ids`` not yet researched.

After researching, if snowballing is armed (``snowball_seed_ids``), it expands
the citation graph of those seed sources and folds the discovered works in too.

Candidates merge into state via the additive reducer. Every branch is
defensive: a failure degrades to fewer sources, never crashes the run.
"""

from __future__ import annotations

import asyncio
import dataclasses
import re

from ...config import get_settings
from ...db import repositories
from ...embeddings import reranker
from ...llm.errors import reraise_blocking
from ...llm.provider import chat_json
from ...retrieval import vector_store
from ...retrieval.dedup import dedup_candidates
from ...sources import fulltext, registry
from ...sources.scope import Scope
from ...utils.aio import gather_limited
from ...utils.http import fetch_text
from ...utils.text import detect_language, extract_main_text, truncate
from ..events import emit, warn_llm
from .common import CallBudget, as_list, ensure_models, is_local, traced

_FULLTEXT_WEB_LIMIT = 6
_FULLTEXT_CHARS = 6000
_FULLTEXT_ACADEMIC_LIMIT = 4
_FULLTEXT_ACADEMIC_CHARS = 8000
_FULLTEXT_MIN_LEN = 400  # candidates with shorter full_text are eligible for enrichment
_FULLTEXT_CONCURRENCY = 8  # pages fetched at a time, over all sub-questions
_SEARCH_CONCURRENCY = 4  # sub-questions researched at a time
# Sub-questions expanded per LLM call. A small local model loses track of long lists.
_EXPAND_BATCH = 40
_EXPAND_BATCH_LOCAL = 5

# State-only body cap. `full_text` (6-8 KB) and `raw` (the full provider JSON,
# often tens of KB) are only needed for DB persistence + vector indexing — both
# consume the FAT candidate dict BEFORE it enters graph state. The `candidates`
# reducer is additive (operator.add, never pruned) AND every super-step msgpack-
# checkpoints the whole state to the WAL, so leaving the bodies on the dicts
# bloats both peak RAM and the WAL. Downstream STATE readers only need metadata
# plus a short body slice: the ranker reranks over title+abstract+full_text[:800]
# (scoring.ranker._RERANK_BODY_CHARS), the synthesizer/gap read only metadata,
# and the verifier re-reads the FULL body from the DB (not state). So before a
# dict joins `candidates` we drop `raw` and clip `full_text` to this cap (kept
# > 800 so the ranker still sees its whole body slice). See _thin_for_state.
_STATE_FULLTEXT_CHARS = 1000


def _leaves(approved: list[dict]) -> list[dict]:
    """Approved subtopics that are not a parent of another approved subtopic."""
    ids = {s.get("id") for s in approved}
    parent_ids = {s.get("parent_id") for s in approved if s.get("parent_id") in ids}
    leaves = [s for s in approved if s.get("id") not in parent_ids]
    return leaves or approved


async def expand_queries(
    questions: list[str],
    language: str,
    n: int,
    bilingual: bool,
    hints: list[str] | None = None,
    *,
    budget: CallBudget,
) -> list[list[str]]:
    """Search queries for every question: the question itself plus up to n-1 variants.

    The variants include close paraphrases plus ONE "step-back" broader query (the
    abstraction the question is an instance of), which widens recall; when
    ``bilingual`` is on they additionally include a faithful translation into English
    (Turkish for an English question). ``hints[i]`` says what evidence an earlier
    verification found missing for question i, and steers its variants.

    All questions go into one LLM call (a few for a local model). A question the model
    skipped, and every question when the call fails, is searched as it is.
    """
    hints = hints or [""] * len(questions)
    out = [[q] for q in questions]
    size = _EXPAND_BATCH_LOCAL if is_local("moderator") else _EXPAND_BATCH
    for start in range(0, len(questions), size):
        if n <= 1 or not budget.allow():
            break
        batch = range(start, min(start + size, len(questions)))
        raw = await _expand_batch(
            [questions[i] for i in batch], language, n, bilingual, [hints[i] for i in batch]
        )
        for i, variants in zip(batch, raw):
            seen = {questions[i].lower()}
            for v in variants:
                if v.lower() not in seen and len(out[i]) < n:
                    seen.add(v.lower())
                    out[i].append(v)
    return out


async def _expand_batch(
    questions: list[str], language: str, n: int, bilingual: bool, hints: list[str]
) -> list[list[str]]:
    def _lang(q: str) -> str:
        return language if language and language != "auto" else detect_language(q)

    listing = "\n".join(
        f"{i}. (language={_lang(q)}) {q}" + (f"\n   FOCUS on finding: {hint}" if hint else "")
        for i, (q, hint) in enumerate(zip(questions, hints), 1)
    )
    translate_line = (
        "- exactly one faithful translation into English (for an English question: into Turkish),\n"
        if bilingual else ""
    )
    messages = [
        {"role": "system", "content": (
            "You expand research questions into alternative search queries for a search "
            "engine. Keep them faithful to the original intent. Output strict JSON only."
        )},
        {"role": "user", "content": (
            f"QUESTIONS:\n{listing}\n\n"
            f"For EACH question write up to {max(1, n - 1)} ALTERNATIVE search queries:\n"
            f"{translate_line}"
            "- one 'step-back' broader query: the more general topic the question is an "
            "instance of (widens recall),\n"
            "- one or more close paraphrases in the language of the question.\n\n"
            'Return ONLY JSON: {"results": [{"question": <number>, "queries": [str, ...]}]} '
            f"with one entry per question, {len(questions)} in total. No prose, no code fences."
        )},
    ]
    try:
        raw = await chat_json("moderator", messages)
    except Exception as exc:
        reraise_blocking(exc)
        warn_llm(exc, node="researcher")
        return [[] for _ in questions]

    found: dict[int, list[str]] = {}
    if isinstance(raw, dict) and not as_list(raw, "results", "questions", "items", "queries"):
        entries: list = [{"question": k, "queries": v} for k, v in raw.items()]  # {"1": [...]}
    else:
        entries = as_list(raw, "results", "questions", "items", "queries")
    if len(questions) == 1 and all(isinstance(e, str) for e in entries):
        entries = [{"question": 1, "queries": entries}]
    for e in entries:
        number = re.search(r"\d+", str(e.get("question"))) if isinstance(e, dict) else None
        if number and isinstance(e.get("queries"), list):
            texts = [str(q).strip() for q in e["queries"] if isinstance(q, str) and q.strip()]
            found.setdefault(int(number.group()), []).extend(texts)
    return [found.get(i, []) for i in range(1, len(questions) + 1)]


class _FullTexts:
    """Full texts of a run's sources, fetched once and shared by all sub-questions."""

    def __init__(self, run_id: int, known: dict[str, str]) -> None:
        self._run_id = run_id
        self._known = known
        self._tasks: dict[str, asyncio.Task] = {}
        self._sem = asyncio.Semaphore(_FULLTEXT_CONCURRENCY)

    async def fill(self, cands: list) -> None:
        """Set ``full_text`` on the top candidates that lack it. Never raises."""
        web = academic = 0
        waiting = []
        for cand in cands:
            key = cand.canonical_id or cand.url
            is_web = cand.kind == "web"
            if not is_web and cand.kind not in ("academic", "preprint"):
                continue
            if len(cand.full_text or "") >= _FULLTEXT_MIN_LEN:
                continue
            if key in self._known:
                cand.full_text = self._known[key]
                continue
            if key not in self._tasks:
                if (web if is_web else academic) >= (
                    _FULLTEXT_WEB_LIMIT if is_web else _FULLTEXT_ACADEMIC_LIMIT
                ):
                    continue
                web, academic = web + is_web, academic + (not is_web)
                self._tasks[key] = asyncio.ensure_future(self._fetch(cand))
            waiting.append((cand, self._tasks[key]))
        texts = await asyncio.gather(*(t for _, t in waiting), return_exceptions=True)
        for (cand, _), text in zip(waiting, texts):
            if isinstance(text, str):
                cand.full_text = text

    async def _fetch(self, cand) -> str | None:
        async with self._sem:
            if cand.kind == "web":
                emit("log", self._run_id, node="researcher", message=f"GET {cand.url}")
                html = await fetch_text(cand.url)
                text = await asyncio.to_thread(extract_main_text, html, cand.url) if html else ""
                text = truncate(text, _FULLTEXT_CHARS)
            else:
                text = await fulltext.resolve_fulltext(
                    dataclasses.asdict(cand), max_chars=_FULLTEXT_ACADEMIC_CHARS
                )
        ok = bool(text and len(text) > 200)
        name = str(cand.doi or cand.url or cand.canonical_id or "?")[:80]
        emit("log", self._run_id, node="researcher",
             message=f"fulltext: {name} -> {f'ok ({len(text)} chars)' if ok else 'none'}")
        return text if ok else None


@traced("researcher")
async def researcher(state: dict) -> dict:
    run_id = state["run_id"]
    language = state.get("language")
    research_round = int(state.get("research_round", 0) or 0) + 1
    emit("node_started", run_id, node="researcher",
         message=f"Retrieving sources (round {research_round})")

    settings = get_settings()
    results_per_source = int(state.get("results_per_source", settings.results_per_source))
    max_sources = int(state.get("max_sources_per_subtopic",
                                getattr(settings, "max_sources_per_subtopic", 25)))
    bilingual = bool(state.get("bilingual"))
    query_variants = int(state.get("query_variants", getattr(settings, "query_variants", 1)) or 1)
    budget = CallBudget(state, "researcher")
    scope = Scope.of(state.get("scope"))

    # Reflexion: subtopic_id -> the verifier's note about WHY a prior claim was
    # unsupported. Injected into THIS round's query expansion for the re-research
    # targets so the retry hunts for the missing evidence instead of repeating.
    reflections: dict[int, str] = {}
    for n in state.get("verifier_notes") or []:
        if not isinstance(n, dict):
            continue
        sid = n.get("subtopic_id")
        r = str(n.get("reflection") or "").strip()
        if isinstance(sid, int) and r and sid not in reflections:
            reflections[sid] = r

    subtopics = list(state.get("subtopics") or [])
    approved = [s for s in subtopics if s.get("approved")]
    if not approved:
        approved = subtopics
    leaves = _leaves(approved)

    # --- choose subtopics to research this round ---
    if research_round <= 1:
        to_research = leaves
    else:
        gap_ids = set(state.get("gap_subtopic_ids") or [])
        already = set(state.get("researched_subtopic_ids") or [])
        # match against the FULL subtopic set (new gap subtopics may not be leaves yet)
        pool = {s.get("id"): s for s in subtopics}
        to_research = [
            pool[sid] for sid in gap_ids
            if sid in pool and sid not in already
        ]

    # Entailment-driven re-research (verifier -> researcher): subtopics whose
    # claims their cited sources did NOT support. We re-research them ON PURPOSE,
    # so unlike the gap loop these bypass the "already researched" filter. Merged
    # by id so a subtopic is never queued twice in one round.
    reresearch_ids = state.get("reresearch_subtopic_ids") or []
    if reresearch_ids:
        full_pool = {s.get("id"): s for s in subtopics}
        seen_ids = {s.get("id") for s in to_research}
        for sid in reresearch_ids:
            if sid in full_pool and sid not in seen_ids:
                to_research.append(full_pool[sid])
                seen_ids.add(sid)

    researched_ids: list[int] = []

    to_research = [st for st in to_research if str(st.get("question") or "").strip()]
    seed_ids = list(state.get("snowball_seed_ids") or []) if state.get("snowball") else []

    try:
        # A run resumed inside this round repeats it, queries included.
        await asyncio.to_thread(repositories.delete_run_queries, run_id, research_round)
    except Exception:
        pass
    try:
        rows = await asyncio.to_thread(repositories.get_sources, run_id)
    except Exception:
        rows = []
    full_texts = _FullTexts(
        run_id, {r["canonical_id"]: r["full_text"] for r in rows if r.get("full_text")}
    )

    # Loading (or downloading) the local models overlaps with the network work below.
    models = asyncio.ensure_future(
        ensure_models(run_id, "researcher", ["embed", "rerank"] if to_research or seed_ids else [])
    )

    async def research_one(st: dict, queries: list[str]) -> list[dict]:
        sid_topic = st.get("id")
        q = queries[0]
        collected: list[dict] = []

        per_provider_limit = (
            max(4, results_per_source // len(queries)) if len(queries) > 1
            else results_per_source
        )

        # terminal-log: announce retrieval for this subtopic
        try:
            provs = [p for k in scope.kinds for p in registry.enabled_providers(k)]
            n_prov = len(provs)
            names = ", ".join(p.name for p in provs[:5])
            suffix = f" ({names})" if names else ""
            emit("log", run_id, node="researcher",
                 message=f'search: "{q[:80]}" -> querying {n_prov} providers{suffix}')
        except Exception:
            pass

        # (query string -> raw hits) for the persisted research trail
        query_hits: list[tuple[str, int]] = []
        try:
            if len(queries) == 1:
                cands = await registry.search_all(
                    queries[0],
                    scope=scope,
                    per_provider_limit=per_provider_limit,
                    language=language,
                )
                query_hits.append((queries[0], len(cands or [])))
            else:
                batches = await asyncio.gather(
                    *(
                        registry.search_all(
                            qq,
                            scope=scope,
                            per_provider_limit=per_provider_limit,
                            language=language,
                        )
                        for qq in queries
                    ),
                    return_exceptions=True,
                )
                cands = []
                for qq, b in zip(queries, batches):
                    if isinstance(b, BaseException) or not b:
                        query_hits.append((qq, 0))
                        continue
                    cands.extend(b)
                    query_hits.append((qq, len(b)))
        except Exception as exc:
            return [{"__error__": f"researcher[{sid_topic}]: search_all failed: {exc}"}]

        # Persist + stream the issued queries (research trail). Best-effort.
        await _record_queries(run_id, sid_topic, research_round, query_hits)

        try:
            cands = dedup_candidates(cands)
        except Exception:
            pass

        # --- relevance-rank BEFORE the budget cap ---
        # The cap below keeps only ``max_sources`` candidates. Done on raw
        # provider/dedup order it keeps the FIRST n, silently dropping genuinely
        # relevant hits an arbitrary provider happened to rank low. The
        # cross-encoder reranker is the same signal the ranker node trusts, so we
        # score candidates against the sub-question and keep the BEST n instead.
        # Every downstream step (full-text fetch, indexing, scoring, synthesis,
        # verification) then inherits a relevance-ordered slice, and the
        # full-text budget below spends on the most-relevant web hits because the
        # loop now iterates this sorted list. Only pay the rerank cost when the
        # cap would actually drop something.
        if len(cands) > max_sources:
            await asyncio.wait({models})
            try:
                docs = [
                    f"{getattr(c, 'title', '') or ''}. "
                    f"{getattr(c, 'abstract', '') or ''}".strip()
                    for c in cands
                ]
                scores = await reranker.arerank(q, docs)
                if len(scores) == len(cands):
                    cands = [
                        c for c, _ in sorted(
                            zip(cands, scores), key=lambda cs: cs[1], reverse=True
                        )
                    ]
                    emit("log", run_id, node="researcher",
                         message=f"reranked {len(docs)} candidates -> keep top {max_sources}")
            except Exception:
                pass  # degrade to provider order; the cap still applies
        cands = cands[:max_sources]

        await full_texts.fill(cands)

        collected = await _persist_candidates(run_id, cands, sid_topic)
        await asyncio.wait({models})
        await vector_store.index_sources(run_id, collected)

        try:
            await asyncio.to_thread(repositories.set_subtopic_status, sid_topic, "done")
        except Exception:
            pass

        if isinstance(sid_topic, int):
            researched_ids.append(sid_topic)

        # Persist + indexing above already consumed the fat dicts (full_text/raw);
        # only thin metadata copies enter the additive `candidates` state + WAL.
        return [_thin_for_state(d) for d in collected]

    all_dicts: list[dict] = []
    errors: list[str] = []

    try:
        if to_research:
            # A Reflexion hint forces an expansion even on a single-query preset, so
            # that the retry actually changes its search.
            hints = [reflections.get(st.get("id"), "") for st in to_research]
            queries = await expand_queries(
                [str(st["question"]).strip() for st in to_research], language or "auto",
                max(query_variants, 2) if any(hints) else query_variants,
                bilingual, hints, budget=budget,
            )
            gathered = await gather_limited(
                _SEARCH_CONCURRENCY,
                *(research_one(st, qs) for st, qs in zip(to_research, queries)),
                return_exceptions=True,
            )
            for res in gathered:
                if isinstance(res, BaseException):
                    errors.append(f"researcher: branch failed: {res}")
                    continue
                for d in res:
                    if isinstance(d, dict) and "__error__" in d:
                        errors.append(d["__error__"])
                        continue
                    all_dicts.append(d)

        # --- citation snowballing (feature c) ---
        if seed_ids:
            try:
                snow_dicts, snow_errs = await _snowball(run_id, seed_ids, subtopics, models, scope)
                all_dicts.extend(snow_dicts)
                errors.extend(snow_errs)
            except Exception as exc:
                errors.append(f"researcher: snowball failed: {exc}")
    finally:
        models.cancel()

    out: dict = {
        "candidates": all_dicts,
        "research_round": research_round,
        "researched_subtopic_ids": researched_ids,
        # consumed this round — clear so the loop bookkeeping stays clean
        "snowball_seed_ids": [],
        "gap_subtopic_ids": [],
        "reresearch_subtopic_ids": [],
        # Reflexion notes drove THIS round's re-research; clear them so the
        # re-synthesis that follows doesn't over-hedge a claim the just-finished
        # re-research may have found support for (the verifier rewrites notes on
        # its next pass). The fatal loop bypasses the researcher, so its notes
        # still reach the synthesizer. LWW key — clearing is safe + durable.
        "verifier_notes": [],
        "llm_calls": budget.spent,
    }
    if errors:
        out["errors"] = errors
    return out


async def _record_queries(run_id: int, subtopic_id, research_round: int,
                          query_hits: list[tuple[str, int]]) -> None:
    """Persist + stream the issued search queries for the research trail.

    Fully defensive: a telemetry failure must never derail retrieval.
    """
    for q, hits in query_hits:
        if not q:
            continue
        try:
            await asyncio.to_thread(
                repositories.add_run_query, run_id, subtopic_id, research_round, q, hits
            )
        except Exception:
            # Skip the live frame too, so the streamed trail never shows a query
            # that the reopened (DB-reconstructed) trail will be missing.
            continue
        emit("query", run_id, node="researcher",
             subtopic_id=subtopic_id, round=research_round, query=q, hits=hits)


def _thin_for_state(d: dict) -> dict:
    """Return a copy of a candidate dict safe to put in the additive graph state.

    Strips the heavy fields the persist + indexing steps already consumed off the
    FAT dict: drops ``raw`` entirely (never read from state downstream — only from
    DB rows) and clips ``full_text`` to ``_STATE_FULLTEXT_CHARS`` (the ranker only
    reranks over its leading ``_RERANK_BODY_CHARS`` slice). ``abstract`` + all
    metadata are kept. Shallow copy, so the original (already indexed) dict is
    untouched.
    """
    out = dict(d)
    out.pop("raw", None)
    ft = out.get("full_text")
    if isinstance(ft, str) and len(ft) > _STATE_FULLTEXT_CHARS:
        out["full_text"] = ft[:_STATE_FULLTEXT_CHARS]
    return out


async def _persist_candidates(run_id: int, cands: list, subtopic_id) -> list[dict]:
    """Upsert + stream + collect candidate dicts for indexing."""
    collected: list[dict] = []
    for cand in cands:
        try:
            d = dataclasses.asdict(cand)
        except Exception:
            continue
        d["subtopic_id"] = subtopic_id
        try:
            source_id = await asyncio.to_thread(repositories.upsert_source, run_id, d)
        except Exception:
            continue
        d["id"] = source_id
        emit("source_found", run_id, node="researcher",
             source={
                 "id": source_id,
                 "title": d.get("title"),
                 "url": d.get("url"),
                 "provider": d.get("provider"),
                 "kind": d.get("kind"),
                 "subtopic_id": subtopic_id,
             },
             subtopic_id=subtopic_id)
        emit("log", run_id, node="researcher",
             message=f"  + {d.get('provider') or '?'}: {str(d.get('title') or '(untitled)')[:80]}")
        collected.append(d)
    return collected


async def _snowball(
    run_id: int, seed_ids: list[int], subtopics: list[dict], models: asyncio.Future, scope: Scope
):
    """Expand citations of the seed sources and persist the discovered works."""
    from ...sources import snowball  # local import keeps researcher import-light

    errors: list[str] = []

    # load seed source rows
    seeds: list[dict] = []
    for sid in seed_ids:
        try:
            row = await asyncio.to_thread(repositories.get_source, int(sid))
        except Exception:
            row = None
        if isinstance(row, dict):
            seeds.append(row)
    if not seeds:
        return [], errors

    emit("log", run_id, node="researcher",
         message=f"snowball: expanding citations from {len(seeds)} seed sources")

    try:
        new_cands = await snowball.expand_citations(seeds, scope=scope)
    except Exception as exc:
        return [], [f"researcher: expand_citations failed: {exc}"]
    if not new_cands:
        return [], errors

    try:
        new_cands = dedup_candidates(new_cands)
    except Exception:
        pass

    # attach to the most-relevant subtopic (root / first leaf) or None
    target_subtopic = None
    if subtopics:
        roots = [s for s in subtopics if s.get("parent_id") is None]
        target_subtopic = (roots[0] if roots else subtopics[0]).get("id")

    collected = await _persist_candidates(run_id, new_cands, target_subtopic)
    await asyncio.wait({models})
    await vector_store.index_sources(run_id, collected)

    if collected:
        emit("log", run_id, node="researcher",
             message=f"snowball: {len(collected)} citation sources added",
             count=len(collected))
    # Indexing above consumed the fat dicts; thin copies enter state (see researcher()).
    return [_thin_for_state(d) for d in collected], errors
