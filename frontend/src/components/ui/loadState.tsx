import type { ReactNode } from "react";
import { errorText } from "../../lib/errors";
import { useLang } from "../../lib/i18n";
import { Button } from "./button";
import { Notice } from "./notice";

/** A list that could not be loaded; not to be mistaken for an empty one. */
export function LoadError({
  title,
  error,
  onRetry,
}: {
  title: string;
  error: unknown;
  onRetry: () => void;
}) {
  const { t } = useLang();
  return (
    <Notice tone="danger" title={title}>
      <span className="block break-words">{errorText(error, t)}</span>
      <Button
        variant="secondary"
        size="sm"
        onClick={onRetry}
        className="mt-2.5"
      >
        {t("common.retry")}
      </Button>
    </Notice>
  );
}

/** Nothing there yet, or nothing left after filtering. */
export function EmptyNote({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-[var(--radius)] border border-dashed border-[var(--color-border-strong)] px-4 py-8 text-center text-xs leading-relaxed text-[var(--color-muted)]">
      {children}
    </div>
  );
}
