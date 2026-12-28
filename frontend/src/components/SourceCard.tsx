import { useState } from "react";
import { ArrowUpRight, Check, Copy, FileText, Quote } from "lucide-react";
import type { ScoreBreakdown, SourceOut } from "../lib/types";
import { VERDICTS, type SourceCheck } from "../lib/evidence";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { formatNumber } from "../lib/format";
import { useLang } from "../lib/i18n";
import { keptReasons } from "../lib/sourceText";
import { IntegrityLine } from "./SourceIntegrity";
import { MiniBar } from "./ui/score";
import { toast } from "./ui/toast";
import { VerdictText } from "./verdict";
import { cn } from "../lib/cn";

export type SignalKey = keyof Pick<
  ScoreBreakdown,
  "relevance" | "authority" | "recency" | "citation_impact" | "evidence"
>;

/** The signals a score is made of, with their column titles. */
export const SIGNALS: { key: SignalKey; labelKey: string }[] = [
  { key: "relevance", labelKey: "source.col.relevance" },
  { key: "authority", labelKey: "source.col.authority" },
  { key: "recency", labelKey: "source.col.recency" },
  { key: "citation_impact", labelKey: "source.col.citation" },
  { key: "evidence", labelKey: "source.col.evidence" },
];

const LINK =
  "tap inline-flex h-7 items-center gap-1 rounded-md px-1.5 text-xs font-medium text-[var(--color-accent-text)] hover:bg-[var(--color-surface-2)]";

/** Everything known about one source: why it was kept and what it says. */
export function SourceCard({
  source: s,
  check,
  className,
}: {
  source: SourceOut;
  check?: SourceCheck;
  className?: string;
}) {
  const { t, lang } = useLang();
  const sc = s.score;
  const authors = s.authors ?? [];
  const quote = check?.quote || sc?.supporting_quote;
  const facts = [
    authors.slice(0, 3).join(", ") + (authors.length > 3 ? " …" : ""),
    !!s.cited_by_count &&
      t("source.citedByN", { n: formatNumber(s.cited_by_count, lang) }),
    s.is_oa && t("source.oa"),
  ].filter(Boolean);

  return (
    <div className={cn("space-y-3 text-xs leading-relaxed", className)}>
      {facts.length > 0 && (
        <p className="text-[var(--color-muted)]">{facts.join(" · ")}</p>
      )}
      <IntegrityLine source={s} />

      {sc && (
        <div>
          <p className="text-[var(--color-fg)]">
            <span className="font-semibold">
              {t(sc.kept ? "source.whyKept" : "source.whyDropped")}:
            </span>{" "}
            {sc.kept
              ? keptReasons(s, lang, t).join(" · ")
              : t("source.belowThreshold")}
          </p>
          <div className="mt-1.5 max-w-sm space-y-1">
            {SIGNALS.map((c) => (
              <MiniBar key={c.key} label={t(c.labelKey)} value={sc[c.key]} />
            ))}
          </div>
        </div>
      )}

      {check && check.checked > 0 && (
        <p className="flex flex-wrap gap-x-3 gap-y-1">
          <span className="font-semibold text-[var(--color-fg)]">
            {t("source.checks")}:
          </span>
          {VERDICTS.filter((v) => check.counts[v] > 0).map((v) => (
            <span key={v} className="inline-flex gap-1">
              <VerdictText verdict={v} />
              {check.counts[v] > 1 && `×${check.counts[v]}`}
            </span>
          ))}
        </p>
      )}

      {quote && (
        <blockquote className="flex gap-1.5 text-[var(--color-muted)]">
          <Quote size={12} className="mt-1 shrink-0" aria-hidden />
          <span className="line-clamp-6">{quote}</span>
        </blockquote>
      )}

      <div className="-mx-1.5 flex flex-wrap gap-x-1">
        {s.url && (
          <a
            href={s.url}
            target="_blank"
            rel="noreferrer noopener"
            className={LINK}
          >
            {t("cite.openPage")}
            <ArrowUpRight size={13} aria-hidden />
          </a>
        )}
        {s.pdf_url && s.pdf_url !== s.url && (
          <a
            href={s.pdf_url}
            target="_blank"
            rel="noreferrer noopener"
            className={LINK}
          >
            <FileText size={12} aria-hidden /> PDF
          </a>
        )}
        <CopyCitation sourceId={s.id} />
      </div>
    </div>
  );
}

function CopyCitation({ sourceId }: { sourceId: number }) {
  const { t } = useLang();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      const text = await api.citeSource(sourceId, "bibtex");
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch (e) {
      toast({
        tone: "danger",
        text: t("common.copyFailed"),
        detail: errorText(e, t),
      });
    }
  };
  return (
    <button type="button" onClick={copy} className={LINK}>
      {copied ? (
        <Check size={12} aria-hidden />
      ) : (
        <Copy size={12} aria-hidden />
      )}
      {copied ? t("common.copied") : t("source.copyBibtex")}
    </button>
  );
}
