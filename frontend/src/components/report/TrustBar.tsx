import { useId, useState, type ReactNode } from "react";
import { AlertTriangle, ChevronDown, ShieldCheck } from "lucide-react";
import { VERDICTS } from "../../lib/evidence";
import { formatPercent } from "../../lib/format";
import { useLang } from "../../lib/i18n";
import type { ReportOut } from "../../lib/types";
import { cn } from "../../lib/cn";
import { MiniBar } from "../ui/score";
import { VerdictText } from "../verdict";
import { Markdown } from "./Markdown";

/**
 * How far the report can be trusted, in one line above it: "78% quality · 4/6
 * claims supported · 1 conflict". Opens to the measurements behind it.
 */
export function TrustBar({
  report,
  conflicts,
  checking,
}: {
  report: ReportOut;
  /** Claims that one of their own sources speaks against. */
  conflicts: number;
  /** The verifier has not finished with this report yet. */
  checking: boolean;
}) {
  const { t, lang } = useLang();
  const [open, setOpen] = useState(false);
  const panelId = useId();

  const { quality } = report;
  const grounding =
    report.grounding && report.grounding.graded > 0 ? report.grounding : null;
  const consensus = report.consensus_summary?.trim();
  const disagreements = report.disagreements?.trim();
  const weak = grounding ? grounding.share < 0.5 : false;

  if (checking && !grounding)
    return (
      <p className="flex min-h-10 items-center gap-2 rounded-[var(--radius)] border border-[var(--color-border)] px-3 text-xs text-[var(--color-muted)]">
        <ShieldCheck size={15} className="shrink-0" aria-hidden />
        {t("trust.checking")}
      </p>
    );
  if (!(quality || grounding || consensus || disagreements)) return null;

  const facts: { key: string; text: string; warn?: boolean }[] = [];
  if (quality)
    facts.push({
      key: "quality",
      text: t("trust.quality", {
        percent: formatPercent(Math.round(quality.overall * 100), lang),
      }),
    });
  if (grounding)
    facts.push({
      key: "claims",
      text: t(grounding.partial > 0 ? "trust.claimsPartly" : "trust.claims", {
        n: grounding.supported,
        total: grounding.graded,
        partial: grounding.partial,
      }),
      warn: weak,
    });
  if (conflicts > 0)
    facts.push({
      key: "conflicts",
      text: t(conflicts === 1 ? "trust.conflict" : "trust.conflicts", {
        n: conflicts,
      }),
      warn: true,
    });
  else if (disagreements)
    facts.push({ key: "conflicts", text: t("trust.disagree"), warn: true });
  if (facts.length === 0)
    facts.push({ key: "none", text: t("trust.unchecked") });

  const Icon = weak ? AlertTriangle : ShieldCheck;
  return (
    <section
      aria-label={t("trust.label")}
      className="rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)]"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className="tap flex min-h-10 w-full items-center gap-2 rounded-[var(--radius)] px-3 py-1.5 text-left text-xs text-[var(--color-fg)] hover:bg-[var(--color-surface-2)]"
      >
        <Icon
          size={15}
          className={cn(
            "shrink-0",
            weak ? "text-[var(--color-warn)]" : "text-[var(--color-good)]",
          )}
          aria-hidden
        />
        <span className="flex min-w-0 flex-1 flex-wrap gap-y-0.5 font-medium">
          {facts.map((f, i) => (
            <span key={f.key}>
              <span className={cn(f.warn && "text-[var(--color-warn)]")}>
                {f.text}
              </span>
              {i < facts.length - 1 && (
                <span className="px-1.5 text-[var(--color-faint)]" aria-hidden>
                  ·
                </span>
              )}
            </span>
          ))}
        </span>
        <span className="shrink-0 text-[var(--color-muted)] max-sm:sr-only">
          {t(open ? "trust.hide" : "trust.show")}
        </span>
        <ChevronDown
          size={14}
          className={cn(
            "shrink-0 text-[var(--color-muted)] transition-transform",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>

      <div
        id={panelId}
        hidden={!open}
        className="space-y-5 border-t border-[var(--color-border)] px-3 pb-4 pt-3.5"
      >
        {(quality || grounding) && (
          <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
            {grounding && (
              <Detail title={t("trust.claimsTitle")}>
                <ul className="space-y-1 text-xs">
                  {VERDICTS.filter((v) => grounding[v] > 0).map((v) => (
                    <li key={v} className="flex justify-between gap-3">
                      <VerdictText verdict={v} />
                      <span className="tabular-nums text-[var(--color-fg)]">
                        {grounding[v]}
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-xs leading-relaxed text-[var(--color-muted)]">
                  {t("trust.claimsHint")}
                </p>
              </Detail>
            )}
            {quality && (
              <Detail title={t("quality.title")}>
                <div className="space-y-1.5">
                  <MiniBar
                    label={t("quality.precision")}
                    value={quality.citation_precision}
                  />
                  <MiniBar
                    label={t("quality.coverage")}
                    value={quality.citation_coverage}
                  />
                  {quality.answer_relevance !== null &&
                    !quality.embeddings_degraded && (
                      <MiniBar
                        label={t("quality.relevance")}
                        value={quality.answer_relevance}
                      />
                    )}
                  <MiniBar
                    label={t("quality.diversity")}
                    value={quality.source_diversity}
                  />
                </div>
                <p className="mt-2 text-xs leading-relaxed text-[var(--color-muted)]">
                  {quality.reranker_degraded && `${t("quality.degraded")}. `}
                  {t("quality.caveat")}
                </p>
              </Detail>
            )}
          </div>
        )}
        {consensus && (
          <Detail title={t("report.consensus")}>
            <Markdown text={consensus} className="text-sm! leading-relaxed!" />
          </Detail>
        )}
        {disagreements && (
          <Detail title={t("report.disagreements")}>
            <Markdown
              text={disagreements}
              className="text-sm! leading-relaxed!"
            />
          </Detail>
        )}
      </div>
    </section>
  );
}

function Detail({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <h3 className="mb-1.5 text-xs font-semibold text-[var(--color-fg)]">
        {title}
      </h3>
      {children}
    </div>
  );
}
