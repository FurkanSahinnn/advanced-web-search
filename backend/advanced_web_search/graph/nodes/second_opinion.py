"""
Second opinion: another model judges the report's claims once more.

It reads the same stored passages as the verifier did and is not told what the
verifier concluded. Its verdicts are kept next to the verifier's (``claim_reviews``)
and never replace them: where the two disagree is what the reader should look at.

``review`` is used by the graph (as a last, optional step of a run) and by the
runner for reports that are already finished. It never raises for a failing model;
the reason ends up in the summary stored with the run.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any, Optional

from ...config import CLOUD_DEFAULTS, depth_preset
from ...db import repositories
from ...llm import agent_cli, provider, vault
from ...llm.errors import LLMError, from_exception
from ...llm.model_ids import is_cli, parse_cli
from ..events import emit
from ..run_manager import load_json
from .common import is_local
from .verifier import (
    _BATCH,
    _BATCH_LOCAL,
    _GROUNDED_VERDICTS,
    _SUPPORTIVENESS,
    _judge,
    _match_passages,
    _Pair,
    _select_pairs,
)

log = logging.getLogger("advanced_web_search.runs")

STOPPED = "The second opinion was stopped before it was finished."
NONE_AVAILABLE = (
    "No model of another vendor is available for a second opinion. Add an API key, sign in "
    "to another CLI or choose a model yourself."
)
# A CLI that was not asked yet is started to find out whether it is signed in.
_PROBE_WAIT = 25.0
Publish = Callable[[dict], None]


# --------------------------------------------------------------------------- #
# Choosing the model
# --------------------------------------------------------------------------- #

# Who made a model, by its name; the service it is called through says little (Groq
# and OpenCode offer models of many vendors).
_VENDORS = (
    ("anthropic", ("claude",)), ("openai", ("gpt", "codex", "openai/o", "chatgpt")),
    ("google", ("gemini", "gemma")), ("meta", ("llama",)), ("alibaba", ("qwen", "qwq")),
    ("mistral", ("mistral", "mixtral", "codestral")), ("deepseek", ("deepseek",)),
    ("xai", ("grok",)),
)
_CLI_VENDORS = {"claude": "anthropic", "codex": "openai"}


def vendor_of(model: str) -> str:
    """The vendor of a model id; for unknown models something no other id shares."""
    if cli := parse_cli(model):
        if cli.cli in _CLI_VENDORS:
            return _CLI_VENDORS[cli.cli]
        model = cli.model
    name = model.lower().removeprefix("ollama_chat/").removeprefix("ollama/")
    for vendor, marks in _VENDORS:
        if any(mark in name for mark in marks):
            return vendor
    return name.partition("/")[0] if name.partition("/")[0] in CLOUD_DEFAULTS else name


async def _candidates(writer: str) -> list[str]:
    """Models that could be used right now, the preferred ones first."""
    cloud = [CLOUD_DEFAULTS[p] for p in vault.available_cloud_providers()]
    clis: list[str] = []
    for info in await agent_cli.status.get_all(wait=_PROBE_WAIT):
        if info["state"] == "ready":
            clis.append(info["presets"]["balanced"]["verifier"])
            if info["id"] == "opencode":
                clis += [f"cli/opencode/{m['id']}" for m in info["models"]]
    # Whoever writes with a subscription should not be billed for API calls unasked.
    out = clis + cloud if is_cli(writer) else cloud + clis
    if custom := provider._custom_model_id():
        out.append(custom)
    if provider.local_llm_enabled():
        out += [f"ollama_chat/{name}" for name in await provider.ollama_models()
                if "embed" not in name]
    return out


async def choose_model(writer: str) -> Optional[str]:
    """A usable model of another vendor than ``writer``, or None."""
    vendor = vendor_of(writer)
    for model in await _candidates(writer):
        cli = parse_cli(model)
        if cli is not None and cli.model == "default" and cli.cli not in _CLI_VENDORS:
            continue  # nobody knows which vendor that would be
        if vendor_of(model) != vendor:
            return model
    return None


def writer_model() -> str:
    """The model that writes the report in this context."""
    return provider.resolve("synthesizer")


# --------------------------------------------------------------------------- #
# Comparing verdicts
# --------------------------------------------------------------------------- #

def primary_verdict(claim: dict) -> Optional[str]:
    """The verifier's verdict on a claim: the best one among its citations."""
    found = [c["support"] for c in claim.get("citations") or [] if c.get("support") in _SUPPORTIVENESS]
    return max(found, key=_SUPPORTIVENESS.__getitem__) if found else None


def is_split(first: Optional[str], second: Optional[str]) -> Optional[bool]:
    """Whether two verdicts contradict each other; None when one of them says nothing."""
    if {first, second} & {None, "unverifiable"}:
        return None
    return (first in _GROUNDED_VERDICTS) != (second in _GROUNDED_VERDICTS)


def new_summary(model: str) -> dict:
    return {"model": model, "status": "running", "checked": 0, "agreed": 0, "disagreed": 0,
            "error": None}


# --------------------------------------------------------------------------- #
# The review
# --------------------------------------------------------------------------- #

class _Calls:
    """The review's own limit; same interface as ``CallBudget``.

    It is counted apart from the run's budget: the user asked for it explicitly, and a
    run that used its budget up needs it no less.
    """

    def __init__(self, limit: int) -> None:
        self.limit, self.spent = limit, 0

    def spend(self, calls: int = 1) -> None:
        self.spent += calls

    def allow(self, calls: int = 1, *, keep_essential: bool = True) -> bool:
        if self.spent + calls > self.limit:
            return False
        self.spent += calls
        return True


def max_calls(depth: Any, model: str = "") -> int:
    """How many calls a review makes at most: every batch once, and one to ask again."""
    size = _BATCH_LOCAL if model and is_local(model) else _BATCH
    return -(-int(depth_preset(depth)["max_citations"]) // size) + 1


def started_frame(run_id: int, model: str, depth: Any, claims: list[dict]) -> dict:
    cited = sum(1 for cl in claims if cl["citations"])
    total = min(cited, int(depth_preset(depth)["max_citations"]))
    return {"type": "second_opinion_started", "run_id": run_id, "node": "second_opinion",
            "data": {"model": model, "total": total}}


async def review(
    run_id: int, model: str, *, depth: Any, publish: Publish, announced: bool = False
) -> dict:
    """Let ``model`` judge the claims of a run; returns the stored summary.

    ``announced``: the caller has published the ``started_frame`` already.
    """
    row = await asyncio.to_thread(repositories.get_run, run_id) or {}
    before = load_json(row.get("second_opinion"))
    summary = new_summary(model)
    calls = _Calls(max_calls(depth, model))

    def _frame(type: str, **data: Any) -> None:
        publish({"type": type, "run_id": run_id, "node": "second_opinion", "data": data})

    async def _store() -> None:
        # What these calls cost is part of the run's total; the estimate for new runs
        # has to tell it apart.
        used = int(before.get("calls") or 0) + calls.spent
        await asyncio.to_thread(repositories.set_second_opinion, run_id, {**summary, "calls": used})

    await _store()
    try:
        claims = await asyncio.to_thread(repositories.get_claims, run_id)
        if not announced:
            publish(started_frame(run_id, model, depth, claims))
        await _judge_claims(claims, model, depth, calls, summary, _frame)
        summary["status"] = "done"
    except asyncio.CancelledError:
        summary.update(status="error", error=STOPPED)
        await _store()
        raise
    except Exception as exc:
        if not isinstance(exc, LLMError):
            log.exception("the second opinion on run %s failed", run_id)
        summary.update(status="error", error=from_exception(exc).message)
    await _store()
    _frame("second_opinion_finished",
           **{k: summary[k] for k in ("model", "checked", "agreed", "disagreed", "error")})
    return summary


async def _judge_claims(
    claims: list[dict], model: str, depth: Any, calls: _Calls, summary: dict,
    frame: Callable[..., None],
) -> None:
    sources: dict[Any, dict] = {}
    for source_id in {c["source_id"] for cl in claims for c in cl["citations"]}:
        sources[source_id] = await asyncio.to_thread(repositories.get_source, source_id) or {}
    pairs = _select_pairs(claims, sources, int(depth_preset(depth)["max_citations"]))
    order = {cl["id"]: i for i, cl in enumerate(claims)}
    # All citations of a claim in one batch, so that its verdict is ready early.
    pairs.sort(key=lambda p: order[p.claim["id"]])
    by_claim: dict[Any, list[_Pair]] = {}
    for p in pairs:
        by_claim.setdefault(p.claim["id"], []).append(p)
    if not pairs:
        raise LLMError("bad_request", "The report has no cited claims to check.")

    await _match_passages(pairs)
    for p in pairs:
        if p.passages:
            p.verdict = None  # a low similarity is the verifier's shortcut, not an opinion

    reported: set[Any] = set()

    async def _report() -> None:
        for claim_id, group in by_claim.items():
            if claim_id in reported or any(p.verdict is None for p in group):
                continue
            await _save(claim_id, group)

    async def _save(claim_id: Any, group: list[_Pair]) -> None:
        judged = [p for p in group if p.verdict is not None]
        if not judged:
            return
        reported.add(claim_id)
        best = max(judged, key=lambda p: _SUPPORTIVENESS[p.verdict or ""])
        verdict = best.verdict or ""
        await asyncio.to_thread(
            repositories.save_claim_review, claim_id, model, verdict, best.reason)
        if verdict != "unverifiable":
            summary["checked"] += 1
            split = is_split(primary_verdict(best.claim), verdict)
            if split is not None:
                summary["disagreed" if split else "agreed"] += 1
        frame("claim_review", claim_id=claim_id, model=model, verdict=verdict,
              rationale=best.reason)

    await _report()  # claims without any stored text
    if any(p.verdict is None for p in pairs):
        failure = await _judge(
            pairs, calls, role_or_model=model, second_opinion=True, progress=_report)
        for claim_id, group in by_claim.items():
            if claim_id not in reported:
                await _save(claim_id, group)
        if not summary["checked"]:
            raise failure or LLMError("server", "The model gave no usable answer.")


async def second_opinion(state: dict) -> dict:
    """Graph step after the verification; does nothing unless the user asked for it."""
    wanted = state.get("second_opinion") or {}
    if not wanted.get("enabled"):
        return {}
    run_id = state["run_id"]

    def _publish(frame: dict) -> None:
        emit(frame["type"], run_id, node=frame["node"], **frame["data"])

    model = wanted.get("model")
    try:
        model = model or await choose_model(writer_model())
        if model:
            await review(run_id, model, depth=state.get("depth"), publish=_publish)
            return {}
        summary = {**new_summary(""), "status": "error", "error": NONE_AVAILABLE}
        await asyncio.to_thread(repositories.set_second_opinion, run_id, summary)
        _publish({"type": "second_opinion_finished", "node": "second_opinion", "data": {
            k: v for k, v in summary.items() if k != "status"}})
    except Exception:
        # The report is finished; nothing that goes wrong here may take it away.
        log.exception("the second opinion on run %s failed", run_id)
    return {}

