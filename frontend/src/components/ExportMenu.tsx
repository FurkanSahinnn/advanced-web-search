import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown, Download } from "lucide-react";
import { api } from "../lib/api";
import { useLang } from "../lib/i18n";
import { langKey } from "../lib/languages";
import type { ExportFormat } from "../lib/types";
import { Button } from "./ui/button";
import { cn } from "../lib/cn";

const ITEMS: { format: ExportFormat; labelKey: string }[] = [
  { format: "html", labelKey: "export.html" },
  { format: "markdown", labelKey: "export.markdown" },
  { format: "bibtex", labelKey: "export.bibtex" },
  { format: "ris", labelKey: "export.ris" },
  { format: "csl", labelKey: "export.csl" },
];

// The other formats describe the sources only, so they have no language.
const LANG_AWARE_FORMATS: ReadonlySet<ExportFormat> = new Set<ExportFormat>([
  "markdown",
  "html",
]);

const ITEM =
  "tap flex w-full items-center px-3 py-2 text-left text-[13px] text-[var(--color-fg)] hover:bg-[var(--color-surface-2)] focus-visible:-outline-offset-2";

/** Downloads of a report and its references. */
export function ExportMenu({
  runId,
  disabled,
  languages = [],
  activeLang,
}: {
  runId: number | null;
  disabled?: boolean;
  languages?: string[];
  /** The language being read, used until another one is picked. */
  activeLang?: string;
}) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const lang =
    picked && languages.includes(picked) ? picked : (activeLang ?? languages[0]);

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      wrap.current?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const withLang = (url: string, format: ExportFormat) =>
    lang && LANG_AWARE_FORMATS.has(format)
      ? `${url}&lang=${encodeURIComponent(lang)}`
      : url;

  return (
    <div
      ref={wrap}
      className="relative"
      onBlur={(e) => {
        const to = e.relatedTarget;
        if (to && !e.currentTarget.contains(to)) setOpen(false);
      }}
    >
      <Button
        variant="secondary"
        size="sm"
        disabled={disabled || runId === null}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        aria-label={t("export.menu")}
      >
        <Download size={14} aria-hidden />
        <span className="max-sm:hidden">{t("export.menu")}</span>
        <ChevronDown size={13} className="max-sm:hidden" aria-hidden />
      </Button>

      {open && runId !== null && (
        <div
          id={panelId}
          className="absolute right-0 z-30 mt-1 w-60 overflow-hidden rounded-[var(--radius)] border border-[var(--color-border-strong)] bg-[var(--color-elevated)] py-1 shadow-lg"
        >
          {languages.length > 1 && (
            <div
              role="group"
              aria-label={t("export.language")}
              className="mb-1 flex flex-wrap gap-1 border-b border-[var(--color-border)] px-2 pb-2 pt-1"
            >
              {languages.map((code) => (
                <button
                  key={code}
                  type="button"
                  aria-pressed={code === lang}
                  onClick={() => setPicked(code)}
                  className={cn(
                    "tap h-7 rounded-md px-2 text-xs font-medium",
                    code === lang
                      ? "bg-[var(--color-accent-soft)] text-[var(--color-accent-text)]"
                      : "text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                  )}
                >
                  {t(langKey(code))}
                </button>
              ))}
            </div>
          )}
          {/* The page opens the print dialog by itself; "Save as PDF" is there. */}
          <a
            href={withLang(
              `/api/runs/${runId}/export?format=html&print=true&kept_only=true`,
              "html",
            )}
            target="_blank"
            rel="noreferrer noopener"
            onClick={() => setOpen(false)}
            className={ITEM}
          >
            <span>
              {t("export.pdf")}
              <span className="block text-xs text-[var(--color-muted)]">
                {t("export.pdf.hint")}
              </span>
            </span>
          </a>
          {ITEMS.map((it) => (
            <a
              key={it.format}
              href={withLang(api.exportUrl(runId, it.format, true), it.format)}
              download
              target={it.format === "html" ? "_blank" : undefined}
              rel="noreferrer noopener"
              onClick={() => setOpen(false)}
              className={ITEM}
            >
              {t(it.labelKey)}
            </a>
          ))}
        </div>
      )}
    </div>
  );
}
