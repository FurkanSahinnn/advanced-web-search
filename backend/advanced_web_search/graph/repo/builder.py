"""
Repo-discovery graph assembly + compilation.

A linear, loopless, no-HITL StateGraph over ``RepoSearchState`` — so it needs NO
checkpointer (no interrupt/resume, no ``aget_state``). Compiled once and cached
as a module singleton; ``reset()`` drops it for tests.

    START -> planner -> discovery -> enrich -> ranker -> explainer
          -> comparator -> finalizer -> END
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .nodes import (
    comparator,
    discovery,
    enrich,
    explainer,
    finalizer,
    planner,
    ranker,
)
from .state import RepoSearchState

_compiled = None


def _build_state_graph():
    g = StateGraph(RepoSearchState)

    g.add_node("planner", planner)
    g.add_node("discovery", discovery)
    g.add_node("enrich", enrich)
    g.add_node("ranker", ranker)
    g.add_node("explainer", explainer)
    g.add_node("comparator", comparator)
    g.add_node("finalizer", finalizer)

    g.add_edge(START, "planner")
    g.add_edge("planner", "discovery")
    g.add_edge("discovery", "enrich")
    g.add_edge("enrich", "ranker")
    g.add_edge("ranker", "explainer")
    g.add_edge("explainer", "comparator")
    g.add_edge("comparator", "finalizer")
    g.add_edge("finalizer", END)
    return g


def get_repo_graph():
    """Return the process-wide compiled repo graph (built once, then cached).

    No checkpointer: the flow never pauses, so a plain module singleton (not the
    event-loop-bound async saver dance of the research graph) is sufficient.
    """
    global _compiled
    if _compiled is None:
        _compiled = _build_state_graph().compile()
    return _compiled


def reset() -> None:
    """Drop the cached compiled graph (test-support hook)."""
    global _compiled
    _compiled = None
