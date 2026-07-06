"""The GitHub repo-discovery LangGraph flow (a sibling of the research graph).

A small, loopless, no-HITL StateGraph over ``RepoSearchState``:

    START -> planner -> discovery -> enrich -> ranker -> explainer
          -> comparator -> finalizer -> END

Reuses the proven infra (events/SSE, cost accounting, persistence,
reranker/LLM) but has its own compiled singleton and a slim ``run_repo_stream``.
"""
