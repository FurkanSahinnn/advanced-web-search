import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { repoStreamUrl, streamUrl } from "./api";
import type {
  LLMWarningData,
  PauseReason,
  RepoCardOut,
  RepoComparison,
  ReportGrounding,
  ReportOut,
  ReportQuality,
  ResearchEvent,
  RunQueryOut,
  ScoreBreakdown,
  SourceOut,
  SubtopicOut,
} from "./types";

export type RunStatus =
  | "idle"
  | "connecting"
  | "queued" // accepted, waiting for another run to finish
  | "running"
  | "awaiting_approval"
  | "paused"
  | "finished"
  | "error"
  | "cancelled";

/** State of the event connection, independent of how the run is doing. */
export type ConnectionState = "connecting" | "open" | "reconnecting" | "closed";

/** Why a paused run stopped. `resume_at` is an ISO time or null when unknown. */
export interface RunPause {
  reason: PauseReason;
  message: string;
  provider: string | null;
  resume_at: string | null;
}

export type RunWarning = LLMWarningData;

export interface RunCost {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  calls: number;
}

interface StreamBase {
  /** Trace events in order. Report text (`token`) is only in `tokens`. */
  events: ResearchEvent[];
  status: RunStatus;
  activeNode: string | null;
  error: string | null;
  /** Set while the run is paused; continue with `api.resume` and `reopen()`. */
  pause: RunPause | null;
  /** Model failures the run worked around, oldest first. */
  warnings: RunWarning[];
  /** Live LLM token/cost totals for the run (from the run_cost frame). */
  cost: RunCost | null;
}

interface StreamControls {
  connection: ConnectionState;
  /**
   * Follow the run again after a request that made it go on (approve, resume).
   * What was already received is kept.
   */
  reopen: () => void;
}

interface ResearchState extends StreamBase {
  lastByType: Partial<Record<string, ResearchEvent>>;
  statusMessage: string | null;
  sources: Map<number, SourceOut>;
  subtopics: SubtopicOut[]; // tree
  queries: RunQueryOut[]; // issued search queries (research trail)
  report: ReportOut | null;
  reports: Map<string, ReportOut>; // latest report per language code
  tokens: string; // accumulated synth text
  awaitingApproval: boolean;
  approvalTree: SubtopicOut[];
}

export interface RunStreamState extends ResearchState, StreamControls {}

// --------------------------------------------------------------------------- //
// Shared core: connection, replay, batching
// --------------------------------------------------------------------------- //

/** The server closes the stream in these states; nothing follows by itself. */
const SETTLED: ReadonlySet<RunStatus> = new Set<RunStatus>([
  "awaiting_approval",
  "paused",
  "finished",
  "error",
  "cancelled",
]);

const RETRY_MIN_MS = 1000;
const RETRY_MAX_MS = 30_000;
// requestAnimationFrame stands still in a background tab.
const HIDDEN_FLUSH_MS = 500;

/** Copy-on-first-write access to a state object, so a batch of events copies
 * each collection at most once however many events touch it. */
class Draft<S extends object> {
  readonly state: S;
  private owned = new Set<keyof S>();

  constructor(prev: S) {
    this.state = { ...prev };
  }

  own<K extends keyof S>(key: K): S[K] {
    if (!this.owned.has(key)) {
      this.owned.add(key);
      const value = this.state[key] as unknown;
      this.state[key] = (
        value instanceof Map
          ? new Map(value)
          : Array.isArray(value)
            ? value.slice()
            : { ...(value as object) }
      ) as S[K];
    }
    return this.state[key];
  }
}

type Reducer<S extends StreamBase> = (draft: Draft<S>, ev: ResearchEvent) => void;

function emptyBase(): StreamBase {
  return {
    events: [],
    status: "idle",
    activeNode: null,
    error: null,
    pause: null,
    warnings: [],
    cost: null,
  };
}

/** Handling shared by research runs and repo searches. */
function reduceBase(d: Draft<StreamBase>, ev: ResearchEvent): void {
  const s = d.state;
  if (ev.type !== "token") {
    // A frame without seq only repeats how the run ended, for a client that
    // asked again; do not show it twice.
    const last = s.events[s.events.length - 1];
    if (ev.seq > 0 || last?.type !== ev.type) d.own("events").push(ev);
  }
  // Any trace frame means the run is alive; the states a run stops in are set
  // by their own cases below.
  if (s.status === "connecting" || s.status === "queued") s.status = "running";

  switch (ev.type) {
    case "run_started":
      s.status = "running";
      s.pause = null;
      s.error = null;
      s.activeNode = null;
      break;
    case "status":
      if (ev.data?.status === "queued") {
        s.status = "queued";
        s.pause = null;
        s.error = null;
      } else if (ev.data?.status === "running") s.status = "running";
      break;
    case "node_started":
      if (ev.node) s.activeNode = ev.node;
      break;
    case "node_finished":
      if (s.activeNode === ev.node) s.activeNode = null;
      break;
    case "run_cost":
      if (ev.data?.cost) s.cost = ev.data.cost as RunCost;
      break;
    case "llm_warning":
      d.own("warnings").push({
        kind: ev.data?.kind ?? "unknown",
        message: ev.data?.message ?? ev.message ?? "",
        provider: ev.data?.provider ?? "",
      });
      break;
    case "run_paused":
      s.pause = {
        reason: (ev.data?.reason as PauseReason) ?? "interrupted",
        message: ev.data?.message ?? "",
        provider: ev.data?.provider ?? null,
        resume_at: ev.data?.resume_at ?? null,
      };
      s.status = "paused";
      s.activeNode = null;
      break;
    case "repo_finished":
    case "run_finished": {
      const how = ev.data?.status;
      s.status =
        how === "error" || how === "cancelled" ? (how as RunStatus) : "finished";
      s.activeNode = null;
      break;
    }
    case "error":
      // Null when the frame carries no message, so the UI can show its own.
      s.error = (ev.data?.message as string) ?? ev.message ?? null;
      s.status = "error";
      s.activeNode = null;
      break;
  }
}

/**
 * Follows one run: replays its event log, then live events. Reconnects with
 * backoff from the last event it has, and stops once the run is settled.
 */
function useEventStream<S extends StreamBase>(
  id: number | null,
  urlOf: (id: number) => string,
  empty: () => S,
  reduce: Reducer<S>,
): [S, StreamControls] {
  // The state is stored with the id it belongs to: after a route change the
  // first render must not show the previous run.
  const [box, setBox] = useState<{ id: number | null; state: S }>(() => ({
    id: null,
    state: empty(),
  }));
  const [connection, setConnection] = useState<ConnectionState>("closed");
  const [reopenKey, setReopenKey] = useState(0);
  const received = useRef<{ id: number | null; seq: number }>({ id: null, seq: 0 });

  const state = useMemo(
    () =>
      id == null
        ? empty()
        : box.id === id
          ? box.state
          : { ...empty(), status: "connecting" as const },
    [id, box, empty],
  );
  const current = useRef(state);
  current.current = state;

  const reopen = useCallback(() => {
    setReopenKey((k) => k + 1);
  }, []);

  useEffect(() => {
    if (id == null) {
      setConnection("closed");
      return;
    }
    if (received.current.id !== id) received.current = { id, seq: 0 };

    // The newest state, ahead of what React has rendered.
    let latest: S =
      current.current.status === "idle" || reopenKey > 0
        ? {
            ...current.current,
            status: "connecting",
            pause: null,
            error: null,
            ...("awaitingApproval" in current.current
              ? { awaitingApproval: false }
              : {}),
          }
        : current.current;
    const publish = () => setBox({ id, state: latest });
    publish();

    let es: EventSource | null = null;
    let disposed = false;
    let failures = 0;
    let retryTimer: number | undefined;
    let buffer: ResearchEvent[] = [];
    let frame: number | undefined;
    let flushTimer: number | undefined;

    const flush = () => {
      if (frame !== undefined) cancelAnimationFrame(frame);
      window.clearTimeout(flushTimer);
      frame = flushTimer = undefined;
      if (!buffer.length) return;
      const batch = buffer;
      buffer = [];
      const draft = new Draft(latest);
      for (const ev of batch) reduce(draft, ev);
      latest = draft.state;
      publish();
      if (SETTLED.has(latest.status)) close();
    };
    const scheduleFlush = () => {
      if (frame !== undefined || flushTimer !== undefined) return;
      if (document.hidden) flushTimer = window.setTimeout(flush, HIDDEN_FLUSH_MS);
      else frame = requestAnimationFrame(flush);
    };

    const close = () => {
      es?.close();
      es = null;
      window.clearTimeout(retryTimer);
      if (!disposed) setConnection("closed");
    };

    const connect = () => {
      window.clearTimeout(retryTimer);
      es?.close();
      const after = received.current.seq;
      const source = new EventSource(
        urlOf(id) + (after > 0 ? `?after=${after}` : ""),
      );
      es = source;
      source.onopen = () => {
        if (es === source) setConnection("open");
      };
      source.onmessage = (e) => {
        if (es !== source || !e.data) return;
        let ev: ResearchEvent;
        try {
          ev = JSON.parse(e.data) as ResearchEvent;
        } catch {
          return;
        }
        const seq = ev.seq ?? 0;
        if (seq > 0) {
          if (seq <= received.current.seq) return;
          received.current.seq = seq;
          failures = 0;
        }
        buffer.push({ ...ev, seq, data: ev.data ?? {} });
        scheduleFlush();
      };
      source.onerror = () => {
        if (es !== source) return;
        // EventSource would retry by itself, but at a fixed pace and forever.
        source.close();
        es = null;
        flush();
        if (disposed || SETTLED.has(latest.status)) {
          close();
          return;
        }
        setConnection("reconnecting");
        const delay = Math.min(RETRY_MAX_MS, RETRY_MIN_MS * 2 ** failures++);
        retryTimer = window.setTimeout(connect, delay * (0.75 + Math.random() / 2));
      };
    };

    // Another tab may have approved or resumed the run in the meantime, and a
    // laptop that wakes up should not sit out the backoff.
    const onWake = () => {
      if (document.hidden) return;
      flush();
      const s = latest.status;
      if (es || s === "finished" || s === "cancelled") return;
      connect();
    };
    document.addEventListener("visibilitychange", onWake);
    window.addEventListener("online", onWake);

    setConnection("connecting");
    connect();

    return () => {
      flush();
      disposed = true;
      close();
      document.removeEventListener("visibilitychange", onWake);
      window.removeEventListener("online", onWake);
    };
  }, [id, reopenKey, urlOf, reduce]);

  return [state, { connection, reopen }];
}

// --------------------------------------------------------------------------- //
// Research runs
// --------------------------------------------------------------------------- //

// Insert / update a node inside a tree keyed by id (immutably-ish).
function upsertSubtopic(
  tree: SubtopicOut[],
  node: SubtopicOut,
): SubtopicOut[] {
  const flat = new Map<number, SubtopicOut>();
  const collect = (nodes: SubtopicOut[]) => {
    for (const n of nodes) {
      flat.set(n.id, { ...n, children: [] });
      if (n.children?.length) collect(n.children);
    }
  };
  collect(tree);
  // upsert incoming
  const existing = flat.get(node.id);
  flat.set(node.id, {
    ...(existing ?? node),
    ...node,
    children: [],
  });

  // rebuild tree
  const roots: SubtopicOut[] = [];
  const byParent = new Map<number, SubtopicOut[]>();
  for (const n of flat.values()) {
    if (n.parent_id == null || !flat.has(n.parent_id)) {
      roots.push(n);
    } else {
      const arr = byParent.get(n.parent_id) ?? [];
      arr.push(n);
      byParent.set(n.parent_id, arr);
    }
  }
  const attach = (n: SubtopicOut): SubtopicOut => {
    const kids = (byParent.get(n.id) ?? []).sort((a, b) => a.ord - b.ord);
    return { ...n, children: kids.map(attach) };
  };
  return roots.sort((a, b) => a.ord - b.ord).map(attach);
}

interface ResearchInternal extends ResearchState {
  /** The text in `tokens` is a complete report; new tokens start another one. */
  tokensComplete: boolean;
}

function emptyResearch(): ResearchInternal {
  return {
    ...emptyBase(),
    lastByType: {},
    statusMessage: null,
    sources: new Map(),
    subtopics: [],
    queries: [],
    report: null,
    reports: new Map(),
    tokens: "",
    tokensComplete: false,
    awaitingApproval: false,
    approvalTree: [],
  };
}

function reduceResearch(d: Draft<ResearchInternal>, ev: ResearchEvent): void {
  reduceBase(d as unknown as Draft<StreamBase>, ev);
  const s = d.state;
  if (ev.type !== "token") d.own("lastByType")[ev.type] = ev;

  switch (ev.type) {
    case "run_started":
      s.awaitingApproval = false;
      break;
    case "status":
      s.statusMessage = (ev.data?.status as string) ?? null;
      s.awaitingApproval = false;
      break;
    case "plan": {
      // The whole tree: planning steps after the first renumber the subtopics.
      const tree = ev.data?.subtopics as SubtopicOut[] | undefined;
      if (Array.isArray(tree)) s.subtopics = tree;
      break;
    }
    case "subtopic": {
      const st = ev.data?.subtopic as SubtopicOut | undefined;
      if (st) s.subtopics = upsertSubtopic(s.subtopics, st);
      break;
    }
    case "awaiting_approval": {
      const tree = (ev.data?.subtopics as SubtopicOut[] | undefined) ?? [];
      s.approvalTree = tree;
      if (tree.length) s.subtopics = tree;
      s.awaitingApproval = true;
      s.status = "awaiting_approval";
      s.activeNode = "approval";
      break;
    }
    case "source_found": {
      const src = ev.data?.source as SourceOut | undefined;
      if (src) {
        const sources = d.own("sources");
        sources.set(src.id, { ...sources.get(src.id), ...src });
      }
      break;
    }
    case "source_scored": {
      const sid = ev.data?.source_id as number | undefined;
      const score = ev.data?.score as ScoreBreakdown | undefined;
      const kept = ev.data?.kept as boolean | undefined;
      const cur = sid != null ? s.sources.get(sid) : undefined;
      if (sid != null && (cur || score)) {
        const merged: SourceOut = { ...(cur ?? ({ id: sid } as SourceOut)) };
        if (score) merged.score = { ...score, ...(kept != null ? { kept } : {}) };
        d.own("sources").set(sid, merged);
      }
      break;
    }
    case "query": {
      const q = ev.data?.query as string | undefined;
      if (q)
        d.own("queries").push({
          id: -ev.seq, // unique, and never a real row id
          subtopic_id: (ev.data?.subtopic_id as number | null) ?? null,
          round: (ev.data?.round as number | undefined) ?? 1,
          query: q,
          hits: (ev.data?.hits as number | undefined) ?? 0,
        });
      break;
    }
    case "token": {
      const t = ev.data?.text as string | undefined;
      if (t) {
        s.tokens = s.tokensComplete ? t : s.tokens + t;
        s.tokensComplete = false;
      }
      break;
    }
    case "report_reset":
      // The stream broke off and is being written again from the start.
      s.tokens = "";
      s.tokensComplete = false;
      break;
    case "report": {
      const r = ev.data?.report as ReportOut | undefined;
      if (r) {
        d.own("reports").set(r.language ?? "en", r);
        // Only the primary report (ord 0, or legacy reports without ord)
        // drives the headline report + accumulated token view.
        if (r.ord === 0 || r.ord == null) {
          s.report = r;
          s.tokens = r.markdown ?? "";
          s.tokensComplete = true;
        }
      }
      break;
    }
    case "report_grounding":
    case "report_quality": {
      // Verification runs after the reports were streamed: patch its results
      // onto every language's report.
      const certainty = ev.data?.certainty as number | undefined;
      const grounding = ev.data?.grounding as ReportGrounding | undefined;
      const quality = ev.data?.quality as ReportQuality | undefined;
      const patch = (r: ReportOut): ReportOut =>
        ev.type === "report_grounding"
          ? {
              ...r,
              certainty: certainty ?? r.certainty,
              grounding: grounding ?? r.grounding,
            }
          : { ...r, quality: quality ?? r.quality };
      const reports = d.own("reports");
      for (const [lang, r] of reports) reports.set(lang, patch(r));
      if (s.report) s.report = patch(s.report);
      break;
    }
  }
}

export function useRunStream(runId: number | null): RunStreamState {
  const [state, controls] = useEventStream(
    runId,
    streamUrl,
    emptyResearch,
    reduceResearch,
  );
  return { ...state, ...controls };
}

// --------------------------------------------------------------------------- //
// Repo searches
// --------------------------------------------------------------------------- //

export interface RepoRateLimit {
  message: string | null;
  remaining: number | null;
  reset: number | null;
  authed: boolean;
}

interface RepoState extends StreamBase {
  intent: string | null;
  /** Fully-explained cards, keyed by full_name (arrive progressively). */
  cards: Map<string, RepoCardOut>;
  /** Repos surfaced during discovery, before a card is ready. */
  found: Map<string, Partial<RepoCardOut>>;
  comparison: RepoComparison | null;
  rateLimit: RepoRateLimit | null;
}

export interface RepoStreamState extends RepoState, StreamControls {}

function emptyRepo(): RepoState {
  return {
    ...emptyBase(),
    intent: null,
    cards: new Map(),
    found: new Map(),
    comparison: null,
    rateLimit: null,
  };
}

function reduceRepo(d: Draft<RepoState>, ev: ResearchEvent): void {
  reduceBase(d as unknown as Draft<StreamBase>, ev);
  const s = d.state;

  switch (ev.type) {
    case "run_started":
      // A search that is run again starts over.
      Object.assign(s, { ...emptyRepo(), events: [ev], status: s.status });
      break;
    case "plan":
      if (ev.data?.intent) s.intent = ev.data.intent as string;
      break;
    case "repo_found": {
      const r = ev.data?.repo as Partial<RepoCardOut> | undefined;
      if (r?.full_name) {
        const found = d.own("found");
        found.set(r.full_name, { ...found.get(r.full_name), ...r });
      }
      break;
    }
    case "repo_card": {
      const c = ev.data?.card as RepoCardOut | undefined;
      if (c?.full_name) {
        const cards = d.own("cards");
        cards.set(c.full_name, { ...cards.get(c.full_name), ...c });
      }
      break;
    }
    case "repo_comparison":
      if (ev.data?.comparison) s.comparison = ev.data.comparison as RepoComparison;
      break;
    case "rate_limit":
      s.rateLimit = {
        message: (ev.message as string) ?? (ev.data?.message as string) ?? null,
        remaining: (ev.data?.remaining as number) ?? null,
        reset: (ev.data?.reset as number) ?? null,
        authed: Boolean(ev.data?.authed),
      };
      break;
  }
}

export function useRepoStream(searchId: number | null): RepoStreamState {
  const [state, controls] = useEventStream(
    searchId,
    repoStreamUrl,
    emptyRepo,
    reduceRepo,
  );
  return { ...state, ...controls };
}
