import { useSyncExternalStore } from "react";
import { AlertTriangle, CheckCircle2, X } from "lucide-react";
import { useLang } from "../../lib/i18n";

export interface ToastOptions {
  text: string;
  /** Second line, e.g. what the server said. */
  detail?: string;
  tone?: "info" | "danger";
  action?: { label: string; onClick: () => void };
  durationMs?: number;
}

interface Toast extends ToastOptions {
  id: number;
}

let toasts: readonly Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();

function update(next: readonly Toast[]) {
  toasts = next;
  listeners.forEach((fn) => fn());
}

export function dismissToast(id: number) {
  if (toasts.some((x) => x.id === id)) update(toasts.filter((x) => x.id !== id));
}

/** Shows a short message; callable from anywhere. Returns its id. */
export function toast(options: ToastOptions): number {
  const id = nextId++;
  update([...toasts, { ...options, id }].slice(-3));
  const ms = options.durationMs ?? (options.tone === "danger" ? 9000 : 5000);
  window.setTimeout(() => dismissToast(id), ms);
  return id;
}

/** Renders the messages; one instance, next to the routes. */
export function Toaster() {
  const { t } = useLang();
  const items = useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    () => toasts,
  );
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-x-0 bottom-[calc(var(--tabbar-h)+0.75rem)] z-[60] flex flex-col items-center gap-2 px-3"
    >
      {items.map((item) => (
        <div
          key={item.id}
          className="animate-in pointer-events-auto flex w-full max-w-sm items-center gap-2.5 rounded-[var(--radius)] border border-[var(--color-border-strong)] bg-[var(--color-elevated)] py-2 pl-3 pr-1.5 text-[13px] text-[var(--color-fg)] shadow-xl"
        >
          {item.tone === "danger" ? (
            <AlertTriangle
              size={15}
              className="shrink-0 text-[var(--color-danger)]"
              aria-hidden
            />
          ) : (
            <CheckCircle2
              size={15}
              className="shrink-0 text-[var(--color-good)]"
              aria-hidden
            />
          )}
          <div className="min-w-0 flex-1">
            <p className="break-words">{item.text}</p>
            {item.detail && (
              <p className="break-words text-xs text-[var(--color-muted)]">
                {item.detail}
              </p>
            )}
          </div>
          {item.action && (
            <button
              type="button"
              onClick={() => {
                item.action?.onClick();
                dismissToast(item.id);
              }}
              className="tap h-8 shrink-0 rounded-md px-2.5 text-[13px] font-medium text-[var(--color-accent-text)] hover:bg-[var(--color-surface-2)]"
            >
              {item.action.label}
            </button>
          )}
          <button
            type="button"
            onClick={() => dismissToast(item.id)}
            aria-label={t("common.close")}
            className="tap inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--color-muted)] hover:bg-[var(--color-surface-2)] hover:text-[var(--color-fg)]"
          >
            <X size={14} aria-hidden />
          </button>
        </div>
      ))}
    </div>
  );
}
