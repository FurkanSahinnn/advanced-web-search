// Retraction and correction notices of the papers behind a report.
import type { IntegrityStatus, SourceOut } from "./types";

const WORST_FIRST: IntegrityStatus[] = ["retracted", "concern", "corrected"];

/** Notices exist for papers; there is nothing to look up for a web page. */
export function isPaper(source: SourceOut): boolean {
  return source.kind !== "web";
}

/** Cited sources with a notice, the worst first. */
export function flaggedSources(
  sources: SourceOut[],
  citedIds: ReadonlySet<number>,
): SourceOut[] {
  const rank = (s: SourceOut) => WORST_FIRST.indexOf(s.integrity!.status!);
  return sources
    .filter((s) => citedIds.has(s.id) && s.integrity?.status)
    .sort((a, b) => rank(a) - rank(b));
}

/**
 * How many of the papers in use were looked up; null when the backend does not
 * do that. Papers that were dropped are never looked up.
 */
export function integrityCoverage(
  sources: SourceOut[],
): { papers: number; unchecked: number } | null {
  const papers = sources.filter(
    (s) => isPaper(s) && s.score?.kept !== false && s.integrity !== undefined,
  );
  if (papers.length === 0) return null;
  return {
    papers: papers.length,
    unchecked: papers.filter((s) => !s.integrity?.checked).length,
  };
}
