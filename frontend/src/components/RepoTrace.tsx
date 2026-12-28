import {
  BarChart3,
  CheckCircle2,
  FileText,
  GitCompare,
  type LucideIcon,
  Search,
  ListChecks,
  Sparkles,
} from "lucide-react";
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

const NODE_ICON: Record<string, LucideIcon> = {
  planner: ListChecks,
  discovery: Search,
  enrich: Sparkles,
  ranker: BarChart3,
  explainer: FileText,
  comparator: GitCompare,
  finalizer: CheckCircle2,
};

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

  const started = new Set<string>();
  const finished = new Set<string>();
  for (const ev of events) {
    const node = ev.node ?? inferRepoNode(ev);
    if (!node) continue;
    if (ev.type === "node_started") started.add(node);
    if (ev.type === "node_finished") finished.add(node);
    // any domain frame implies the node started
    started.add(node);
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {REPO_NODE_ORDER.map((node) => {
        const Icon = NODE_ICON[node];
        const isActive = activeNode === node;
        const isDone = finished.has(node) && !isActive;
        const isStarted = started.has(node);
        return (
          <div
            key={node}
            className={cn(
              "flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-colors",
              isActive
                ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-accent)]"
                : isDone
                  ? "border-[color-mix(in_srgb,var(--color-good)_40%,transparent)] text-[var(--color-good)]"
                  : isStarted
                    ? "border-[var(--color-border-strong)] text-[var(--color-fg)]"
                    : "border-[var(--color-border)] text-[var(--color-faint)]",
            )}
          >
            {isActive ? (
              <Spinner size={13} />
            ) : isDone ? (
              <CheckCircle2 size={13} />
            ) : (
              <Icon size={13} />
            )}
            {nodeLabel(node, t)}
          </div>
        );
      })}
    </div>
  );
}
