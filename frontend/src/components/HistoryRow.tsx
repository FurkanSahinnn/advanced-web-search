import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Trash2 } from "lucide-react";
import { useLang } from "../lib/i18n";
import { StatusBadge } from "./StatusBadge";

/** An earlier run in a list: a link over the whole row and a delete button. */
export function HistoryRow({
  to,
  title,
  meta,
  status,
  onDelete,
}: {
  to: string;
  title: string;
  meta?: ReactNode;
  status: string;
  onDelete: () => void;
}) {
  const { t } = useLang();
  return (
    <li className="group relative flex items-center gap-3 px-3 py-2.5 transition-colors hover:bg-[var(--color-surface-2)]">
      <div className="min-w-0 flex-1">
        <Link
          to={to}
          className="line-clamp-2 text-sm font-medium leading-snug text-[var(--color-fg)] after:absolute after:inset-0 focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-[var(--color-accent-text)] focus-visible:outline-none"
        >
          {title}
        </Link>
        {meta && (
          <p className="mt-0.5 truncate text-xs text-[var(--color-muted)]">
            {meta}
          </p>
        )}
      </div>
      <StatusBadge status={status} />
      <button
        type="button"
        onClick={onDelete}
        aria-label={`${t("common.delete")}: ${title}`}
        className="tap relative -mr-1.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--color-muted)] transition-opacity hover:bg-[var(--color-elevated)] hover:text-[var(--color-danger)] focus-visible:opacity-100 group-focus-within:opacity-100 pointer-fine:opacity-0 pointer-fine:group-hover:opacity-100"
      >
        <Trash2 size={15} aria-hidden />
      </button>
    </li>
  );
}

export const HISTORY_LIST =
  "divide-y divide-[var(--color-border)] overflow-hidden rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)]";
