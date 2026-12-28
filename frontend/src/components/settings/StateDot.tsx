import { cn } from "../../lib/cn";

export type DotTone = "good" | "warn" | "danger" | "off";

const TONE: Record<DotTone, string> = {
  good: "bg-[var(--color-good)]",
  warn: "bg-[var(--color-warn)]",
  danger: "bg-[var(--color-danger)]",
  off: "bg-[var(--color-faint)]",
};

/** Decorative: the state is always written next to it. */
export function StateDot({
  tone,
  className,
}: {
  tone: DotTone;
  className?: string;
}) {
  return (
    <span
      aria-hidden
      className={cn("h-2 w-2 shrink-0 rounded-full", TONE[tone], className)}
    />
  );
}
