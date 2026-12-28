import { Check, Circle } from "lucide-react";
import type { ResearchEvent } from "../lib/types";
import { nodeLabel } from "../lib/events";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";
import { Spinner } from "./ui/spinner";

const REPO_NODE_ORDER = [
  "planner",
  "discovery",
  "enrich",
  "ranker",
  "explainer",
  "comparator",
  "finalizer",
] as const;

/** Map a frame with no explicit node to its owning repo node. */
export function inferRepoNode(ev: ResearchEvent): string | null {
  switch (ev.type) {
    case "plan":
      return "planner";
    case "repo_found":
    case "rate_limit":
      return "discovery";
    case "repo_scored":
      return "ranker";
    case "repo_card":
      return "explainer";
    case "repo_comparison":
      return "comparator";
    case "repo_finished":
      return "finalizer";
    default:
      return null;
  }
}

export function RepoTrace({
  events,
  activeNode,
}: {
  events: ResearchEvent[];
  activeNode: string | null;
}) {
  const { t } = useLang();

  const finished = new Set<string>();
  for (const ev of events) {
    const node = ev.node ?? inferRepoNode(ev);
    if (!node) continue;
    if (ev.type === "node_finished") finished.add(node);
  }

  return (
    <ol className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
      {REPO_NODE_ORDER.map((node) => {
        const active = activeNode === node;
        const done = finished.has(node) && !active;
        return (
          <li
            key={node}
            aria-current={active ? "step" : undefined}
            className={cn(
              "flex items-center gap-1.5",
              active
                ? "font-semibold text-[var(--color-fg)]"
                : "text-[var(--color-muted)]",
            )}
          >
            {active ? (
              <Spinner size={13} />
            ) : done ? (
              <Check
                size={13}
                className="text-[var(--color-good)]"
                aria-hidden
              />
            ) : (
              <Circle size={7} className="mx-[3px]" aria-hidden />
            )}
            {nodeLabel(node, t)}
            {done && <span className="sr-only">, {t("trace.state.done")}</span>}
          </li>
        );
      })}
    </ol>
  );
}
