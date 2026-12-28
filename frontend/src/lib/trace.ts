// Turns the event list of a run into the steps the trace shows. Pure functions.
import type { ResearchEvent } from "./types";

/** The graph's nodes in the order they first run (backend graph/builder.py). */
export const PIPELINE = [
  "planner",
  "moderator",
  "approval",
  "researcher",
  "ranker",
  "gap_analyzer",
  "synthesizer",
  "verifier",
  "finalizer",
] as const;
export type PipelineNode = (typeof PIPELINE)[number];

export interface ModelLoad {
  model: string; // "embed" | "rerank"
  elapsedS: number;
  downloadedMb: number;
}

/** One time a node ran; the graph loops back for more sources or a rewrite. */
export interface StepPass {
  finished: boolean;
  /** How long it took; null while it runs or when nobody measured. */
  durationMs: number | null;
  subtopics: number;
  queries: number;
  found: number;
  scored: number;
  kept: number;
  reports: number;
  checked: number;
  supported: number;
  /** The reranker was unavailable, so sources were ranked by shared words. */
  degraded: boolean;
  /** Set while a local model is being loaded. */
  loading: ModelLoad | null;
  /** What has already been counted; the log names a source once per question. */
  seen: Set<unknown>;
}

export type StepState =
  | "pending"
  | "active"
  | "waiting" // for the user's approval
  | "done"
  | "again" // done, but a loop will come back to it
  | "stopped" // was running when the run stopped
  | "failed";

export interface TraceStep {
  node: PipelineNode;
  state: StepState;
  passes: StepPass[];
}

const LIVE = new Set(["running", "connecting"]);
const FINISHED = new Set(["finished", "done", "completed"]);

function newPass(): StepPass {
  return {
    finished: false,
    durationMs: null,
    subtopics: 0,
    queries: 0,
    found: 0,
    scored: 0,
    kept: 0,
    reports: 0,
    checked: 0,
    supported: 0,
    degraded: false,
    loading: null,
    seen: new Set(),
  };
}

/** The node an event without one belongs to. */
function nodeOf(ev: ResearchEvent): string | null {
  if (ev.node) return ev.node;
  switch (ev.type) {
    case "plan":
    case "subtopic":
      return "planner";
    case "awaiting_approval":
      return "approval";
    case "query":
    case "source_found":
      return "researcher";
    case "source_scored":
      return "ranker";
    case "report":
      return "synthesizer";
    case "citation_verified":
      return "verifier";
    default:
      return null;
  }
}

function count(pass: StepPass, ev: ResearchEvent) {
  if (ev.type !== "log") pass.loading = null;
  switch (ev.type) {
    case "subtopic":
      // The approval step repeats the plan without the questions.
      if (ev.data.subtopic || ev.node !== "approval") pass.subtopics += 1;
      break;
    case "query":
      pass.queries += 1;
      break;
    case "source_found": {
      const id = (ev.data.source as { id?: number } | undefined)?.id ?? ev.seq;
      pass.found += pass.seen.has(id) ? 0 : 1;
      pass.seen.add(id);
      break;
    }
    case "source_scored":
      pass.scored += 1;
      if (ev.data.kept) pass.kept += 1;
      break;
    case "report":
      pass.reports += 1;
      break;
    case "citation_verified":
      pass.checked += 1;
      if (ev.data.support === "supported" || ev.data.support === "partial")
        pass.supported += 1;
      break;
    case "log":
      if (ev.data.degraded) pass.degraded = true;
      pass.loading =
        ev.data.phase === "model_load"
          ? {
              model: String(ev.data.model ?? ""),
              elapsedS: Number(ev.data.elapsed_s ?? 0),
              downloadedMb: Number(ev.data.downloaded_mb ?? 0),
            }
          : null;
      break;
  }
}

export function buildTrace(
  events: ResearchEvent[],
  status: string,
): TraceStep[] {
  const passes = new Map<string, StepPass[]>();
  let current: string | null = null;

  for (const ev of events) {
    const node = nodeOf(ev);
    if (!node || ev.type === "run_cost" || ev.type === "run_finished") continue;
    const own = passes.get(node) ?? [];
    passes.set(node, own);
    let pass = own[own.length - 1];
    if (ev.type === "node_started") {
      // A resumed run starts the interrupted node again: still the same pass.
      if (!pass || pass.finished) own.push((pass = newPass()));
      current = node;
    }
    if (!pass) own.push((pass = newPass()));
    if (ev.type === "node_finished") {
      pass.finished = true;
      if (typeof ev.data.duration_ms === "number")
        pass.durationMs = ev.data.duration_ms;
      pass.loading = null;
      if (current === node) current = null;
    }
    if (ev.type === "awaiting_approval") current = node;
    count(pass, ev);
  }

  const live = LIVE.has(status);
  const at = PIPELINE.indexOf(current as PipelineNode);
  return PIPELINE.map((node, i) => {
    const own = passes.get(node) ?? [];
    const last = own[own.length - 1];
    let state: StepState;
    if (status === "awaiting_approval" && node === "approval") state = "waiting";
    else if (!last || (status === "queued" && !last.finished)) state = "pending";
    else if (node === current && live) state = "active";
    else if (last.finished || FINISHED.has(status) || (at < 0 && live))
      state = live && at >= 0 && i > at ? "again" : "done";
    else if (at >= 0 && i < at) state = "done";
    else state = status === "error" ? "failed" : "stopped";
    return { node, state, passes: own };
  });
}

/** The step to put in one line: what runs, waits or stopped. */
export function currentStep(steps: TraceStep[]): TraceStep | null {
  return (
    steps.find(
      (s) =>
        s.state === "active" ||
        s.state === "waiting" ||
        s.state === "failed" ||
        s.state === "stopped",
    ) ?? null
  );
}
