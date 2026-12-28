import { useMemo } from "react";
import { AlertTriangle } from "lucide-react";
import type { SourceOut } from "../lib/types";
import { formatPercent } from "../lib/format";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";

// Registrable-domain heuristic. A full public-suffix list is overkill for a
// diversity indicator, so we collapse to eTLD+1 using a small set of common
// multi-label suffixes (co.uk, com.tr, …); everything else collapses to the
// last two labels. Subdomains (news.bbc.co.uk) therefore fold into one domain
// (bbc.co.uk), which is what an echo-chamber check wants.
const MULTI_TLDS = new Set([
  "co.uk", "ac.uk", "gov.uk", "org.uk", "com.au", "net.au", "org.au",
  "co.jp", "co.kr", "com.tr", "edu.tr", "gov.tr", "org.tr", "com.br",
  "co.in", "co.nz", "com.cn", "com.mx", "co.za", "com.sg", "com.hk",
]);

// Aggregator domains shared by many distinct publishers/providers — counting
// them as one "domain" would understate diversity, so DOI/academic sources are
// bucketed by provider instead (arxiv vs crossref vs openalex stay distinct).
// Entries are eTLD+1 (registrable) form, since registrableDomain() runs first
// (e.g. dx.doi.org -> doi.org, ncbi.nlm.nih.gov -> nih.gov).
const AGGREGATOR_HOSTS = new Set([
  "doi.org", "semanticscholar.org", "openalex.org", "europepmc.org", "nih.gov",
]);

function registrableDomain(url: string | null | undefined): string {
  if (!url) return "";
  let host = "";
  try {
    host = new URL(url).hostname.toLowerCase();
  } catch {
    const m = url.toLowerCase().match(/^(?:https?:\/\/)?([^/?#]+)/);
    host = m ? m[1] : "";
  }
  host = host.replace(/^www\./, "");
  if (!host) return "";
  const labels = host.split(".");
  if (labels.length <= 2) return host;
  const lastTwo = labels.slice(-2).join(".");
  return MULTI_TLDS.has(lastTwo) ? labels.slice(-3).join(".") : lastTwo;
}

function bucketOf(s: SourceOut): string {
  const dom = registrableDomain(s.url);
  if (!dom || AGGREGATOR_HOSTS.has(dom) || (s.kind && s.kind !== "web")) {
    return s.provider || dom || s.kind || "?";
  }
  return dom;
}

interface Diversity {
  distinct: number;
  topShare: number;
  topBucket: string;
  echo: boolean;
}

function computeDiversity(sources: SourceOut[]): Diversity | null {
  // The evidence actually used: kept sources (unscored streaming rows count as
  // kept candidates). Diversity of dropped sources is not informative.
  const kept = sources.filter((s) => s.score?.kept ?? true);
  const total = kept.length;
  if (total < 2) return null;

  const counts = new Map<string, number>();
  for (const s of kept) {
    const b = bucketOf(s);
    counts.set(b, (counts.get(b) ?? 0) + 1);
  }
  const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  const distinct = sorted.length;
  const [topBucket, topCount] = sorted[0];
  const topShare = topCount / total;
  // Echo-chamber: with enough sources, a single domain dominating the evidence.
  const echo = total >= 4 && topShare >= 0.5;

  return { distinct, topShare, topBucket, echo };
}

/** How many sites the kept sources come from, and a warning when one dominates. */
export function SourceDiversity({ sources }: { sources: SourceOut[] }) {
  const { t, lang } = useLang();
  const d = useMemo(() => computeDiversity(sources), [sources]);
  if (!d) return <div className="h-2.5 shrink-0" />;
  const share = formatPercent(Math.round(d.topShare * 100), lang);
  return (
    <p
      className={cn(
        "flex shrink-0 items-start gap-1.5 px-3 py-2 text-xs",
        d.echo ? "text-[var(--color-warn)]" : "text-[var(--color-muted)]",
      )}
    >
      {d.echo && (
        <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden />
      )}
      {d.echo
        ? t("diversity.warn", { share, name: d.topBucket })
        : t("diversity.line", { n: d.distinct })}
    </p>
  );
}
