import { cn } from "../../lib/cn";

/** A 0-100 score as a small number; only good ones get a colour. */
export function ScoreChip({
  value,
  label,
  className,
}: {
  value: number;
  /** What the number means, for screen readers and the tooltip. */
  label: string;
  className?: string;
}) {
  const score = Math.round(Math.max(0, Math.min(100, value)));
  return (
    <span
      title={`${label}: ${score}/100`}
      className={cn(
        "inline-flex h-6 min-w-8 shrink-0 items-center justify-center rounded-md px-1.5 text-xs font-semibold tabular-nums",
        score >= 70
          ? "bg-[color-mix(in_srgb,var(--color-good)_14%,transparent)] text-[var(--color-good)]"
          : "bg-[var(--color-elevated)] text-[var(--color-fg)]",
        className,
      )}
    >
      <span className="sr-only">{label}: </span>
      {score}
    </span>
  );
}

/** One signal of a score (0-1) as a labelled bar. */
export function MiniBar({ label, value }: { label: string; value: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div className="flex items-center gap-2 text-[11px]">
      <span className="w-24 shrink-0 text-[var(--color-muted)]">{label}</span>
      <div
        className="h-1 flex-1 overflow-hidden rounded-full bg-[var(--color-border-strong)]"
        aria-hidden
      >
        <div
          className="h-full rounded-full bg-[var(--color-accent-text)]"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="w-6 shrink-0 text-right tabular-nums text-[var(--color-muted)]">
        {pct}
      </span>
    </div>
  );
}
