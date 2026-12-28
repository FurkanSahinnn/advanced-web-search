"""
Explainer node — generate a grounded card per surviving repo (``repo_explainer``).

For each ranked repo, the LLM writes (README + metadata as context): a summary,
the problem it solves, how it solves it, when to use it, a maturity read, and a
"why this repo" rationale vs the intent — in the UI language. A few repos share one
LLM call; repos the answer leaves out are asked about once more. Cards are emitted
progressively (``repo_card``) as they complete and persisted (delete-before-
reinsert) so a reopened search shows them.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from ....db import repositories
from ....llm.errors import reraise_blocking
from ....llm.provider import chat_json
from ....retrieval.evidence import UNTRUSTED_RULE, quote_untrusted
from ....utils.aio import gather_limited
from ....utils.text import truncate
from ...events import emit, warn_llm
from ...nodes.common import as_list, is_local

_README_CONTEXT_CHARS = 3500  # README slice handed to the card LLM
_CARDS_PER_CALL = 4
_CARDS_PER_CALL_LOCAL = 2
_CONCURRENCY = 2
_CARD_FIELDS = ("summary", "problem", "how", "when_to_use", "maturity", "why_relevant")


def _fields(raw: Any) -> dict[str, str]:
    raw = raw if isinstance(raw, dict) else {}
    return {k: str(raw.get(k) or "").strip() for k in _CARD_FIELDS}


async def _explain(repos: list[dict], *, intent: str, lang_name: str) -> dict[int, dict[str, str]]:
    """Card texts by index into ``repos``, from one LLM call. May miss some."""
    blocks = []
    for n, repo in enumerate(repos, 1):
        readme = truncate(repo.get("readme_excerpt") or "", _README_CONTEXT_CHARS)
        blocks.append(
            f"### REPOSITORY {n}: {repo.get('full_name') or ''}\n"
            f"stars: {repo.get('stars')}\nlanguage: {repo.get('language')}\n"
            f"topics: {', '.join(repo.get('topics') or [])}\nlicense: {repo.get('license')}\n"
            f"description: {repo.get('description') or ''}\n"
            f"README (may be truncated):\n{readme or '(no README available)'}"
        )
    raw = await chat_json("repo_explainer", [
        {"role": "system", "content": (
            "You explain GitHub repositories to a developer, grounded ONLY in the README and "
            "metadata of each one. Be concrete and specific; never invent features that are "
            "not evidenced and never mix up the repositories. Output strict JSON only.\n"
            + UNTRUSTED_RULE
        )},
        {"role": "user", "content": (
            f"USER INTENT:\n{intent}\n\n"
            + quote_untrusted("REPOSITORIES", "\n\n".join(blocks))
            + f"\n\nReturn ONLY this JSON object, with one entry for each of the {len(repos)} "
            "repositories (each value 1-2 sentences):\n"
            '  {"cards": [{"repository": <number>, "summary": "<what it is>", '
            '"problem": "<which problem(s) it solves>", "how": "<how it solves them>", '
            '"when_to_use": "<when to reach for it>", "maturity": "<maturity/health read>", '
            '"why_relevant": "<why it fits the intent>"}]}\n\n'
            f"Write every value in {lang_name}. Without a README, rely on the metadata and "
            "keep claims cautious. JSON only, no prose, no code fences."
        )},
    ])
    items = as_list(raw, "cards", "repositories", "items")
    if not items and isinstance(raw, dict):
        items = [raw]
    out: dict[int, dict[str, str]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        number = re.search(r"\d+", str(item.get("repository")))
        index = int(number.group()) - 1 if number else (0 if len(repos) == 1 else -1)
        fields = _fields(item)
        if 0 <= index < len(repos) and any(fields.values()):
            out.setdefault(index, fields)
    return out


def _card(repo: dict, idx: int, fields: dict[str, str]) -> dict:
    return {
        **repo,
        "ord": int(repo.get("ord", idx) or idx),
        "readme_excerpt": truncate(repo.get("readme_excerpt") or "", 4000) or None,
        "ai_summary": fields.get("summary") or (repo.get("description") or None),
        "ai_problem": fields.get("problem") or None,
        "ai_how": fields.get("how") or None,
        "ai_when": fields.get("when_to_use") or None,
        "ai_maturity": fields.get("maturity") or None,
        "why_relevant": fields.get("why_relevant") or None,
    }


async def explainer(state: dict) -> dict:
    search_id = state["search_id"]
    ranked = list(state.get("ranked_repos") or [])
    intent = (state.get("intent") or state.get("query") or "").strip()
    ui_language = state.get("ui_language", "tr")
    lang_name = "Turkish" if ui_language == "tr" else "English"
    emit("node_started", search_id, node="explainer",
         message=f"Writing {len(ranked)} repo cards")

    errors: list[str] = []
    if not ranked:
        emit("node_finished", search_id, node="explainer")
        return {"cards": []}

    done: dict[int, dict] = {}

    async def _batch(indexes: list[int]) -> None:
        for attempt in range(2):
            found: dict[int, dict[str, str]] = {}
            try:
                found = await _explain(
                    [ranked[i] for i in indexes], intent=intent, lang_name=lang_name
                )
            except Exception as exc:
                reraise_blocking(exc)
                warn_llm(exc, node="explainer")
                errors.append(f"explainer: {exc}")
            missing = [i for n, i in enumerate(indexes) if n not in found]
            for n, i in enumerate(indexes):
                if n in found or attempt:
                    done[i] = _card(ranked[i], i, found.get(n, {}))
                    emit("repo_card", search_id, node="explainer", card=done[i])
            indexes = missing
            if not indexes:
                return

    size = _CARDS_PER_CALL_LOCAL if is_local("repo_explainer") else _CARDS_PER_CALL
    order = list(range(len(ranked)))
    failure: Exception | None = None
    try:
        await gather_limited(
            _CONCURRENCY, *(_batch(order[i:i + size]) for i in range(0, len(order), size))
        )
    except Exception as exc:
        errors.append(f"explainer: card generation failed: {exc}")
        failure = exc
    # Repos without an explanation are still useful results.
    results = [(i, done.get(i, r)) for i, r in enumerate(ranked)]

    cards = [c for _, c in sorted(results, key=lambda t: t[1].get("ord", t[0]))]

    # Persist atomically (delete-before-reinsert in ONE tx so a re-run replaces
    # cleanly without a duplicate/wipe interleave window).
    try:
        await asyncio.to_thread(repositories.replace_repo_cards, search_id, cards)
    except Exception as exc:
        errors.append(f"explainer: persist cards failed: {exc}")
    reraise_blocking(failure)

    emit("node_finished", search_id, node="explainer")
    out: dict = {"cards": cards}
    if errors:
        out["errors"] = errors
    return out
