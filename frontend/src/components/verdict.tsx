import {
  Check,
  CircleDashed,
  CircleHelp,
  Link2,
  Link2Off,
  X,
  type LucideIcon,
} from "lucide-react";
import type { LinkState } from "../lib/evidence";
import type { CitationVerdict } from "../lib/types";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";

const VERDICT: Record<CitationVerdict, { icon: LucideIcon; text: string }> = {
  supported: { icon: Check, text: "text-[var(--color-good)]" },
  partial: { icon: CircleDashed, text: "text-[var(--color-warn)]" },
  unsupported: { icon: X, text: "text-[var(--color-danger)]" },
  unverifiable: { icon: CircleHelp, text: "text-[var(--color-muted)]" },
};

const LINK: Record<LinkState, { icon: LucideIcon; text: string }> = {
  alive: { icon: Link2, text: "text-[var(--color-muted)]" },
  dead: { icon: Link2Off, text: "text-[var(--color-danger)]" },
  unknown: { icon: CircleHelp, text: "text-[var(--color-muted)]" },
};

function IconText({
  icon: Icon,
  className,
  children,
}: {
  icon: LucideIcon;
  className: string;
  children: string;
}) {
  return (
    <span className={cn("inline-flex items-center gap-1", className)}>
      <Icon size={12} className="shrink-0" aria-hidden />
      {children}
    </span>
  );
}

/** What the source says about the claims that cite it. */
export function VerdictText({
  verdict,
  className,
}: {
  verdict: CitationVerdict;
  className?: string;
}) {
  const { t } = useLang();
  const { icon, text } = VERDICT[verdict];
  return (
    <IconText icon={icon} className={cn(text, className)}>
      {t(`verify.${verdict}`)}
    </IconText>
  );
}

/** Whether the page of a source still exists. */
export function LinkStateText({
  state,
  className,
}: {
  state: LinkState;
  className?: string;
}) {
  const { t } = useLang();
  const { icon, text } = LINK[state];
  return (
    <IconText icon={icon} className={cn(text, className)}>
      {t(`link.${state}`)}
    </IconText>
  );
}
