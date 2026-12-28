import { formatPublished, LOCALE } from "./format";
import type { Lang, T } from "./i18n";
import type { SourceOut } from "./types";

export function sourceTitle(s: SourceOut): string {
  const address = s.url?.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
  return s.title?.trim() || address || s.canonical_id || `#${s.id}`;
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

/**
 * Why the ranking kept a source, in the reader's language: its strongest signals
 * first. (The server's own `why_kept` is a fixed Turkish text.)
 */
export function keptReasons(s: SourceOut, lang: Lang, t: T): string[] {
  const sc = s.score;
  if (!sc) return [];
  const cited = s.cited_by_count ?? 0;
  const strongEvidence = [
    "meta_analysis",
    "systematic_review",
    "rct",
    "peer_reviewed",
  ].includes(sc.evidence_type);
  const reasons: [boolean, number, string][] = [
    [
      true,
      sc.relevance,
      t(sc.relevance >= 0.66 ? "why.relevance.high" : "why.relevance.mid"),
    ],
    [sc.authority >= 0.8, sc.authority, t("why.authority")],
    [strongEvidence, sc.evidence, sourceType(s, t)],
    [
      cited > 0,
      sc.citation_impact,
      t("why.cited", { n: cited.toLocaleString(LOCALE[lang]) }),
    ],
    [
      sc.recency >= 0.6 && !!s.published_date,
      sc.recency,
      t("why.recent", { date: formatPublished(s.published_date, lang) }),
    ],
  ];
  return reasons
    .filter(([applies]) => applies)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 3)
    .map(([, , text]) => text);
}
