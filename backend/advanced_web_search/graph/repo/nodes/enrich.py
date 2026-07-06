"""
Enrich node — README + full metadata + the momentum signal for the top-K.

For the most-starred ``enrich_top_k`` candidates: fetch the README (truncated
for LLM context) and, when the search payload was thin, fuller metadata.
Computes the star-momentum signal (Tier-2 velocity from snapshot history when
available, else the Tier-1 stars/age proxy) and lazily records a throttled star
snapshot so Tier-2 accrues over time. Cache-aware and fully defensive.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from .... import github
from ....config import get_settings
from ....db import repositories
from ...events import emit

_README_EXCERPT_CHARS = 6000  # README slice kept for ranking + card grounding


def _age_days(created_iso: Optional[str]) -> float:
    if not created_iso:
        return 365.0
    try:
        dt = datetime.fromisoformat(str(created_iso).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(1.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
    except Exception:
        return 365.0


def _tier1_momentum(stars: int, created_iso: Optional[str]) -> float:
    """Stars-per-day since creation (day-1 proxy, no history needed)."""
    return round(float(stars or 0) / _age_days(created_iso), 4)


def _tier2_momentum(full_name: str, stars: int) -> Optional[float]:
    """Δstars/day over the last 7 days from snapshot history, or None if thin."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        rows = repositories.snapshots_since(full_name, cutoff)
    except Exception:
        return None
    if not rows:
        return None
    oldest = rows[0]
    try:
        prev_stars = int(oldest.get("stars") or 0)
        captured = datetime.fromisoformat(str(oldest.get("captured_at")).replace(" ", "T"))
        if captured.tzinfo is None:
            captured = captured.replace(tzinfo=timezone.utc)
        elapsed_days = max(1.0, (datetime.now(timezone.utc) - captured).total_seconds() / 86400.0)
    except Exception:
        return None
    delta = float(stars) - float(prev_stars)
    if delta <= 0:
        return None  # no upward velocity → fall back to the Tier-1 proxy
    return round(delta / elapsed_days, 4)


def _maybe_snapshot(full_name: str, stars: int, forks: int, ttl_h: int) -> None:
    """Record a star snapshot at most once per ``ttl_h`` per repo (builds Tier-2)."""
    try:
        latest = repositories.latest_snapshot(full_name)
        if latest is not None:
            captured = datetime.fromisoformat(str(latest.get("captured_at")).replace(" ", "T"))
            if captured.tzinfo is None:
                captured = captured.replace(tzinfo=timezone.utc)
            age_h = (datetime.now(timezone.utc) - captured).total_seconds() / 3600.0
            if age_h < max(1, ttl_h):
                return
        repositories.add_star_snapshot(full_name, stars, forks)
    except Exception:
        pass


def _enrich_one(repo: dict, ttl_h: int) -> dict:
    """Sync momentum computation + snapshot (wrapped in to_thread by the caller)."""
    name = repo.get("full_name") or ""
    stars = int(repo.get("stars") or 0)
    forks = int(repo.get("forks") or 0)
    _maybe_snapshot(name, stars, forks, ttl_h)
    momentum = _tier2_momentum(name, stars)
    if momentum is None:
        momentum = _tier1_momentum(stars, repo.get("created_at_gh"))
    repo["momentum"] = momentum
    return repo


async def enrich(state: dict) -> dict:
    search_id = state["search_id"]
    candidates = list(state.get("candidates") or [])
    top_k = int(state.get("enrich_top_k", 15))
    settings = get_settings()
    ttl_h = int(settings.trending_snapshot_ttl_h)
    emit("node_started", search_id, node="enrich",
         message=f"Fetching READMEs + metadata ({min(len(candidates), top_k)} repos)")

    errors: list[str] = []

    # De-dup by full_name (defensive; discovery already dedups) and rank the
    # enrich budget by stars — the cheapest prior for "worth a README fetch".
    seen: set[str] = set()
    unique: list[dict] = []
    for c in candidates:
        name = c.get("full_name")
        if not name or name in seen:
            continue
        seen.add(name)
        unique.append(c)
    unique.sort(key=lambda r: int(r.get("stars") or 0), reverse=True)

    to_enrich = unique[:top_k]
    rest = unique[top_k:]

    async def _readme(repo: dict) -> None:
        name = repo.get("full_name") or ""
        owner, _, short = name.partition("/")
        if not owner or not short:
            return
        try:
            text = await github.fetch_readme(owner, short, ref=repo.get("default_branch"))
        except Exception as exc:
            errors.append(f"enrich: readme failed for {name}: {exc}")
            text = None
        if text:
            repo["readme_excerpt"] = text[:_README_EXCERPT_CHARS]

    # Fetch READMEs concurrently (the shared client + Semaphore(12) bound it).
    await asyncio.gather(*[_readme(r) for r in to_enrich], return_exceptions=True)

    # Momentum + snapshots (DB work) off the event loop.
    try:
        enriched_top = await asyncio.gather(
            *[asyncio.to_thread(_enrich_one, r, ttl_h) for r in to_enrich]
        )
    except Exception as exc:
        errors.append(f"enrich: momentum failed: {exc}")
        enriched_top = to_enrich

    # The rest still get a Tier-1 momentum proxy (no README / snapshot).
    for r in rest:
        r["momentum"] = _tier1_momentum(int(r.get("stars") or 0), r.get("created_at_gh"))

    enriched = list(enriched_top) + rest
    emit("log", search_id, node="enrich",
         message=f"Enriched {len(to_enrich)} repos with README + momentum")
    emit("node_finished", search_id, node="enrich")

    out: dict = {"enriched": enriched}
    if errors:
        out["errors"] = errors
    return out
