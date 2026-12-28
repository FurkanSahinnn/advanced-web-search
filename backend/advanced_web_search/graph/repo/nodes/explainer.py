"""
Explainer node — generate a grounded card per surviving repo (``repo_explainer``).

For each ranked repo, the LLM writes (README + metadata as context): a summary,
the problem it solves, how it solves it, when to use it, a maturity read, and a
"why this repo" rationale vs the intent — in the UI language. Cards are emitted
progressively (``repo_card``) as they complete and persisted (delete-before-
reinsert) so a reopened search shows them.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from ....db import repositories
from ....llm.errors import reraise_blocking
from ....llm.provider import chat_json
from ....utils.aio import gather_or_cancel
from ....utils.text import truncate
from ...events import emit, warn_llm

_README_CONTEXT_CHARS = 3500  # README slice handed to the card LLM
_CARD_FIELDS = ("summary", "problem", "how", "when_to_use", "maturity", "why_relevant")


def _coerce_card(raw: Any) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return {}
    if isinstance(raw, list) and raw and isinstance(raw[0], dict):
        raw = raw[0]
    if not isinstance(raw, dict):
        return {}
    return {k: str(raw.get(k) or "").strip() for k in _CARD_FIELDS}


async def _card_for(repo: dict, *, intent: str, lang_name: str, errors: list[str]) -> dict:
    name = repo.get("full_name") or ""
    readme = truncate(repo.get("readme_excerpt") or "", _README_CONTEXT_CHARS)
    meta = (
        f"repo: {name}\nstars: {repo.get('stars')}\nlanguage: {repo.get('language')}\n"
        f"topics: {', '.join(repo.get('topics') or [])}\nlicense: {repo.get('license')}\n"
        f"description: {repo.get('description') or ''}"
    )
    system = (
        "You explain a GitHub repository to a developer, grounded ONLY in the "
        "provided README + metadata. Be concrete and specific; never invent "
        "features not evidenced. Output STRICT JSON only."
    )
    user = (
        f"USER INTENT:\n{intent}\n\nREPOSITORY METADATA:\n{meta}\n\n"
        f"README (may be truncated):\n{readme or '(no README available)'}\n\n"
        "Return ONLY this JSON object (each value 1-2 sentences):\n"
        '  {"summary": "<what it is>", "problem": "<which problem(s) it solves>", '
        '"how": "<how it solves them>", "when_to_use": "<when to reach for it>", '
        '"maturity": "<maturity/health read>", '
        '"why_relevant": "<why it fits the intent>"}\n\n'
        f"Write every value in {lang_name}. If the README is missing, rely on the "
        "metadata and keep claims cautious. Output the JSON object only, no fences."
    )
    raw: Any = None
    try:
        raw = await chat_json("repo_explainer", [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ])
    except Exception as exc:
        reraise_blocking(exc)
        warn_llm(exc, node="explainer")
        errors.append(f"explainer[{name}]: {exc}")
        raw = None
    fields = _coerce_card(raw)

    return {
        **repo,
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

    async def _one(idx: int, repo: dict) -> None:
        card = await _card_for(repo, intent=intent, lang_name=lang_name, errors=errors)
        card["ord"] = int(repo.get("ord", idx) or idx)
        emit("repo_card", search_id, node="explainer", card=card)
        done[idx] = card

    failure: Exception | None = None
    try:
        await gather_or_cancel(*[_one(i, r) for i, r in enumerate(ranked)])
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
