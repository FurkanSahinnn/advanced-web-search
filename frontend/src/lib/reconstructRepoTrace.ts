import type { RepoNodeName, ResearchEvent } from "./types";

/**
 * Rebuild an equivalent completed repo-discovery trace from persisted artifacts.
 *
 * Per-node SSE frames are ephemeral, and a reopened FINISHED search re-emits only
 * `run_finished` (the runner short-circuits terminal searches without re-running).
 * So when a finished search has cards but no live trace, synthesize a "done" trace
 * for the RepoTrace timeline — mirrors `reconstructTrace.ts`. Keep the node
 * order/set in sync with RepoTrace's REPO_NODE_ORDER / inferRepoNode.
 */
export function reconstructRepoTrace(opts: {
  searchId: number;
  status: string;
  cardCount: number;
  hasComparison: boolean;
}): ResearchEvent[] {
  const { searchId, status, cardCount, hasComparison } = opts;
  const done = status === "done" || status === "finished";
  if (!done) return [];

  const events: ResearchEvent[] = [];
  let seq = 0;
  const node = (name: RepoNodeName) => {
    events.push({
      type: "node_started",
      run_id: searchId,
      seq: seq++,
      node: name,
      data: {},
    });
    events.push({
      type: "node_finished",
      run_id: searchId,
      seq: seq++,
      node: name,
      data: {},
    });
  };

  node("planner");
  node("discovery");
  node("enrich");
  node("ranker");
  if (cardCount > 0) node("explainer");
  if (hasComparison) node("comparator");
  node("finalizer");
  return events;
}
