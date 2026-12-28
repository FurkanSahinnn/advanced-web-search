import { formatPublished } from "./format";
import type { Lang, T } from "./i18n";
import type { SourceOut } from "./types";

export function sourceTitle(s: SourceOut): string {
  return s.title?.trim() || s.canonical_id || s.url || `#${s.id}`;
}

function hostOf(url: string | null): string {
  try {
    return url ? new URL(url).hostname.replace(/^www\./, "") : "";
  } catch {
    return "";
  }
}

/** Kind of evidence where it is known, else the kind of source. */
export function sourceType(s: SourceOut, t: T): string {
  const evidence = s.score?.evidence_type;
  const key =
    evidence && evidence !== "unknown"
      ? `evidence.${evidence}`
      : `kind.${s.kind}`;
  const label = t(key);
  return label === key ? (s.kind ?? "") : label;
}

/** Where a source appeared: the journal, else the site. */
export function sourceVenue(s: SourceOut): string {
  return s.venue?.trim() || hostOf(s.url) || s.provider || "";
}

/** "NEJM · Nov 2023 · Randomised trial" */
export function sourceMeta(s: SourceOut, lang: Lang, t: T): string {
  return [
    sourceVenue(s),
    formatPublished(s.published_date, lang),
    sourceType(s, t),
  ]
    .filter(Boolean)
    .join(" · ");
}
