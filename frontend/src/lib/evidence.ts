// What the verifier found out about each source. Pure functions.
import type {
  CitationVerdict,
  ClaimOut,
  ReportOut,
  ResearchEvent,
} from "./types";

export const VERDICTS: readonly CitationVerdict[] = [
  "supported",
  "partial",
  "unsupported",
  "unverifiable",
];

export type LinkState = "alive" | "dead" | "unknown";

export interface SourceCheck {
  /**
   * The verdict to show for the source. A problem outranks a pass, so that a
   * wrong citation is not hidden behind good ones; "unverifiable" says least.
   */
  verdict: CitationVerdict | null;
  /** How many checked claims ended up with each verdict. */
  counts: Record<CitationVerdict, number>;
  checked: number;
  /** Null when the link was not looked at. */
  link: LinkState | null;
  /** The passage the verdict rests on. */
  quote: string | null;
}

const RANK: Record<CitationVerdict, number> = {
  unsupported: 4,
  partial: 3,
  supported: 2,
  unverifiable: 1,
};

function isVerdict(v: unknown): v is CitationVerdict {
  return VERDICTS.includes(v as CitationVerdict);
}

interface Finding {
  sourceId: number;
  support: unknown;
  link: LinkState | null;
  quote: string | null;
}

function fromClaims(claims: ClaimOut[]): Finding[] {
  return claims.flatMap((claim) =>
    (claim.citations ?? []).map((c) => ({
      sourceId: c.source_id,
      support: c.support,
      link: c.dead_link
        ? "dead"
        : c.verified
          ? "alive"
          : c.support
            ? "unknown"
            : null,
      quote: c.supporting_quote,
    })),
  );
}

/** The last verification only: a rewritten report is checked again from scratch. */
function fromEvents(events: ResearchEvent[]): Finding[] {
  let out: Finding[] = [];
  for (const ev of events) {
    if (ev.type === "node_started" && ev.node === "verifier") out = [];
    if (ev.type !== "citation_verified") continue;
    const d = ev.data;
    if (typeof d.source_id !== "number") continue;
    out.push({
      sourceId: d.source_id,
      support: d.support,
      link:
        (d.link_state as LinkState | undefined) ??
        (d.dead_link ? "dead" : d.verified ? "alive" : "unknown"),
      quote: null,
    });
  }
  return out;
}

export function sourceChecks(
  claims: ClaimOut[],
  events: ResearchEvent[],
): Map<number, SourceCheck> {
  const live = fromEvents(events);
  const out = new Map<number, SourceCheck>();
  // The stored claims carry the quotes; before they are loaded, the events do.
  const stored = fromClaims(claims);
  for (const f of stored.some((s) => s.support) || !live.length
    ? stored
    : live) {
    const check = out.get(f.sourceId) ?? {
      verdict: null,
      counts: { supported: 0, partial: 0, unsupported: 0, unverifiable: 0 },
      checked: 0,
      link: null,
      quote: null,
    };
    out.set(f.sourceId, check);
    if (f.link === "dead" || check.link === null || check.link === "unknown")
      check.link = f.link ?? check.link;
    if (!isVerdict(f.support)) {
      check.quote ??= f.quote || null;
      continue;
    }
    check.counts[f.support] += 1;
    check.checked += 1;
    const outranks =
      check.verdict === null || RANK[f.support] > RANK[check.verdict];
    if (outranks) check.verdict = f.support;
    if (f.quote && (outranks || !check.quote)) check.quote = f.quote;
  }
  return out;
}

/** Claims that at least one of their own sources speaks against. */
export function countConflicts(claims: ClaimOut[]): number {
  return claims.filter((c) =>
    (c.citations ?? []).some((x) => x.stance === "refuting"),
  ).length;
}

/**
 * Resolves [n]. A report stores the source ids in citation order; older ones do
 * not, and there [n] counted the sources by id.
 */
export function citationResolver(
  report: Pick<ReportOut, "references"> | null,
  sourceIds: number[],
): (n: number) => number | undefined {
  if (!report) return () => undefined;
  const refs = report.references?.length
    ? report.references
    : [...sourceIds].sort((a, b) => a - b);
  return (n) => refs[n - 1];
}
