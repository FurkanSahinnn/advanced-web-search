import { useEffect, useState } from "react";
import { Check, Copy } from "lucide-react";
import { useLang } from "../../lib/i18n";
import { cn } from "../../lib/cn";

/** A terminal command, or a snippet of several lines, with a copy button. */
export function CopyCommand({
  command,
  label,
  className,
}: {
  command: string;
  /** Accessible name of the button; needed when the text is long. */
  label?: string;
  className?: string;
}) {
  const { t } = useLang();
  const [result, setResult] = useState<"copied" | "failed" | null>(null);

  const block = command.includes("\n");

  useEffect(() => {
    if (!result) return;
    const id = setTimeout(() => setResult(null), 2000);
    return () => clearTimeout(id);
  }, [result]);

  const copy = async () => {
    try {
      // Unavailable on plain http from another machine.
      await navigator.clipboard.writeText(command);
      setResult("copied");
    } catch {
      setResult("failed");
    }
  };

  return (
    <div
      className={cn(
        "flex gap-2 rounded-[var(--radius)] border border-[var(--color-border-strong)] bg-[var(--color-bg)] py-1 pl-3 pr-1",
        block ? "items-start" : "items-center",
        className,
      )}
    >
      <code
        className={cn(
          "scrollbar-thin min-w-0 flex-1 select-all overflow-x-auto font-mono text-xs text-[var(--color-fg)]",
          block ? "whitespace-pre py-2 leading-relaxed" : "whitespace-nowrap",
        )}
      >
        {command}
      </code>
      <button
        type="button"
        onClick={copy}
        aria-label={label ?? t("common.copyCommand", { command })}
        className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-[var(--color-muted)] transition-colors hover:bg-[var(--color-elevated)] hover:text-[var(--color-fg)]"
      >
        {result === "copied" ? (
          <Check size={13} className="text-[var(--color-good)]" aria-hidden />
        ) : (
          <Copy size={13} aria-hidden />
        )}
        <span aria-live="polite">
          {result === "copied"
            ? t("common.copied")
            : result === "failed"
              ? t("common.copyFailed")
              : t("common.copy")}
        </span>
      </button>
    </div>
  );
}
