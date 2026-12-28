"""How many model calls and tokens a run will probably use.

From the user's own finished runs of the same kind if there are enough of them, else
from what each depth needs when everything goes well. A run may use more: failed calls
are repeated. ``max_llm_calls`` of the depth is the ceiling for planned calls.
"""

from __future__ import annotations

from typing import Optional

from ..config import DEPTH_PRESETS
from ..db import repositories
from ..llm.provider import use_run_llm
from ..models.schemas import UsageEstimate
from .nodes.common import is_local
from .nodes.second_opinion import max_calls
from .run_manager import load_json

# (fewest, most) calls of a clean run with one report language, and what every further
# language adds. tests/test_research_pipeline.py holds the runs to the upper numbers.
_CALLS = {"quick": (6, 8), "standard": (8, 12), "deep": (12, 20), "exhaustive": (14, 24)}
_PER_LANGUAGE = {"quick": (1, 1), "standard": (1, 1), "deep": (2, 3), "exhaustive": (2, 3)}

_MIN_RUNS = 3  # fewer say too little about the next one
_MAX_RUNS = 10


def estimate(depth: str, languages: int, second_opinion: bool,
             run_id: Optional[int] = None) -> UsageEstimate:
    """For a new run, or for what is left of the run ``run_id``. Reads the database."""
    run = repositories.get_run(run_id) if run_id is not None else None
    # Setting it here affects only this worker thread's copy of the context.
    use_run_llm(load_json((run or {}).get("config")).get("active_llm"))
    history = [_main_part(r) for r in repositories.finished_runs(depth, languages, _MAX_RUNS)]
    tokens: Optional[tuple[int, int]] = None
    if len(history) >= _MIN_RUNS:
        calls = _spread([c for c, _ in history])
        counted = [t for _, t in history if t]  # some backends do not report tokens
        tokens = _spread(counted) if len(counted) >= _MIN_RUNS else None
    else:
        history = []
        low, high = _CALLS[depth]
        extra_low, extra_high = _PER_LANGUAGE[depth]
        calls = low + extra_low * (languages - 1), high + extra_high * (languages - 1)
        if is_local("planner"):  # small models get smaller batches, hence more calls
            calls = calls[0], DEPTH_PRESETS[depth]["max_llm_calls"] + 4 * (languages - 1)

    if second_opinion:
        reviews = 1, max_calls(depth)
        if tokens:
            tokens = tuple(round(t * (1 + r / max(1, c))) for t, r, c in zip(tokens, reviews, calls))
        calls = calls[0] + reviews[0], calls[1] + reviews[1]
    if run:
        spent = int(run.get("llm_calls") or 0)
        used = int(run.get("tokens_in") or 0) + int(run.get("tokens_out") or 0)
        calls = tuple(max(0, c - spent) for c in calls)
        tokens = tokens and tuple(max(0, t - used) for t in tokens)
    return UsageEstimate(
        calls_min=calls[0], calls_max=calls[1],
        tokens_min=tokens[0] if tokens else None, tokens_max=tokens[1] if tokens else None,
        basis="history" if history else "preset", runs_considered=len(history),
    )


def _main_part(run: dict) -> tuple[int, int]:
    """(calls, tokens) of a run without its second opinions, whose tokens are not
    counted separately: they get their share by calls."""
    total = int(run["llm_calls"])
    main = max(1, total - int(load_json(run.get("second_opinion")).get("calls") or 0))
    return main, round((int(run["tokens_in"] or 0) + int(run["tokens_out"] or 0)) * main / total)


def _spread(values: list[int]) -> tuple[int, int]:
    """Smallest and largest value; without the extremes once there are plenty."""
    values = sorted(values)
    if len(values) >= 6:
        values = values[1:-1]
    return values[0], values[-1]
