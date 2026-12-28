"""
Verifier node — adversarial citation check (liveness + claim entailment).

Two independent verdicts per citation, kept distinct:

  * LIVENESS (`verified` / `dead_link`): is the cited page still there? DOI-backed
    sources count as alive. A site that blocks bots or times out proves nothing, so
    such a link is neither verified nor dead.
  * ENTAILMENT (`support` / `support_score`): does the cited source's text actually
    back the claim? Embeddings pick the best-matching passages (and short-circuit
    clearly off-topic citations), then an LLM judges the pairs in batches and pulls
    a supporting quote. Claims that no source backed get one second look with more
    text and, on the deeper presets, a stronger model. Sources without any text are
    honestly 'unverifiable'.

When a material share of the claims fails, the report is rewritten ONCE: without the
dead sources, and after another search where sources did not back a claim.
"""

from __future__ import annotations

import asyncio
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlsplit

from ...config import depth_preset, get_settings
from ...db import repositories
from ...embeddings import embedder, reranker
from ...llm.errors import reraise_blocking
from ...llm.provider import chat_json, escalate, resolve
from ...retrieval.evidence import UNTRUSTED_RULE, clean_excerpt, quote_untrusted
from ...utils.aio import gather_limited
from ...utils.http import check_link, fetch_text
from ...utils.text import clean_text, extract_main_text, fold_text, join_texts, truncate
from ..events import emit, warn_llm
from .common import CallBudget, as_list, is_local, traced

# At most this many sources without stored text get a live full-text fetch during
# verification, so a report full of unverifiable citations can't fan out an
# unbounded number of network calls in one pass.
_MAX_FULLTEXT_FETCH = 6
_FULLTEXT_FETCH_CHARS = 8000
_NET_CONCURRENCY = 8
# Below this claim<->best-passage cosine, the source plainly does not address the
# claim — mark unsupported without spending an LLM call (the prefilter half of
# the hybrid). Only applied when a real embedding similarity was available.
_LOW_SIM = 0.15
_MAX_PASSAGES = 30  # enough for the longest stored text
_PASSAGE_CHARS = 600
_QUOTE_CHARS = 280
_REASON_CHARS = 400
# Claim/source pairs judged per LLM call.
_BATCH = 10
_BATCH_LOCAL = 5
_BATCH_CONCURRENCY = 2
_MAX_SECOND_LOOK = 10
# A rewrite costs as much as the report did, so a few weak claims do not trigger it;
# they are shown as unsupported instead.
_REWRITE_SHARE = 0.25
# Cap how many under-supported subtopics one verifier pass sends back for
# re-research, so a weak report can't fan out an unbounded extra round.
_MAX_RERESEARCH = 3

# How supportive each entailment verdict is (higher = better backs the claim).
# A claim's grounding = the BEST verdict across its citations: it is "grounded"
# when at least one source supports or partly supports it.
_SUPPORTIVENESS = {"supported": 3, "partial": 2, "unverifiable": 1, "unsupported": 0}
_GROUNDED_VERDICTS = {"supported", "partial"}
_GRADES = ("supported", "partial", "unsupported")


def _claim_grounding(claim_support: dict[Any, list[str]]) -> tuple[dict[str, int], Optional[float]]:
    """Reduce per-claim citation verdicts into a grounding breakdown.

    `claim_support` maps claim id -> the entailment verdicts of its citations.
    Each claim is scored by its BEST (most supportive) verdict. Returns
    (breakdown, grounded_share) where breakdown counts claims per best-verdict
    plus `graded`/`grounded` totals, and grounded_share = grounded / graded
    (None when no claim had a checkable verdict).
    """
    counts = {"supported": 0, "partial": 0, "unsupported": 0, "unverifiable": 0}
    graded = 0
    grounded = 0
    for verdicts in claim_support.values():
        ranked = [v for v in verdicts if v in _SUPPORTIVENESS]
        if not ranked:
            continue
        best = max(ranked, key=lambda v: _SUPPORTIVENESS[v])
        counts[best] += 1
        graded += 1
        if best in _GROUNDED_VERDICTS:
            grounded += 1
    if graded == 0:
        return {**counts, "graded": 0, "grounded": 0, "share": 0.0}, None
    share = round(grounded / graded, 4)
    return {**counts, "graded": graded, "grounded": grounded, "share": share}, share


def _host_of(url: Optional[str]) -> str:
    if not url:
        return ""
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


async def _quality_scorecard(
    *,
    claims: list[dict],
    ranked_sources: list[dict],
    grounded_share: Optional[float],
    report_markdown: str,
    root_query: str,
    reranker_degraded: bool,
) -> dict:
    """Reference-free, mostly-arithmetic quality scorecard for one run.

    A glanceable self-assessment (NOT a certification) over data the run already
    has — RAG-triad / RACE-FACT flavored:
      groundedness        share of claims their cited sources entail (= certainty)
      citation_precision  kept sources actually cited / kept sources
      citation_coverage   claims carrying >=1 citation / claims
      answer_relevance    cosine(report, root question) — one local embed pass
      source_diversity    unique domains / kept sources (echo-chamber inverse)
      reranker_degraded   whether the dominant relevance signal collapsed
      embeddings_degraded answer_relevance couldn't be computed (no embedder);
                          it is then excluded from `overall`, not counted as 0
    Never raises; missing inputs degrade a metric to 0, except answer_relevance (None).
    """
    kept_ids = {s.get("id") for s in ranked_sources if s.get("id") is not None}
    cited_ids: set = set()
    claims_with_cites = 0
    for cl in claims or []:
        cits = cl.get("citations") or []
        if cits:
            claims_with_cites += 1
        for c in cits:
            sid = c.get("source_id")
            if sid is not None:
                cited_ids.add(sid)

    n_kept = len(kept_ids)
    n_claims = len(claims or [])
    precision = round(len(cited_ids & kept_ids) / n_kept, 4) if n_kept else 0.0
    coverage = round(claims_with_cites / n_claims, 4) if n_claims else 0.0

    hosts = {h for s in ranked_sources if (h := _host_of(s.get("url")))}
    diversity = round(min(1.0, len(hosts) / n_kept), 4) if n_kept else 0.0

    qv: list[float] = []
    rv: list[float] = []
    try:
        if report_markdown and root_query:
            qv = await embedder.aembed_query(root_query)
            rv = await embedder.aembed_query(report_markdown[:4000])
    except Exception:
        qv, rv = [], []
    embeddings_degraded = not (qv and rv)
    relevance = None if embeddings_degraded else round(max(0.0, min(1.0, _cosine(qv, rv))), 4)

    groundedness = round(grounded_share, 4) if grounded_share is not None else 0.0
    # Answer relevance can't be measured without an embedder; EXCLUDE it from the
    # mean rather than averaging in a false 0 that would unfairly drag `overall`
    # down on a no-embeddings machine (the UI shows it as N/A instead).
    metrics = [groundedness, precision, coverage, diversity]
    if relevance is not None:
        metrics.append(relevance)
    overall = round(sum(metrics) / len(metrics), 4)
    if reranker_degraded:
        overall = round(overall * 0.9, 4)  # mild penalty: relevance ranking was degraded
    return {
        "groundedness": groundedness,
        "citation_precision": precision,
        "citation_coverage": coverage,
        "answer_relevance": relevance,
        "source_diversity": diversity,
        "reranker_degraded": bool(reranker_degraded),
        "embeddings_degraded": bool(embeddings_degraded),
        "overall": overall,
    }


# Sentences (also in scripts that do not put a space after them) and lines.
_PIECE_END = re.compile(r"(?<=[.!?]\s)|(?<=[。！？])|(?<=\n)")


def _passages(text: str) -> list[str]:
    """Split source text into passages of at most ``_PASSAGE_CHARS``.

    Short paragraphs share a passage. One passage each would use up ``_MAX_PASSAGES``
    on the first lines of a page, and claims from the rest would look unsupported.
    """
    out: list[str] = []
    cur = ""

    def _flush() -> None:
        nonlocal cur
        if cur.strip():
            out.append(cur.strip())
        cur = ""

    for piece in _PIECE_END.split((text or "").strip()):
        if len(cur) + len(piece) > _PASSAGE_CHARS or (
            cur.endswith("\n") and len(cur) >= _PASSAGE_CHARS // 2
        ):
            _flush()
        while len(piece) > _PASSAGE_CHARS:  # no sentence end in sight
            cut = piece.rfind(" ", _PASSAGE_CHARS // 2, _PASSAGE_CHARS) + 1 or _PASSAGE_CHARS
            out.append(piece[:cut].strip())
            piece = piece[cut:]
        cur += piece
    _flush()
    return out[:_MAX_PASSAGES]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


@dataclass
class _Pair:
    """One citation of one claim, and what the checks found out about it."""

    id: str
    claim: dict
    citation: dict
    source: dict
    passages: list[str] = field(default_factory=list)  # best match first
    score: Optional[float] = None
    verdict: Optional[str] = None
    quote: str = ""
    reason: str = ""  # only asked for by a second opinion


def _select_pairs(claims: list[dict], sources: dict[Any, dict], limit: int) -> list[_Pair]:
    """Citations to check: the first of every claim, then the second, and so on."""
    pairs: list[_Pair] = []
    turn = 0
    while True:
        row = [(cl, cl["citations"][turn]) for cl in claims if len(cl.get("citations") or []) > turn]
        if not row or len(pairs) >= limit:
            return pairs[:limit]
        for cl, cit in row:
            source = sources.setdefault(cit.get("source_id"), {})
            pairs.append(_Pair(f"p{len(pairs) + 1}", cl, cit, source))
        turn += 1


async def _link_state(source: dict) -> str:
    """"alive", "dead" or "unknown"."""
    if str(source.get("canonical_id") or "").startswith("doi:"):
        return "alive"
    if not source.get("url"):
        return "unknown"
    return await check_link(source["url"])


async def _load_text(source: dict, run_id: int) -> None:
    """Fetch the page of a source that has no text yet, and store it."""
    try:
        html = await fetch_text(source["url"])
        body = await asyncio.to_thread(extract_main_text, html, source["url"]) if html else ""
        if len(body) > 200:
            source["full_text"] = body[:_FULLTEXT_FETCH_CHARS]
            await asyncio.to_thread(
                repositories.set_source_fulltext, source["id"], source["full_text"]
            )
            emit("log", run_id, node="verifier",
                 message=f"fulltext fetch source {source['id']} -> ok ({len(body)} chars)")
    except Exception:
        pass


async def _match_passages(pairs: list[_Pair]) -> None:
    """Order each pair's passages by how well they match its claim, and score the best."""
    texts = {
        id(p.source): _passages(join_texts(p.source.get("abstract"), p.source.get("full_text")))
        for p in pairs
    }
    every = list(dict.fromkeys(t for passages in texts.values() for t in passages))
    vectors: dict[str, list[float]] = {}
    claim_vectors: dict[str, list[float]] = {}
    try:
        vectors = dict(zip(every, await embedder.aembed_texts(every))) if every else {}
        if vectors:
            for text in dict.fromkeys(p.claim["text"] for p in pairs):
                claim_vectors[text] = await embedder.aembed_query(text)
    except Exception:
        vectors = {}
    for p in pairs:
        passages = texts[id(p.source)]
        if not passages:
            # No source text to check against — be honest, do not guess.
            p.verdict = "unverifiable"
            continue
        claim_vec = claim_vectors.get(p.claim["text"]) or []
        by_meaning = any(claim_vec) and all(t in vectors for t in passages)
        if by_meaning:
            scores = [_cosine(claim_vec, vectors[t]) for t in passages]
        else:
            scores = reranker.lexical_scores(p.claim["text"], passages)
        order = sorted(range(len(passages)), key=lambda i: scores[i], reverse=True)
        p.passages = [passages[i] for i in order]
        p.score = round(float(scores[order[0]]), 4)
        if by_meaning and p.score < _LOW_SIM:
            p.verdict = "unsupported"  # clearly off-topic, no LLM needed


def _checked_quote(quote: Any, pair: _Pair) -> str:
    """The model's quote if the source really says it, else the best passage."""
    quote = " ".join(str(quote or "").split()).strip("\"'“”„«» ")
    text = " ".join(" ".join(pair.passages).split())
    if len(quote) >= 12 and fold_text(quote) in fold_text(text):
        return quote[:_QUOTE_CHARS]
    return pair.passages[0][:_QUOTE_CHARS]


async def _judge_batch(
    pairs: list[_Pair], *, role_or_model: str = "verifier", passages: int = 2,
    second_opinion: bool = False,
) -> dict[str, tuple[str, str, str]]:
    """One LLM call judging several pairs: {pair id: (verdict, quote, reason)}.

    Pairs the model left out or answered unusably are missing from the result. A
    ``second_opinion`` also gives a reason, and comes from exactly this model.
    """
    reason = ', "reason": "<one short sentence, in the language of the claim>"' if second_opinion else ""
    options = {"exact": True} if second_opinion else {}
    items = "\n\n".join(
        f"{p.id}\nCLAIM: {p.claim['text']}\nSOURCE PASSAGE: "
        + "\n[...]\n".join(clean_excerpt(t, _PASSAGE_CHARS + 100) for t in p.passages[:passages])
        for p in pairs
    )
    raw = await chat_json(role_or_model, [
        {"role": "system", "content": (
            "You judge for each item whether its SOURCE PASSAGE supports a CLAIM. Decide ONLY "
            "from the passage of that item, never from outside knowledge or from another item. "
            "Claim and passage may be in different languages. Output strict JSON only.\n"
            + UNTRUSTED_RULE
        )},
        {"role": "user", "content": (
            f"{quote_untrusted('ITEMS', items)}\n\n"
            'Return ONLY JSON: {"results": [{"id": "p1", "verdict": '
            '"supported"|"partial"|"unsupported", "quote": "<short verbatim quote from the '
            f'passage that backs the claim, or empty string>"{reason}}}]}}\n'
            f"Give exactly one result for each of these ids: {', '.join(p.id for p in pairs)}.\n"
            "- supported: the passage clearly states or directly implies the claim.\n"
            "- partial: the passage is related and partly backs it, but not fully.\n"
            "- unsupported: the passage does not back the claim, or contradicts it."
        )},
    ], **options)
    wanted = {p.id: p for p in pairs}
    out: dict[str, tuple[str, str, str]] = {}
    for item in as_list(raw, "results", "items", "verdicts"):
        if not isinstance(item, dict):
            continue
        number = re.search(r"\d+", str(item.get("id")))
        pair = wanted.get(f"p{int(number.group())}") if number else None
        verdict = str(item.get("verdict") or "").strip().lower()
        if pair and pair.id not in out and verdict in _GRADES:
            out[pair.id] = (verdict, _checked_quote(item.get("quote"), pair),
                            truncate(clean_text(str(item.get("reason") or "")), _REASON_CHARS))
    return out


async def _judge(
    pairs: list[_Pair], budget: CallBudget, *, role_or_model: str = "verifier",
    second_opinion: bool = False, progress: Callable[[], Awaitable[None]] | None = None,
) -> Optional[Exception]:
    """Set the verdict of every pair that needs the LLM; ask again once for missing ones.

    ``progress`` is awaited after each batch. Returns the last failure that was survived.
    """
    size = _BATCH_LOCAL if is_local(role_or_model) else _BATCH
    todo = [p for p in pairs if p.verdict is None]
    failure: Optional[Exception] = None

    async def _one(batch: list[_Pair]) -> None:
        found = await _judge_batch(
            batch, role_or_model=role_or_model, second_opinion=second_opinion)
        for p in batch:
            if p.id in found:
                p.verdict, p.quote, p.reason = found[p.id]
        if progress is not None:
            await progress()

    for attempt in range(2):
        batches = [todo[i:i + size] for i in range(0, len(todo), size)]
        allowed = []
        for i, batch in enumerate(batches):
            if attempt == 0 and i == 0:
                budget.spend()  # a report nobody checked at all is worse than one call more
            elif not budget.allow(keep_essential=False):
                break
            allowed.append(batch)
        results = await gather_limited(
            _BATCH_CONCURRENCY, *(_one(b) for b in allowed), return_exceptions=True
        )
        for res in results:
            if isinstance(res, BaseException):
                reraise_blocking(res)
                warn_llm(res, node="verifier")
                failure = res
        todo = [p for p in todo if p.verdict is None]
        if not todo or len(allowed) < len(batches):
            break
    return failure


async def _second_look(
    run_id: int, pairs: list[_Pair], budget: CallBudget, escalation: bool
) -> None:
    """Judge the claims that no source backed once more, with more of the text.

    A judge is most error-prone exactly when it rejects a claim. The new verdict is
    adopted only if it is MORE supportive, so this rescues false negatives and never
    downgrades.
    """
    rejected = _claims_with_best(pairs, "unsupported")
    contested = [p for p in pairs if p.claim["id"] in rejected and p.passages][:_MAX_SECOND_LOOK]
    if not contested or not budget.allow(keep_essential=False):
        return
    model = "verifier"
    if escalation and escalate("verifier") != resolve("verifier"):
        model = escalate("verifier")
    emit("log", run_id, node="verifier",
         message=f"second look at {len(contested)} unsupported citation(s)")
    try:
        found = await _judge_batch(contested, role_or_model=model, passages=4)
    except Exception as exc:
        # The stronger model may be missing or not allowed; the run does not need it.
        if model == "verifier":
            reraise_blocking(exc)
        warn_llm(exc, node="verifier", note="The second check was skipped.")
        return
    for p in contested:
        verdict, quote, _ = found.get(p.id, ("unsupported", "", ""))
        if _SUPPORTIVENESS[verdict] > _SUPPORTIVENESS["unsupported"]:
            p.verdict, p.quote = verdict, quote


def _claims_with_best(pairs: list[_Pair], verdict: str) -> set[Any]:
    """Ids of the claims whose most supportive verdict is ``verdict``."""
    best: dict[Any, str] = {}
    for p in pairs:
        if p.verdict:
            known = best.get(p.claim["id"])
            if known is None or _SUPPORTIVENESS[p.verdict] > _SUPPORTIVENESS[known]:
                best[p.claim["id"]] = p.verdict
    return {cid for cid, v in best.items() if v == verdict}


@traced("verifier")
async def verifier(state: dict) -> dict:
    run_id = state["run_id"]
    emit("node_started", run_id, node="verifier", message="Verifying citations")

    iteration = int(state.get("verifier_iteration", 0))
    may_rewrite = iteration < min(1, int(get_settings().verifier_max_iterations))
    preset = depth_preset(state.get("depth"))
    budget = CallBudget(state, "verifier")
    errors: list[str] = []
    notes: list[dict] = []

    try:
        claims = await asyncio.to_thread(repositories.get_claims, run_id)
    except Exception as exc:
        errors.append(f"verifier: get_claims failed: {exc}")
        claims = []

    # --- which citations to check, and their stored sources ---
    sources: dict[Any, dict] = {}
    for source_id in {c.get("source_id") for cl in claims for c in cl.get("citations") or []}:
        try:
            sources[source_id] = await asyncio.to_thread(repositories.get_source, source_id) or {}
        except Exception as exc:
            errors.append(f"verifier: loading source {source_id} failed: {exc}")
    pairs = _select_pairs(claims, sources, int(preset["max_citations"]))
    checked_ids = list(dict.fromkeys(p.citation.get("source_id") for p in pairs))

    # --- liveness (is the page still there?) ---
    states = await gather_limited(
        _NET_CONCURRENCY, *(_link_state(sources[sid]) for sid in checked_ids),
        return_exceptions=True,
    )
    links = {
        sid: state if isinstance(state, str) else "unknown"
        for sid, state in zip(checked_ids, states)
    }
    for sid, link in links.items():
        name = sources[sid].get("url") or sources[sid].get("canonical_id") or f"source {sid}"
        emit("log", run_id, node="verifier", message=f"verify {name} -> {link}")

    # --- entailment (does the source back the claim?) ---
    # No stored text would force an honest 'unverifiable'. Before giving up, try a
    # bounded number of live fetches (SSRF-guarded by fetch_text; stored for later).
    no_text = [
        src for sid in checked_ids
        if (src := sources[sid]).get("url") and links[sid] != "dead"
        and not (src.get("full_text") or src.get("abstract"))
    ]
    await gather_limited(
        _NET_CONCURRENCY, *(_load_text(src, run_id) for src in no_text[:_MAX_FULLTEXT_FETCH])
    )
    if pairs:
        await _match_passages(pairs)
        await _judge(pairs, budget)
        if preset["second_look"]:
            await _second_look(run_id, pairs, budget, bool(preset["verifier_escalation"]))

    claim_support: dict[Any, list[str]] = {}
    for p in pairs:
        source_id = p.citation.get("source_id")
        link = links[source_id]
        if p.verdict:
            claim_support.setdefault(p.claim["id"], []).append(p.verdict)
        try:
            await asyncio.to_thread(
                repositories.update_citation_verdict, p.citation["id"],
                verified=link == "alive", dead_link=link == "dead",
                support=p.verdict, support_score=p.score, quote=p.quote or None,
            )
        except Exception as exc:
            errors.append(f"verifier: saving a verdict failed: {exc}")
        emit("citation_verified", run_id, node="verifier",
             source_id=source_id, verified=link == "alive", dead_link=link == "dead",
             link_state=link, stance=p.citation.get("stance", "supporting"),
             support=p.verdict, support_score=p.score)

    # --- claims that cannot stand as they are ---
    checked_claims = {p.claim["id"]: p.claim for p in pairs}
    dead_claims = {
        cid for cid in checked_claims
        if all(links[p.citation.get("source_id")] == "dead" for p in pairs if p.claim["id"] == cid)
    }
    unsupported = _claims_with_best(pairs, "unsupported") - dead_claims
    for cid in dead_claims | unsupported:
        try:
            await asyncio.to_thread(repositories.set_claim_status, cid, "unsupported")
        except Exception:
            pass

    # --- fold entailment back into the report: grounding-weighted certainty ---
    # The synthesizer saved `certainty` as the avg retrieval SCORE of cited
    # sources — which says nothing about whether those sources actually back the
    # claims. Rewrite it to the share of claims whose cited source text entails
    # them (the verdicts we just computed), and persist the per-verdict breakdown
    # so the report can show how well-grounded it is, not just how well-retrieved.
    grounding, grounded_share = _claim_grounding(claim_support)
    if grounded_share is not None:
        try:
            await asyncio.to_thread(
                repositories.update_report_grounding, run_id, grounded_share, grounding
            )
        except Exception as exc:
            errors.append(f"verifier: grounding persist failed: {exc}")
        emit("report_grounding", run_id, node="verifier",
             certainty=grounded_share, grounding=grounding)
        emit("log", run_id, node="verifier",
             message=f"grounding: {grounding['grounded']}/{grounding['graded']} claims "
                     f"backed by sources ({int(grounded_share * 100)}%)")

    # --- reference-free quality scorecard (persisted onto the report row) ---
    # A compact, glanceable self-assessment over what the run already produced.
    # Computed every pass (post-verification, so groundedness is real) and
    # persisted independently of the grounding block above.
    try:
        scorecard = await _quality_scorecard(
            claims=claims,
            ranked_sources=list(state.get("ranked_sources") or []),
            grounded_share=grounded_share,
            report_markdown=str(state.get("report_markdown") or ""),
            root_query=str(state.get("root_query") or ""),
            reranker_degraded=bool(state.get("reranker_degraded")),
        )
        await asyncio.to_thread(repositories.update_report_quality, run_id, scorecard)
        emit("report_quality", run_id, node="verifier", quality=scorecard)
        relevance = scorecard["answer_relevance"]
        emit("log", run_id, node="verifier",
             message=f"quality: overall {int(scorecard['overall'] * 100)}% "
                     f"(precision {int(scorecard['citation_precision'] * 100)}%, "
                     f"coverage {int(scorecard['citation_coverage'] * 100)}%, "
                     f"relevance {'not measured' if relevance is None else f'{int(relevance * 100)}%'})")
    except Exception as exc:
        errors.append(f"verifier: quality scorecard failed: {exc}")

    # --- rewrite once? ---
    # Claims whose sources actively fail to back them (not merely 'unverifiable') are
    # the strongest signal that the report asserts too much. Their sub-questions go back
    # to the researcher for evidence that confirms or refutes them; claims that only
    # lost their pages are rewritten from the sources that remain.
    failed = len(dead_claims) + len(unsupported)
    material = (
        failed >= _REWRITE_SHARE * len(checked_claims)
        and (failed >= 2 or failed == len(checked_claims))
    )
    languages = max(1, len(state.get("report_languages") or []))
    rewrite = bool(
        failed and material and may_rewrite
        and budget.fits(languages + 2, keep_essential=False)
    )
    reresearch: list[int] = []
    if rewrite:
        for cid in sorted(dead_claims):
            notes.append(_note(
                checked_claims[cid], "all_citations_dead",
                "The pages cited for this claim no longer exist. Support it with another "
                "listed source or leave it out",
            ))
        for cid in sorted(unsupported):
            claim = checked_claims[cid]
            sid = claim.get("subtopic_id")
            if isinstance(sid, int) and sid not in reresearch and len(reresearch) < _MAX_RERESEARCH:
                reresearch.append(sid)
            notes.append(_note(
                claim, "sources_do_not_support",
                "The sources cited for this claim do not support it. Look for sources that "
                "directly confirm or refute it",
            ))

    dead_ids = {sid for sid, link in links.items() if link == "dead"}
    out: dict = {
        "verifier_iteration": iteration + 1,
        "verifier_fatal": rewrite and not reresearch,
        "verifier_needs_evidence": bool(reresearch),
        "verifier_notes": notes,
        "dead_source_ids": sorted(dead_ids | set(state.get("dead_source_ids") or [])),
        "llm_calls": budget.spent,
    }
    if rewrite:
        emit("log", run_id, node="verifier",
             message=f"rewriting the report: {len(dead_claims)} claim(s) lost their sources, "
                     f"{len(unsupported)} are not backed by theirs")
    if reresearch:
        out["reresearch_subtopic_ids"] = reresearch
        out["reresearched_subtopic_ids"] = reresearch
    if errors:
        out["errors"] = errors
    return out


def _note(claim: dict, issue: str, advice: str) -> dict:
    text = str(claim.get("text") or "")
    return {
        "claim_id": claim.get("id"), "issue": issue, "subtopic_id": claim.get("subtopic_id"),
        "text": text[:200], "reflection": f'{advice}: "{text[:140]}".',
    }
