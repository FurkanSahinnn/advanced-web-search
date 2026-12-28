import { llmErrorTitle } from "../lib/errors";
import { knownMessage } from "../lib/events";
import { useLang } from "../lib/i18n";
import { providerLabel } from "../lib/models";
import type { RunWarning } from "../lib/sse";
import { Notice } from "./ui/notice";

/** Model failures the run got around on its own; repeats are counted. */
export function RunWarnings({ warnings }: { warnings: RunWarning[] }) {
  const { t } = useLang();
  if (warnings.length === 0) return null;

  const counted = new Map<string, { warning: RunWarning; n: number }>();
  for (const w of warnings) {
    const key = `${w.provider}|${w.kind}|${w.message}`;
    counted.set(key, { warning: w, n: (counted.get(key)?.n ?? 0) + 1 });
  }
  const rows = [...counted.values()].reverse();
  const line = ({ warning: w, n }: (typeof rows)[number]) => (
    <>
      <span className="font-medium text-[var(--color-fg)]">
        {[w.provider && providerLabel(w.provider), llmErrorTitle(w.kind, t)]
          .filter(Boolean)
          .join(": ")}
        {n > 1 && ` (×${n})`}
      </span>
      {". "}
      {t("warnings.goesOn")}
      {w.message && !knownMessage(w.message, t) && (
        <span className="block break-words opacity-80">
          {t("common.detail", { text: w.message })}
        </span>
      )}
    </>
  );

  return (
    <div className="shrink-0 border-b border-[var(--color-border)] px-4 py-2">
      <Notice tone="warn" className="border-0! bg-transparent! p-0!">
        {line(rows[0])}
        {rows.length > 1 && (
          <details className="mt-1">
            <summary className="cursor-pointer text-[var(--color-fg)]">
              {t("warnings.more", { n: rows.length - 1 })}
            </summary>
            <ul className="mt-1 space-y-1">
              {rows.slice(1).map((r, i) => (
                <li key={i}>{line(r)}</li>
              ))}
            </ul>
          </details>
        )}
      </Notice>
    </div>
  );
}
