"""
Comparator node (optional) — a short cross-repo comparison + recommendation.

Self-gating: no-ops unless comparison is enabled AND there are >=2 cards. When
it runs (``repo_explainer`` model), it produces a concise comparison across the
top results and a "for your use case, X is closest because…" recommendation,
emits a ``repo_comparison`` frame, and persists it onto the search.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from ....db import repositories
from ....llm.errors import reraise_blocking
from ....llm.provider import chat_json
from ....utils.text import truncate
from ...events import emit, warn_llm


def _coerce_comparison(raw: Any) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return {}
    if isinstance(raw, list) and raw and isinstance(raw[0], dict):
        raw = raw[0]
    if not isinstance(raw, dict):
        return {}
    return {
        "summary": str(raw.get("summary") or "").strip(),
        "recommendation": str(raw.get("recommendation") or "").strip(),
        "best": str(raw.get("best") or "").strip() or None,
    }


async def comparator(state: dict) -> dict:
    search_id = state["search_id"]
    cards = list(state.get("cards") or [])
    if not state.get("comparison_enabled", True) or len(cards) < 2:
        return {}

    intent = (state.get("intent") or state.get("query") or "").strip()
    ui_language = state.get("ui_language", "tr")
    lang_name = "Turkish" if ui_language == "tr" else "English"
    emit("node_started", search_id, node="comparator", message="Comparing top repos")

    errors: list[str] = []
    top = cards[: min(5, len(cards))]
    lines = [
        f"- {c.get('full_name')} ({c.get('stars')}★, {c.get('language') or 'n/a'}): "
        + truncate(" ".join(str(c.get(k)) for k in (
            "ai_summary", "ai_how", "ai_maturity") if c.get(k)) or c.get("description") or "", 600)
        for c in top
    ]
    system = (
        "You compare candidate GitHub repositories for a user's goal, grounded ONLY "
        "in the provided summaries. Be decisive and specific. Output STRICT JSON only."
    )
    user = (
        f"USER INTENT:\n{intent}\n\nCANDIDATES:\n" + "\n".join(lines) + "\n\n"
        "Return ONLY this JSON object:\n"
        '  {"summary": "<2-3 sentences contrasting the strongest options>", '
        '"recommendation": "<which to reach for and why, referencing the intent>", '
        '"best": "<owner/repo of your top pick>"}\n\n'
        f"Write summary + recommendation in {lang_name}. Output JSON only, no fences."
    )
    raw: Any = None
    try:
        raw = await chat_json("repo_explainer", [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ])
    except Exception as exc:
        reraise_blocking(exc)
        warn_llm(exc, node="comparator")
        errors.append(f"comparator: chat_json failed: {exc}")
        raw = None

    comparison = _coerce_comparison(raw)
    if comparison.get("summary") or comparison.get("recommendation"):
        emit("repo_comparison", search_id, node="comparator", comparison=comparison)
        try:
            await asyncio.to_thread(repositories.update_repo_search, search_id,
                                    comparison=comparison)
        except Exception as exc:
            errors.append(f"comparator: persist failed: {exc}")

    emit("node_finished", search_id, node="comparator")
    out: dict = {"comparison": comparison}
    if errors:
        out["errors"] = errors
    return out
