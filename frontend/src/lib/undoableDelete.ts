import { useSyncExternalStore } from "react";
import { dismissToast, toast } from "../components/ui/toast";
import { errorText } from "./errors";
import type { T } from "./i18n";

const UNDO_MS = 6000;

// Outside React: a delete goes through even if the user leaves the page.
const waiting = new Map<string, () => void>();
let hidden: ReadonlySet<string> = new Set();
const listeners = new Set<() => void>();

function setHidden(key: string, on: boolean) {
  const next = new Set(hidden);
  if (on) next.add(key);
  else next.delete(key);
  hidden = next;
  listeners.forEach((fn) => fn());
}

/**
 * Hides an item right away and deletes it once the offer to undo has passed.
 * Lists leave out what `usePendingDeletes` returns.
 */
export function deleteWithUndo({
  key,
  message,
  run,
  onDone,
  t,
}: {
  key: string;
  message: string;
  run: () => Promise<unknown>;
  /** Called after a successful delete, before the item is unhidden. */
  onDone?: () => unknown;
  t: T;
}) {
  if (hidden.has(key)) return;
  setHidden(key, true);

  const commit = async () => {
    window.clearTimeout(timer);
    waiting.delete(key);
    dismissToast(id);
    try {
      await run();
      await onDone?.();
    } catch (e) {
      toast({
        tone: "danger",
        text: t("delete.failed"),
        detail: errorText(e, t),
      });
    }
    setHidden(key, false);
  };
  const timer = window.setTimeout(commit, UNDO_MS);
  waiting.set(key, commit);
  const id = toast({
    text: message,
    durationMs: UNDO_MS,
    action: {
      label: t("delete.undo"),
      onClick: () => {
        window.clearTimeout(timer);
        waiting.delete(key);
        setHidden(key, false);
      },
    },
  });
}

window.addEventListener("pagehide", () => waiting.forEach((commit) => commit()));

export function usePendingDeletes(): ReadonlySet<string> {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    () => hidden,
  );
}
