import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { useLang } from "../../lib/i18n";
import { cn } from "../../lib/cn";

/**
 * A modal on the native <dialog>, which keeps the focus inside, makes the page
 * behind it inert, closes on Escape and hands the focus back at the end.
 * Mount it to open it.
 */
export function Dialog({
  title,
  onClose,
  children,
  className = "max-w-md",
}: {
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  /** Has to set the maximum width. */
  className?: string;
}) {
  const { t } = useLang();
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  // A layout effect: its clean-up still finds the dialog in the page, which
  // close() needs in order to hand the focus back.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!el.open) el.showModal();
    return () => el.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onMouseDown={(e) => {
        // The backdrop belongs to the element itself.
        if (e.target === e.currentTarget) onClose();
      }}
      className={cn(
        "m-auto max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] overflow-hidden rounded-xl border border-[var(--color-border-strong)] bg-[var(--color-surface)] p-0 text-[var(--color-fg)] shadow-2xl backdrop:bg-black/50 open:flex open:flex-col",
        className,
      )}
    >
      <header className="flex shrink-0 items-start justify-between gap-3 border-b border-[var(--color-border)] py-2 pl-4 pr-2">
        <h2
          id={titleId}
          className="min-w-0 break-words py-1.5 text-sm font-semibold"
        >
          {title}
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label={t("common.close")}
          className="tap inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--color-muted)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-fg)]"
        >
          <X size={16} aria-hidden />
        </button>
      </header>
      {children}
    </dialog>
  );
}
