import { Gauge } from "lucide-react";
import { api } from "../lib/api";
import { formatPercent, formatRange, percentLeft } from "../lib/format";
import { useLang } from "../lib/i18n";
import { cliLabel } from "../lib/models";
import { useOptional } from "../lib/optional";
import type {
  CliProviderStatus,
  EstimateQuery,
  UsageEstimate,
} from "../lib/types";
import { limitLabel } from "./LimitMeter";
import { cn } from "../lib/cn";

/** What a run will probably use; null on a backend that cannot tell. */
export function useEstimate(query: EstimateQuery | null): UsageEstimate | null {
  return useOptional(query && JSON.stringify(query), () =>
    api.estimate(query!),
  );
}

/** "About 12–20 model calls", what that is based on, and what the plan has left. */
export function RunEstimate({
  estimate: e,
  cli,
  className,
}: {
  estimate: UsageEstimate | null;
  cli?: CliProviderStatus;
  className?: string;
}) {
  const { t, lang } = useLang();
  if (!e) return null;
  const tightest = [...(cli?.limits ?? [])].sort(
    (a, b) => b.used_percent - a.used_percent,
  )[0];
  const left = tightest && percentLeft(tightest.used_percent);
  return (
    <div
      className={cn(
        "flex items-start gap-2 text-xs leading-relaxed text-[var(--color-muted)]",
        className,
      )}
    >
      <Gauge size={14} className="mt-0.5 shrink-0" aria-hidden />
      <p className="min-w-0">
        <span className="font-medium text-[var(--color-fg)]">
          {t("estimate.calls", {
            n: formatRange(e.calls_min, e.calls_max, lang),
          })}
        </span>
        {e.tokens_min !== null && e.tokens_max !== null && (
          <>
            {", "}
            {t("estimate.tokens", {
              n: formatRange(e.tokens_min, e.tokens_max, lang),
            })}
          </>
        )}
        {". "}
        {e.basis === "history"
          ? t("estimate.history", { n: e.runs_considered })
          : t("estimate.preset")}
        {tightest && (
          <>
            {" "}
            <span
              className={left <= 25 ? "text-[var(--color-warn)]" : undefined}
            >
              {t("estimate.left", {
                name: cliLabel(cli!.id),
                limit: limitLabel(tightest, t),
                percent: formatPercent(left, lang),
              })}
            </span>
          </>
        )}
      </p>
    </div>
  );
}
