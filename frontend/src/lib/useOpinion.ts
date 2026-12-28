import { useEffect, useMemo, useState } from "react";
import { streamUrl } from "./api";
import {
  opinionFromEvents,
  storedOpinion,
  type OpinionState,
} from "./secondOpinion";
import type { ClaimOut, ReportOut, ResearchEvent } from "./types";

const RETRY_MS = 2000;
const TYPES = new Set([
  "second_opinion_started",
  "claim_review",
  "second_opinion_finished",
]);

/**
 * The second opinion on a run: from the run's events while it is under way,
 * from the stored report afterwards. A check that is started on a finished run
 * is followed over a connection of its own, because the run's stream is closed.
 */
export function useOpinion({
  runId,
  finished,
  events,
  report,
  claims,
  refresh,
}: {
  runId: number;
  finished: boolean;
  events: ResearchEvent[];
  report: ReportOut | null;
  claims: ClaimOut[];
  /** Loads the report and the claims again. */
  refresh: () => Promise<unknown>;
}): OpinionState | null {
  const [later, setLater] = useState<ResearchEvent[]>([]);
  const stored = useMemo(() => storedOpinion(report, claims), [report, claims]);
  const live = useMemo(() => {
    // The own connection starts at the beginning, so it is complete by itself.
    // The two cannot be joined: a check on a finished run takes the place of
    // the event that ended the run.
    const own = later.filter((e) => e.run_id === runId);
    return opinionFromEvents(own.length > 0 ? own : events);
  }, [events, later, runId]);

  const following = finished && stored?.status === "running";
  useEffect(() => {
    if (!following) return;
    let source: EventSource | null = null;
    let timer: number | undefined;
    let disposed = false;
    let last = 0;

    const connect = () => {
      source = new EventSource(`${streamUrl(runId)}?after=${last}`);
      source.onmessage = (e) => {
        let ev: ResearchEvent;
        try {
          ev = JSON.parse(e.data) as ResearchEvent;
        } catch {
          return;
        }
        if (!(ev.seq > last)) return;
        last = ev.seq;
        if (TYPES.has(ev.type)) setLater((prev) => [...prev, ev]);
      };
      // The server closed the connection: finished, or cut off.
      source.onerror = () => {
        source?.close();
        void refresh().finally(() => {
          if (!disposed) timer = window.setTimeout(connect, RETRY_MS);
        });
      };
    };
    setLater([]);
    connect();
    return () => {
      disposed = true;
      source?.close();
      window.clearTimeout(timer);
    };
  }, [following, runId, refresh]);

  // The stored result decides whether a check is over; the events only know
  // how far it has come.
  if (!finished || !stored) return live;
  return stored.status === "running" && live?.status === "running"
    ? live
    : stored;
}
