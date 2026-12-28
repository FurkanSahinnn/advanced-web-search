import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
} from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, X, Terminal, ChevronDown, ChevronUp } from "lucide-react";
import { cn } from "../lib/cn";
import { api } from "../lib/api";
import { useRunStream } from "../lib/sse";
import type { RunStatus } from "../lib/sse";
import { useLang } from "../lib/i18n";
import { activeCliStatus } from "../lib/models";
import { useModelReadiness } from "../lib/readiness";
import { useSettings } from "../lib/settings-store";
import { useUsesPlan } from "../lib/usage";
import type {
  ApprovalDecision,
  CitationVerdict,
  ProjectDetail,
  ReportOut,
  ResearchEvent,
  SourceOut,
} from "../lib/types";
import { AgentTrace } from "../components/AgentTrace";
import { TerminalLog } from "../components/TerminalLog";
import { NoModelBanner } from "../components/NoModelBanner";
import { RunRecovery } from "../components/RunRecovery";
import { RunWarnings } from "../components/RunWarnings";
import { toDepth } from "../components/DepthPicker";
import { ExportMenu } from "../components/ExportMenu";
import { TopicGraph } from "../components/TopicGraph";
import { RunEstimate, useEstimate } from "../components/RunEstimate";
import { RunScope } from "../components/ScopeControls";
import { SecondOpinion } from "../components/SecondOpinion";
import {
  IntegrityBanner,
  IntegrityCoverage,
} from "../components/SourceIntegrity";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { ReportView } from "../components/ReportView";
import { AskReport } from "../components/AskReport";
import { SourceTable } from "../components/SourceTable";
import { SourceDiversity } from "../components/SourceDiversity";
import { ResearchTrail } from "../components/ResearchTrail";
import { StatusBadge } from "../components/StatusBadge";
import { Button } from "../components/ui/button";
import { Spinner } from "../components/ui/spinner";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "../components/ui/tabs";
import { ResizeHandle } from "../components/ui/ResizeHandle";
import { useResizable } from "../lib/useResizable";
import { reconstructTrace } from "../lib/reconstructTrace";

export function Research() {
  const { projectId } = useParams<{ projectId: string }>();
  const { t } = useLang();
  const nav = useNavigate();
  const readiness = useModelReadiness();

  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [cancelling, setCancelling] = useState(false);
  // Which report language is shown. `null` = follow the primary (first) report.
  const [activeLang, setActiveLang] = useState<string | null>(null);
  // Live console bottom dock. `null` = user hasn't toggled; follow run activity.
  const [consoleOpen, setConsoleOpen] = useState<boolean | null>(null);

  // Resizable panel sizes (px), persisted to localStorage. Drag the dividers
  // between panels (or the bar above the console) to resize; double-click a
  // divider to restore its default.
  const left = useResizable({ key: "aws.panel.left", initial: 300, min: 200, max: 560 });
  const right = useResizable({ key: "aws.panel.right", initial: 440, min: 280, max: 820 });
  const consoleH = useResizable({ key: "aws.console.height", initial: 280, min: 120, max: 720 });

  useEffect(() => {
    let active = true;
    if (!projectId) return;
    api
      .getProject(projectId)
      .then((d) => {
        if (!active) return;
        setDetail(d);
        setRunId(d.latest_run?.id ?? null);
      })
      .catch(() => active && setLoadError(t("research.notFound")));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const refresh = useCallback(
    () => api.getProject(projectId!).then(setDetail, () => {}),
    [projectId],
  );

  const stream = useRunStream(runId);
  // Verdicts, reviews and retraction notices are stored, not streamed.
  // A run that ended well stays that way, but a second opinion opens its event
  // stream again.
  const finished =
    stream.status === "finished" || detail?.latest_run?.status === "done";
  const isStale = !!detail?.latest_run && !detail.latest_run.finished_at;
  useEffect(() => {
    if (finished && isStale) void refresh();
  }, [finished, isStale, refresh]);
  const usesPlan = useUsesPlan(detail?.latest_run?.config);

  // Clear the local "cancelling" flag once the run actually reports cancelled.
  useEffect(() => {
    if (stream.status === "cancelled") setCancelling(false);
  }, [stream.status]);

  // Merge persisted sources (from initial load) with live-streamed ones.
  const mergedSources = useMemo<SourceOut[]>(() => {
    const map = new Map<number, SourceOut>();
    for (const s of detail?.sources ?? []) map.set(s.id, s);
    for (const [id, s] of stream.sources) {
      const stored = map.get(id);
      map.set(id, {
        ...stored,
        ...s,
        // A streamed source can be older than its retraction check.
        integrity: stored?.integrity?.checked
          ? stored.integrity
          : (s.integrity ?? stored?.integrity),
      });
    }
    return [...map.values()];
  }, [detail?.sources, stream.sources]);

  const subtopics = useMemo(
    () =>
      stream.subtopics.length > 0 ? stream.subtopics : (detail?.subtopics ?? []),
    [stream.subtopics, detail?.subtopics],
  );

  // Per-language reports: start from the persisted set (initial load) and
  // overlay anything streamed live (newest wins). Older runs with a single
  // language land in here too, keyed by their `language`. `allReports` is
  // primary-first (ord 0 = primary).
  const reportsByLang = useMemo<Map<string, ReportOut>>(() => {
    const map = new Map<string, ReportOut>();
    for (const r of detail?.reports ?? []) map.set(r.language, r);
    for (const [lang, r] of stream.reports) map.set(lang, r);
    return map;
  }, [detail?.reports, stream.reports]);

  const allReports = useMemo<ReportOut[]>(
    () =>
      [...reportsByLang.values()].sort((a, b) => (a.ord ?? 0) - (b.ord ?? 0)),
    [reportsByLang],
  );

  // The language actually rendered: the user's pick if any, else the primary.
  const effectiveLang = activeLang ?? allReports[0]?.language;
  // Fall back to the live stream / persisted single report so backward-compatible
  // runs (NULL report_languages) keep showing exactly as before.
  const selectedReport =
    (effectiveLang ? reportsByLang.get(effectiveLang) : undefined) ??
    stream.report ??
    detail?.report ??
    null;
  const report = selectedReport;
  const rootQuery = detail?.project.root_query ?? "";
  const title = detail?.project.title || rootQuery;

  const effectiveStatus = finished
    ? "finished"
    : stream.status === "idle"
      ? (detail?.latest_run?.status ?? detail?.project.status ?? "idle")
      : stream.status;

  const isStreaming =
    !finished &&
    (stream.status === "running" || stream.status === "connecting");
  const hasReport = !!report || stream.tokens.length > 0;

  // Source ids actually cited in the displayed report: scan its body for [n]
  // markers and resolve each via the report's [n]->source mapping. This is the
  // faithful "cited in the report" set (vs. all collected/kept sources) and
  // drives the SourceTable badge/filter + the header count. Empty for older
  // runs (no mapping) or before the report lands.
  const citedSourceIds = useMemo<Set<number>>(() => {
    const set = new Set<number>();
    const refsList = report?.references;
    const md = report?.markdown ?? "";
    if (!refsList || refsList.length === 0 || !md) return set;
    const re = /\[(\d+)\]/g;
    let m: RegExpExecArray | null;
    while ((m = re.exec(md)) !== null) {
      const sid = refsList[parseInt(m[1], 10) - 1];
      if (sid != null) set.add(sid);
    }
    return set;
  }, [report?.markdown, report?.references]);

  // Per-source citation-verification verdict, aggregated from the persisted
  // claims and any live `citation_verified` events. A [n] marker resolves to a
  // source, so its badge reflects that source's citations; the worst verdict
  // wins so a mis-citation surfaces rather than hiding behind good ones. Empty
  // for older runs / before verification lands.
  const verdictBySourceId = useMemo<Map<number, CitationVerdict>>(() => {
    const supportsBySource = new Map<number, string[]>();
    const push = (sid: unknown, support: unknown) => {
      if (typeof sid !== "number" || typeof support !== "string" || !support) return;
      const arr = supportsBySource.get(sid) ?? [];
      arr.push(support);
      supportsBySource.set(sid, arr);
    };
    for (const cl of detail?.claims ?? [])
      for (const c of cl.citations ?? []) push(c.source_id, c.support);
    for (const ev of stream.events)
      if (ev.type === "citation_verified")
        push(ev.data?.source_id, ev.data?.support);

    // Aggregate precedence (highest wins): a problem (unsupported) outranks a
    // hedge (partial) outranks a pass (supported) outranks 'unverifiable' — the
    // least informative verdict (no stored source text to check), so it only
    // surfaces when it is a source's ONLY verdict.
    const RANK: Record<string, number> = {
      unsupported: 4, partial: 3, supported: 2, unverifiable: 1,
    };
    const out = new Map<number, CitationVerdict>();
    for (const [sid, list] of supportsBySource) {
      let best: string | null = null;
      for (const s of list)
        if (best == null || (RANK[s] ?? 0) > (RANK[best] ?? 0)) best = s;
      if (best) out.set(sid, best as CitationVerdict);
    }
    return out;
  }, [detail?.claims, stream.events]);

  // Research-trail queries: live ones while streaming, else the persisted set
  // (so a reopened finished run still shows what was searched).
  const trailQueries =
    stream.queries.length > 0 ? stream.queries : (detail?.queries ?? []);

  // Reopening a finished project loses the live SSE trace (the per-node events
  // are never persisted), so rebuild an equivalent completed trace from the
  // run's stored artifacts. Used whenever the live stream carries no node
  // frames — i.e. a reopened finished run, whose stream only re-emits
  // `run_finished`. During a live run the node frames win as they arrive.
  const reconstructedTrace = useMemo(
    () =>
      reconstructTrace({
        runId: runId ?? 0,
        status: effectiveStatus,
        subtopics,
        sources: mergedSources,
        claims: detail?.claims ?? [],
        hasReport: !!report,
        error: detail?.latest_run?.error ?? null,
      }),
    [
      runId,
      effectiveStatus,
      subtopics,
      mergedSources,
      detail?.claims,
      report,
      detail?.latest_run?.error,
    ],
  );
  // The live stream carries a real trace once any node frame (or a run-level
  // error) has arrived; a reopened finished run only re-emits a node-less
  // `run_finished`, so it falls through to the reconstruction.
  const liveHasTrace = stream.events.some(
    (e) => e.type === "node_started" || e.type === "error",
  );
  const traceEvents = liveHasTrace ? stream.events : reconstructedTrace;

  // The run is "active" (and therefore cancellable) while it is streaming or
  // parked at the approval interrupt.
  const isActive =
    isStreaming ||
    stream.status === "queued" ||
    stream.status === "awaiting_approval" ||
    effectiveStatus === "running" ||
    effectiveStatus === "awaiting_approval";
  const isCancelled =
    stream.status === "cancelled" || effectiveStatus === "cancelled";
  const isPaused = effectiveStatus === "paused";
  const hasFailed = effectiveStatus === "error";
  // The stream replays the reason; until it does, the stored one will do.
  const storedRun = detail?.latest_run;
  const pause = isPaused
    ? (stream.pause ?? {
        reason: storedRun?.pause_reason ?? "interrupted",
        message: storedRun?.pause_message ?? "",
        provider: storedRun?.pause_provider ?? null,
        resume_at: storedRun?.resume_at ?? null,
      })
    : null;

  // Resolve the console's open state (user toggle wins; else follow activity).
  const consoleIsOpen = consoleOpen ?? isActive;

  const onApprove = async (decision: ApprovalDecision) => {
    if (runId == null) return;
    await api.approve(runId, decision);
    // Resuming: re-open the SSE stream to continue the graph.
    stream.reopen();
  };

  const onCancel = async () => {
    if (runId == null || cancelling) return;
    setCancelling(true);
    try {
      await api.cancel(runId);
    } catch {
      /* best-effort; the run status will still reflect the attempt */
    }
  };

  if (loadError) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 py-20">
        <p className="text-sm text-[var(--color-muted)]">{loadError}</p>
        <Button variant="secondary" onClick={() => nav("/")}>
          <ArrowLeft size={15} /> {t("research.back")}
        </Button>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="flex justify-center py-20">
        <Spinner size={22} />
      </div>
    );
  }

  return (
    <div className="flex h-[calc(100vh-3.5rem)] flex-col max-lg:overflow-y-auto">
      {/* Header */}
      <div className="flex items-center gap-3 border-b border-[var(--color-border)] px-4 py-2.5">
        <Button
          variant="ghost"
          size="icon"
          onClick={() => nav("/")}
          aria-label={t("research.back")}
        >
          <ArrowLeft size={17} />
        </Button>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-sm font-semibold text-[var(--color-fg)]">
            {title}
          </h1>
          <p className="truncate text-[11px] text-[var(--color-faint)]">
            {rootQuery}
          </p>
        </div>
        {stream.connection === "reconnecting" ? (
          <span
            role="status"
            className="flex items-center gap-1.5 text-xs text-[var(--color-warn)]"
          >
            <Spinner size={14} className="text-current" />
            <span className="max-sm:sr-only">{t("research.reconnecting")}</span>
          </span>
        ) : (
          isStreaming && <Spinner size={15} />
        )}
        <StatusBadge status={effectiveStatus} />
        <ExportMenu
          runId={runId}
          disabled={!hasReport && mergedSources.length === 0}
          languages={allReports.map((r) => r.language)}
          activeLang={effectiveLang}
        />
        {isActive && !isCancelled && (
          <Button
            variant="danger"
            size="sm"
            onClick={onCancel}
            disabled={cancelling}
          >
            <X size={14} />{" "}
            {cancelling ? t("run.cancelling") : t("run.cancel")}
          </Button>
        )}
      </div>

      {/* A finished report is readable without a model, and the recovery panel
          covers a stopped run. */}
      {isActive && !readiness.usable && (
        <div className="shrink-0 border-b border-[var(--color-border)] px-4 py-2 empty:hidden">
          <NoModelBanner />
        </div>
      )}
      {runId != null && (pause || hasFailed) && (
        <RunRecovery
          onResume={(body) => api.resume(runId, body)}
          pause={pause}
          error={stream.error ?? storedRun?.error ?? null}
          onResumed={stream.reopen}
        />
      )}
      <RunWarnings warnings={stream.warnings} />
      <RunScope
        config={detail.latest_run?.config}
        className="shrink-0 border-b border-[var(--color-border)] px-4 py-2"
      />

      {/* 3-region layout — resizable columns (drag the dividers) */}
      <div
        className={cn(
          "flex min-h-0 flex-1 flex-col lg:flex-row",
          // On a small screen the panel above would squeeze these to nothing.
          (pause || hasFailed) && "max-lg:min-h-[85vh] max-lg:shrink-0",
        )}
        style={
          {
            "--left-w": `${left.size}px`,
            "--right-w": `${right.size}px`,
          } as CSSProperties
        }
      >
        {/* Left: AgentTrace */}
        <aside className="hidden min-h-0 shrink-0 flex-col overflow-y-auto border-r border-[var(--color-border)] bg-[var(--color-surface)] scrollbar-thin lg:flex lg:w-[var(--left-w)]">
          <div className="border-b border-[var(--color-border)] px-3 py-2 text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
            {t("research.trace")}
          </div>
          <AgentTrace
            events={traceEvents}
            activeNode={stream.activeNode}
            usesPlan={usesPlan}
          />
        </aside>

        <ResizeHandle
          axis="x"
          sign={1}
          value={left.size}
          onChange={left.set}
          onReset={left.reset}
          min={left.min}
          max={left.max}
          className="hidden lg:block"
          aria-label={t("research.trace")}
        />

        {/* Center: Approval | Graph -> Report */}
        <section className="flex min-h-0 min-w-0 flex-1 flex-col lg:border-r lg:border-[var(--color-border)]">
          {stream.awaitingApproval ? (
            <ApprovalPanel
              tree={
                stream.approvalTree.length ? stream.approvalTree : subtopics
              }
              onApprove={onApprove}
              estimate={<ApprovalEstimate detail={detail} />}
            />
          ) : (
            <Tabs
              defaultValue={hasReport ? "report" : "graph"}
              className="flex min-h-0 flex-1 flex-col"
            >
              <div className="flex items-center gap-2 border-b border-[var(--color-border)] px-3 py-2">
                <TabsList>
                  <TabsTrigger value="graph">{t("research.graph")}</TabsTrigger>
                  <TabsTrigger value="trail">
                    {t("research.trailTab")}
                  </TabsTrigger>
                  <TabsTrigger value="report">
                    {t("research.report")}
                  </TabsTrigger>
                </TabsList>
                {isStreaming && hasReport && (
                  <span className="text-[11px] text-[var(--color-accent)]">
                    {t("research.streaming")}
                  </span>
                )}
              </div>
              <TabsContent
                value="graph"
                className="min-h-0 flex-1 [&>div]:h-full"
              >
                <div className="h-full">
                  <TopicGraph rootQuery={rootQuery} subtopics={subtopics} />
                </div>
              </TabsContent>
              <TabsContent value="trail" className="min-h-0 flex-1">
                <ResearchTrail
                  queries={trailQueries}
                  subtopics={subtopics}
                  sources={mergedSources}
                  citedSourceIds={citedSourceIds}
                />
              </TabsContent>
              <TabsContent value="report" className="min-h-0 flex-1">
                <div className="flex h-full min-h-0 flex-col">
                  <ReportView
                    className="min-h-0 flex-1"
                    report={selectedReport}
                    reports={allReports}
                    activeLang={effectiveLang}
                    onLangChange={setActiveLang}
                    liveMarkdown={stream.tokens}
                    streaming={isStreaming}
                    sources={mergedSources}
                    verdicts={verdictBySourceId}
                    header={
                      <>
                        <IntegrityBanner
                          sources={mergedSources}
                          citedIds={citedSourceIds}
                          references={report?.references}
                          className="mb-4"
                        />
                        {runId != null && (
                          <SecondOpinion
                            detail={detail}
                            runId={runId}
                            finished={finished}
                            events={stream.events}
                            refresh={refresh}
                          />
                        )}
                      </>
                    }
                  />
                  {/* Grounded follow-up Q&A over this run's own sources. Shown
                      once a report exists and the run is no longer streaming. */}
                  {!!report && !isStreaming && (
                    <AskReport
                      runId={runId}
                      sources={mergedSources}
                      verdicts={verdictBySourceId}
                      initial={detail?.asks}
                      language={effectiveLang}
                    />
                  )}
                </div>
              </TabsContent>
            </Tabs>
          )}
        </section>

        <ResizeHandle
          axis="x"
          sign={-1}
          value={right.size}
          onChange={right.set}
          onReset={right.reset}
          min={right.min}
          max={right.max}
          className="hidden lg:block"
          aria-label={t("research.sources")}
        />

        {/* Right: SourceTable */}
        <aside
          className="flex min-h-0 shrink-0 flex-col border-t border-[var(--color-border)] max-lg:h-[45vh] lg:w-[var(--right-w)] lg:border-t-0"
          id="sources-pane"
        >
          <div className="border-b border-[var(--color-border)] px-3 py-2 text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
            {t("research.sources")}{" "}
            <span className="text-[var(--color-faint)]">
              {citedSourceIds.size > 0
                ? `(${citedSourceIds.size} ${t("source.citedShort")} · ${mergedSources.length})`
                : `(${mergedSources.length})`}
            </span>
          </div>
          <SourceDiversity sources={mergedSources} />
          {finished && (
            <IntegrityCoverage
              sources={mergedSources}
              className="border-b border-[var(--color-border)] px-3 py-2"
            />
          )}
          <SourceTable
            sources={mergedSources}
            citedSourceIds={citedSourceIds}
          />
        </aside>
      </div>

      {/* Bottom dock: live debug terminal (IDE/Coolify style) — resizable */}
      {consoleIsOpen && (
        <ResizeHandle
          axis="y"
          sign={-1}
          value={consoleH.size}
          onChange={consoleH.set}
          onReset={consoleH.reset}
          min={consoleH.min}
          max={consoleH.max}
          aria-label={t("research.console")}
        />
      )}
      <ConsoleDock
        open={consoleIsOpen}
        onToggle={() => setConsoleOpen((cur) => !(cur ?? isActive))}
        events={stream.events}
        status={stream.status}
        live={isActive}
        height={consoleH.size}
      />
    </div>
  );
}

/** What the approved plan will probably use. */
function ApprovalEstimate({ detail }: { detail: ProjectDetail }) {
  const { settings, clis } = useSettings();
  const run = detail.latest_run;
  const config = run?.config;
  const opinion = config?.second_opinion as { enabled?: boolean } | null;
  const estimate = useEstimate(
    run && {
      depth: toDepth((config?.depth as string) ?? settings?.depth),
      languages: Math.max(1, detail.project.report_languages.length),
      secondOpinion: !!opinion?.enabled,
      runId: run.id,
    },
  );
  return (
    <RunEstimate
      estimate={estimate}
      cli={activeCliStatus(settings, clis, config)}
    />
  );
}

function ConsoleDock({
  open,
  onToggle,
  events,
  status,
  live,
  height,
}: {
  open: boolean;
  onToggle: () => void;
  events: ResearchEvent[];
  status: RunStatus;
  live: boolean;
  height: number;
}) {
  const { t } = useLang();
  return (
    <div className="shrink-0 border-t border-[var(--color-border)] bg-[#0a0b0e]">
      <button
        type="button"
        onClick={onToggle}
        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs font-semibold uppercase tracking-wide text-zinc-300 hover:bg-white/5"
      >
        <Terminal size={14} className="text-emerald-400" />
        <span>{t("research.console")}</span>
        {live && (
          <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
        )}
        <span className="ml-auto text-zinc-500">
          {open ? <ChevronDown size={15} /> : <ChevronUp size={15} />}
        </span>
      </button>
      {open && (
        <div style={{ height }} className="border-t border-white/10">
          <TerminalLog events={events} status={status} className="h-full" />
        </div>
      )}
    </div>
  );
}
