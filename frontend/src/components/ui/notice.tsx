import {
  AlertTriangle,
  CheckCircle2,
  Info,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export type NoticeTone = "info" | "good" | "warn" | "danger";

const ICON: Record<NoticeTone, LucideIcon> = {
  info: Info,
  good: CheckCircle2,
  warn: AlertTriangle,
  danger: XCircle,
};

// Literal class names, so Tailwind can see them.
const BOX: Record<NoticeTone, string> = {
  info: "border-[var(--color-border-strong)] bg-[var(--color-surface-2)]",
  good: "border-[color-mix(in_srgb,var(--color-good)_35%,transparent)] bg-[color-mix(in_srgb,var(--color-good)_8%,transparent)]",
  warn: "border-[color-mix(in_srgb,var(--color-warn)_35%,transparent)] bg-[color-mix(in_srgb,var(--color-warn)_8%,transparent)]",
  danger:
    "border-[color-mix(in_srgb,var(--color-danger)_40%,transparent)] bg-[color-mix(in_srgb,var(--color-danger)_9%,transparent)]",
};
const ACCENT: Record<NoticeTone, string> = {
  info: "text-[var(--color-muted)]",
  good: "text-[var(--color-good)]",
  warn: "text-[var(--color-warn)]",
  danger: "text-[var(--color-danger)]",
};

/** A short message with a tone. Errors interrupt screen readers, the rest wait. */
export function Notice({
  tone = "info",
  title,
  children,
  action,
  className,
}: {
  tone?: NoticeTone;
  title?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const Icon = ICON[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn(
        "flex items-start gap-2.5 rounded-[var(--radius)] border px-3 py-2.5 text-xs leading-relaxed",
        BOX[tone],
        className,
      )}
    >
      <Icon
        size={15}
        className={cn("mt-0.5 shrink-0", ACCENT[tone])}
        aria-hidden
      />
      <div className="min-w-0 flex-1 space-y-1">
        {title && (
          <p className="text-[13px] font-medium text-[var(--color-fg)]">
            {title}
          </p>
        )}
        {children && (
          <div className="break-words text-[var(--color-muted)]">
            {children}
          </div>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
