import { useMemo, type ReactNode } from "react";
import {
  AlertTriangle,
  Check,
  Circle,
  Download,
  Gauge,
  Hand,
  RotateCcw,
  Square,
} from "lucide-react";
import type { RunCost } from "../lib/sse";
import type { ResearchEvent, RunOut } from "../lib/types";
import {
  formatElapsed,
  parseServerTime,
} from "../lib/format";
import { useLang, type T } from "../lib/i18n";
import {
  buildTrace,
  type StepPass,
  type StepState,
  type TraceStep,
} from "../lib/trace";
import { usageText } from "../lib/usage";
import { useNow } from "../lib/useNow";
import { Spinner } from "./ui/spinner";
import { cn } from "../lib/cn";

/** The steps of a run in the order they happen, with what each one achieved. */
export function AgentTrace({
  events,
  status,
  run,
  cost,
  usesPlan = false,
  className,
}: {
  events: ResearchEvent[];
  status: string;
  run: RunOut | null;
  cost: RunCost | null;
  /** The model calls count against a CLI plan instead of costing money. */
  usesPlan?: boolean;
  className?: string;
}) {
  const { t, lang } = useLang();
  const steps = useMemo(() => {
    const all = buildTrace(events, status);
    const live = ["running", "connecting", "queued", "awaiting_approval"];
    // What a stopped run did not get to is not a step of it.
    return live.includes(status)
      ? all
      : all.filter((s) => s.state !== "pending");
  }, [events, status]);
  const usage = cost ?? storedCost(run);

  return (
    <div className={cn("px-3 py-3", className)}>
      {steps.length === 0 ? (
        <p className="py-6 text-center text-xs text-[var(--color-muted)]">
          {t("trace.empty")}
        </p>
      ) : (
        <ol>
          {steps.map((step, i) => (
            <Step key={step.node} step={step} last={i === steps.length - 1} />
          ))}
        </ol>
      )}
      <dl className="mt-3 space-y-1.5 border-t border-[var(--color-border)] pt-3 text-xs text-[var(--color-muted)] empty:hidden">
        <RunTime run={run} status={status} />
        {usage && usage.calls > 0 && (
          <div className="flex items-start gap-2">
            <dt className="flex items-center gap-1.5">
              <Gauge size={13} className="shrink-0" aria-hidden />
              {t("trace.usage")}
            </dt>
            <dd className="ml-auto text-right text-[var(--color-fg)]">
              {usageText(usage, usesPlan, lang, t)}
            </dd>
          </div>
        )}
      </dl>
    </div>
  );
}

function storedCost(run: RunOut | null): RunCost | null {
  if (!run?.llm_calls) return null;
  return {
    prompt_tokens: run.tokens_in,
    completion_tokens: run.tokens_out,
    total_tokens: run.tokens_in + run.tokens_out,
    cost_usd: run.cost_usd,
    calls: run.llm_calls,
  };
}

/** How long the run has been going, or took. */
function RunTime({ run, status }: { run: RunOut | null; status: string }) {
  const { t } = useLang();
  const now = useNow(1000);
  if (!run?.started_at) return null;
  const live = status === "running" || status === "connecting";
  const end = live
    ? now
    : run.finished_at
      ? parseServerTime(run.finished_at)
      : NaN;
  const ms = end - parseServerTime(run.started_at);
  if (!(ms >= 0)) return null;
  return (
    <div className="flex items-center gap-2">
      <dt>{t(live ? "trace.running" : "trace.took")}</dt>
      <dd className="ml-auto tabular-nums text-[var(--color-fg)]">
        {formatElapsed(ms, t)}
      </dd>
    </div>
  );
}

const MARK: Record<StepState, { icon: ReactNode; className: string }> = {
  pending: {
    icon: <Circle size={8} />,
    className: "border-[var(--color-border)] text-[var(--color-faint)]",
  },
  active: {
    icon: <Spinner size={13} />,
    className: "border-[var(--color-accent-text)]",
  },
  waiting: {
    icon: <Hand size={13} />,
    className: "border-[var(--color-warn)] text-[var(--color-warn)]",
  },
  done: {
    icon: <Check size={13} strokeWidth={2.5} />,
    className:
      "border-transparent bg-[color-mix(in_srgb,var(--color-good)_16%,transparent)] text-[var(--color-good)]",
  },
  again: {
    icon: <RotateCcw size={12} />,
    className: "border-[var(--color-border-strong)] text-[var(--color-muted)]",
  },
  stopped: {
    icon: <Square size={10} fill="currentColor" />,
    className: "border-[var(--color-border-strong)] text-[var(--color-muted)]",
  },
  failed: {
    icon: <AlertTriangle size={13} />,
    className: "border-[var(--color-danger)] text-[var(--color-danger)]",
  },
};

function Step({ step, last }: { step: TraceStep; last: boolean }) {
  const { t } = useLang();
  const { node, state, passes } = step;
  const active = state === "active" || state === "waiting";
  const newest = passes[passes.length - 1];
  const looped = passes.length > 1;
  const detail =
    state === "active"
      ? t(`trace.now.${node}`)
      : state === "pending" || state === "done"
        ? null
        : t(`trace.state.${state}`);

  return (
    <li
      aria-current={active ? "step" : undefined}
      className="relative flex gap-2.5 pb-3.5 last:pb-0"
    >
      {!last && (
        <span
          aria-hidden
          className="absolute bottom-0 left-[11px] top-6 w-px bg-[var(--color-border)]"
        />
      )}
      <span
        aria-hidden
        className={cn(
          "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border",
          MARK[state].className,
        )}
      >
        {MARK[state].icon}
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <p
          className={cn(
            "flex items-baseline justify-between gap-2 text-[13px] leading-5",
            state === "pending"
              ? "text-[var(--color-muted)]"
              : "text-[var(--color-fg)]",
            active && "font-semibold",
          )}
        >
          <span>
            {t(`node.${node}`)}
            {state === "done" && (
              <span className="sr-only">, {t("trace.state.done")}</span>
            )}
          </span>
          {state === "done" && !looped && <Duration ms={newest.durationMs} />}
        </p>
        {detail && (
          <p
            className={cn(
              "text-xs leading-relaxed",
              state === "failed"
                ? "text-[var(--color-danger)]"
                : state === "waiting"
                  ? "text-[var(--color-warn)]"
                  : "text-[var(--color-muted)]",
            )}
          >
            {detail}
          </p>
        )}
        {looped ? (
          <ul className="mt-0.5 space-y-0.5 text-xs text-[var(--color-muted)]">
            {passes.map((p, i) => (
              <li key={i} className="flex items-baseline gap-1.5">
                <span className="shrink-0 font-medium text-[var(--color-fg)]">
                  {t(passLabel(node), { n: i + 1 })}
                </span>
                <span className="min-w-0 flex-1">{passText(p, t)}</span>
                <Duration ms={p.durationMs} />
              </li>
            ))}
          </ul>
        ) : (
          newest && (
            <p className="text-xs leading-relaxed text-[var(--color-muted)] empty:hidden">
              {passText(newest, t)}
            </p>
          )
        )}
        {newest?.degraded && (
          <p className="mt-0.5 flex items-start gap-1 text-xs text-[var(--color-warn)]">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden />
            {t("trace.degraded")}
          </p>
        )}
        {newest?.loading && state === "active" && (
          <p className="mt-1 flex items-start gap-1.5 text-xs text-[var(--color-fg)]">
            <Download size={12} className="mt-0.5 shrink-0" aria-hidden />
            {t(
              newest.loading.model === "rerank"
                ? "trace.load.rerank"
                : "trace.load.embed",
            )}{" "}
            {[
              newest.loading.downloadedMb > 0 &&
                `${Math.round(newest.loading.downloadedMb)} MB`,
              newest.loading.elapsedS > 0 &&
                formatElapsed(newest.loading.elapsedS * 1000, t),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        )}
      </div>
    </li>
  );
}

function Duration({ ms }: { ms: number | null }) {
  const { t } = useLang();
  // Under a second it only adds noise.
  if (ms === null || ms < 1000) return null;
  return (
    <span className="shrink-0 text-[11px] font-normal tabular-nums text-[var(--color-muted)]">
      {formatElapsed(ms, t)}
    </span>
  );
}

function passLabel(node: TraceStep["node"]): string {
  if (node === "synthesizer") return "trace.pass.draft";
  if (node === "verifier") return "trace.pass.check";
  return "trace.pass.round";
}

/** What one pass achieved: "3 searches · 41 sources". */
function passText(p: StepPass, t: T): string {
  const parts: string[] = [];
  const add = (key: string, n: number, total?: number) => {
    if ((total ?? n) > 0)
      parts.push(
        t(`trace.count.${key}${(total ?? n) === 1 ? ".one" : ""}`, {
          n,
          total: total ?? n,
        }),
      );
  };
  add("questions", p.subtopics);
  add("searches", p.queries);
  add("sources", p.found);
  add("kept", p.kept, p.scored);
  add("reports", p.reports > 1 ? p.reports : 0);
  add("supported", p.supported, p.checked);
  return parts.join(" · ");
}
