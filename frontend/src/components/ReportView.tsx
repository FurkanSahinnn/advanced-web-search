import { useEffect, useRef, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import type { ReportOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { langKey } from "../lib/languages";
import type { Block, Heading } from "../lib/markdown";
import { cn } from "../lib/cn";
import { MarkdownBlocks } from "./report/Markdown";
import { Contents, goToHeading } from "./report/Contents";
import { TrustBar } from "./report/TrustBar";
import { Spinner } from "./ui/spinner";

export function ReportView({
  report,
  blocks,
  headings,
  streaming,
  note,
  reports,
  onLangChange,
  conflicts,
  checking,
  header,
  opinion,
  footer,
  showContents,
  onActiveHeading,
  className,
}: {
  /** The finished report; null while its text is still streaming in. */
  report: ReportOut | null;
  blocks: Block[];
  headings: Heading[];
  streaming: boolean;
  /** One line about what is happening to the report right now. */
  note?: string | null;
  reports: ReportOut[];
  onLangChange: (lang: string) => void;
  conflicts: number;
  checking: boolean;
  /** Warnings that have to be seen before anything else. */
  header?: ReactNode;
  /** What a second model said, next to the result of the first check. */
  opinion?: ReactNode;
  /** Offers for someone who has read the report. */
  footer?: ReactNode;
  /** Include the table of contents, where it has no place beside the report. */
  showContents: boolean;
  onActiveHeading: (id: string | null) => void;
  className?: string;
}) {
  const { t } = useLang();
  const scroller = useRef<HTMLDivElement>(null);

  // Tells which heading the reader has reached.
  useEffect(() => {
    const el = scroller.current;
    if (!el || headings.length === 0) return;
    let frame = 0;
    const measure = () => {
      frame = 0;
      if (el.clientHeight === 0) return; // behind another tab
      const line = el.getBoundingClientRect().top + 96;
      let reached = headings[0].id;
      for (const h of headings) {
        const top = document.getElementById(h.id)?.getBoundingClientRect().top;
        if (top !== undefined && top <= line) reached = h.id;
      }
      // The last sections may be too short to ever get to the top.
      const atEnd = el.scrollTop + el.clientHeight >= el.scrollHeight - 2;
      if (atEnd && el.scrollTop > 0) reached = headings[headings.length - 1].id;
      onActiveHeading(reached);
    };
    const onScroll = () => {
      frame ||= requestAnimationFrame(measure);
    };
    measure();
    el.addEventListener("scroll", onScroll, { passive: true });
    // Also fires when the tab is shown again.
    const resize = new ResizeObserver(onScroll);
    resize.observe(el);
    return () => {
      resize.disconnect();
      el.removeEventListener("scroll", onScroll);
      cancelAnimationFrame(frame);
    };
  }, [headings, onActiveHeading]);

  return (
    <div
      ref={scroller}
      className={cn("scrollbar-thin relative h-full overflow-y-auto", className)}
    >
      <div className="mx-auto w-full max-w-[44rem] px-4 pb-16 pt-4 sm:px-6">
        {header}
        {reports.length > 1 && (
          <div
            role="group"
            aria-label={t("export.language")}
            className="mb-3 flex flex-wrap gap-1.5"
          >
            {reports.map((r) => {
              const active = r.language === report?.language;
              return (
                <button
                  key={r.language}
                  type="button"
                  onClick={() => onLangChange(r.language)}
                  aria-pressed={active}
                  className={cn(
                    "tap h-8 rounded-[var(--radius)] border px-3 text-xs font-medium transition-colors",
                    active
                      ? "border-[var(--color-accent-text)] bg-[var(--color-accent-soft)] text-[var(--color-fg)]"
                      : "border-[var(--color-border-strong)] text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                  )}
                >
                  {t(langKey(r.language))}
                </button>
              );
            })}
          </div>
        )}

            {report && (
              <TrustBar
                report={report}
                conflicts={conflicts}
                checking={checking}
              />
            )}
            {opinion && <div className="mt-2">{opinion}</div>}
            {note && (
              <p className="mt-3 flex items-center gap-2 text-xs text-[var(--color-muted)]">
                <Spinner size={13} /> {note}
              </p>
            )}
            {showContents && headings.length > 0 && (
              <details className="group mt-2 rounded-[var(--radius)] border border-[var(--color-border)]">
                <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between px-3 text-xs font-medium text-[var(--color-fg)] [&::-webkit-details-marker]:hidden">
                  {t("report.contents")}
                  <ChevronDown
                    size={14}
                    className="text-[var(--color-muted)] transition-transform group-open:rotate-180"
                    aria-hidden
                  />
                </summary>
                <Contents
                  headings={headings}
                  onSelect={goToHeading}
                  className="border-t border-[var(--color-border)] p-1"
                />
              </details>
            )}
            <article
              lang={report?.language}
              dir="auto"
              className={cn(
                "report-prose mt-6",
                streaming && !report && "stream-caret",
              )}
            >
              <MarkdownBlocks blocks={blocks} />
            </article>
            {footer && <div className="mt-10">{footer}</div>}
      </div>
    </div>
  );
}
