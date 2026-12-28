import { useLang } from "../lib/i18n";
import { formatPercent, formatReset, percentLeft } from "../lib/format";
import { useNow } from "../lib/useNow";
import type { CliLimit } from "../lib/types";
import type { T } from "../lib/i18n";
import { cn } from "../lib/cn";

/** The window's name; ids we know are translated, the rest use the CLI's label. */
export function limitLabel(limit: Pick<CliLimit, "id" | "label">, t: T) {
  const key = `limits.window.${limit.id}`;
  const label = t(key);
  return label === key ? limit.label || limit.id : label;
}

export function LimitMeter({ limit }: { limit: CliLimit }) {
  const { t, lang } = useLang();
  const now = useNow();
  const left = percentLeft(limit.used_percent);
  const label = limitLabel(limit, t);
  const reset = formatReset(limit.resets_at, now, lang, t);
  const value = t("limits.left", { percent: formatPercent(left, lang) });
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-3 text-xs">
        <span className="min-w-0 truncate font-medium text-[var(--color-fg)]">
          {label}
        </span>
        <span className="shrink-0 tabular-nums text-[var(--color-fg)]">
          {value}
        </span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={left}
        aria-valuetext={reset ? `${value}, ${reset}` : value}
        className="h-1.5 overflow-hidden rounded-full bg-[var(--color-border-strong)]"
      >
        <div
          className={cn(
            "h-full rounded-full transition-[width] duration-300",
            left > 25
              ? "bg-[var(--color-accent-text)]"
              : left > 5
                ? "bg-[var(--color-warn)]"
                : "bg-[var(--color-danger)]",
          )}
          style={{ width: `${left}%` }}
        />
      </div>
      {reset && (
        <p className="mt-1 text-[11px] text-[var(--color-muted)]">{reset}</p>
      )}
    </div>
  );
}
