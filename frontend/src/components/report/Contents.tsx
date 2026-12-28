import { scrollBehavior } from "../../lib/useMediaQuery";
import { useLang } from "../../lib/i18n";
import type { Heading } from "../../lib/markdown";
import { cn } from "../../lib/cn";

/** Scrolls a heading of the report to the top. */
export function goToHeading(id: string) {
  document
    .getElementById(id)
    ?.scrollIntoView({ behavior: scrollBehavior(), block: "start" });
}

/** The headings of the report as links. */
export function Contents({
  headings,
  activeId,
  onSelect,
  className,
}: {
  headings: Heading[];
  activeId?: string | null;
  onSelect: (id: string) => void;
  className?: string;
}) {
  const { t } = useLang();
  const top = Math.min(...headings.map((h) => h.level));
  return (
    <nav aria-label={t("report.contents")} className={className}>
      <ul className="space-y-px">
        {headings.map((h) => (
          <li key={h.id}>
            <a
              href={`#${h.id}`}
              aria-current={h.id === activeId ? "location" : undefined}
              onClick={(e) => {
                e.preventDefault();
                onSelect(h.id);
              }}
              className={cn(
                "flex items-center rounded-md px-2.5 py-1.5 text-[13px] leading-snug transition-colors max-lg:min-h-11",
                h.level > top && "pl-6 text-xs",
                h.id === activeId
                  ? "bg-[var(--color-elevated)] text-[var(--color-fg)]"
                  : "text-[var(--color-muted)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-fg)]",
              )}
            >
              {h.text}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
