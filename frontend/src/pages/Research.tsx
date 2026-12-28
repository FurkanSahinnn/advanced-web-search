import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, ChevronDown, ChevronUp, Terminal, X } from "lucide-react";
import { cn } from "../lib/cn";
import { api, ApiError } from "../lib/api";
import { errorText } from "../lib/errors";
import { citedSources } from "../lib/citations";
import {
  citationResolver,
  countConflicts,
  sourceChecks,
} from "../lib/evidence";
import { flaggedSources } from "../lib/integrity";
import { parseBlocks, tocOf } from "../lib/markdown";
import { useRunStream, type RunStatus } from "../lib/sse";
import { buildTrace, currentStep } from "../lib/trace";
import { useLang } from "../lib/i18n";
import { activeCliStatus } from "../lib/models";
import { useModelReadiness } from "../lib/readiness";
import { useSettings } from "../lib/settings-store";
import { useUsesPlan } from "../lib/usage";
import { useMediaQuery } from "../lib/useMediaQuery";
import type {
  ApprovalDecision,
  ProjectDetail,
  ReportOut,
  ResearchEvent,
  SourceOut,
} from "../lib/types";
import { AgentTrace } from "../components/AgentTrace";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { toDepth } from "../components/DepthPicker";
import { ExportMenu } from "../components/ExportMenu";
import { NoModelBanner } from "../components/NoModelBanner";
import { Contents, goToHeading } from "../components/report/Contents";
import { ResearchTrail } from "../components/ResearchTrail";
import { RunEstimate, useEstimate } from "../components/RunEstimate";
import { RunRecovery } from "../components/RunRecovery";
import { RunWarnings } from "../components/RunWarnings";
import { RunScope } from "../components/ScopeControls";
import { SecondOpinion } from "../components/SecondOpinion";
import {
  IntegrityBanner,
  IntegrityCoverage,
} from "../components/SourceIntegrity";
import { SourceTable } from "../components/SourceTable";
import { StatusBadge } from "../components/StatusBadge";
import { TerminalLog } from "../components/TerminalLog";
import { Button, buttonVariants } from "../components/ui/button";
import { PageSpinner, Spinner } from "../components/ui/spinner";
import {
  Tabs,
  TabsList,
  TabsTrigger,
  TabsContent,
} from "../components/ui/tabs";
import { ResizeHandle } from "../components/ui/ResizeHandle";
import { toast } from "../components/ui/toast";
import { useResizable } from "../lib/useResizable";
import { reconstructTrace } from "../lib/reconstructTrace";

const ReportPane = lazy(() =>
  import("../components/ReportPane").then((m) => ({ default: m.ReportPane })),
);
const TopicGraph = lazy(() =>
  import("../components/TopicGraph").then((m) => ({ default: m.TopicGraph })),
);

/** States a run does not leave by itself. */
const FINAL = new Set(["done", "finished", "error", "cancelled"]);
const SETTLED = new Set([...FINAL, "paused"]);
/** Fewer headings than this are not worth a table of contents. */
const MIN_HEADINGS = 3;
const CONSOLE_KEY = "aws.console.open";

const PANE_TITLE = "text-[13px] font-semibold text-[var(--color-fg)]";

export function Research() {
  const { projectId } = useParams<{ projectId: string }>();
  const { t, lang } = useLang();
  const readiness = useModelReadiness();
  const wide = useMediaQuery("(min-width: 64rem)");

  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [cancelling, setCancelling] = useState(false);
  // What the user chose; null follows the run.
  const [pickedTab, setPickedTab] = useState<string | null>(null);
  const [pickedSide, setPickedSide] = useState<string | null>(null);
  const [pickedLang, setPickedLang] = useState<string | null>(null);
  const [heading, setHeading] = useState<string | null>(null);
  const [focusSource, setFocusSource] = useState<number | null>(null);
  const [consoleOpen, setConsoleOpen] = useState(
    () => localStorage.getItem(CONSOLE_KEY) === "1",
  );

  const left = useResizable({
    key: "aws.panel.left",
    initial: 280,
    min: 200,
    max: 560,
  });
  const right = useResizable({
    key: "aws.panel.right",
    initial: window.innerWidth < 1280 ? 320 : 400,
    min: 280,
    max: 820,
  });
  const consoleH = useResizable({
    key: "aws.console.height",
    initial: 280,
    min: 120,
    max: 720,
  });

  const load = useCallback(async () => {
    if (!projectId) return;
    try {
      setDetail(await api.getProject(projectId));
      setLoadError(null);
    } catch (e) {
      setLoadError(e);
    }
  }, [projectId]);
  useEffect(() => {
    void load();
  }, [load]);

  const run = detail?.latest_run ?? null;
  const runId = run?.id ?? null;
  const stream = useRunStream(runId);
  const usesPlan = useUsesPlan(run?.config);

  // A finished run is sent again from its log. Until that is through, the
  // stored state is the right one; "running" would only flash by.
  const [followed, setFollowed] = useState(false);
  const settled = SETTLED.has(stream.status);
  useEffect(() => {
    if (settled) setFollowed(true);
  }, [settled]);
  const stored = run?.status ?? detail?.project.status ?? "idle";
  const status: string =
    stream.status === "idle" ||
    // A second opinion opens the event log of a finished run again.
    stored === "done" ||
    (!followed && !settled && FINAL.has(stored))
      ? stored
      : stream.status;

  // What was checked, asked and spent is only complete in the database.
  const ranWhileLoading = !!run && !FINAL.has(run.status);
  useEffect(() => {
    if (settled) setCancelling(false);
    if (settled && ranWhileLoading) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stream.status]);

  const writing = status === "running" || status === "connecting";
  const active =
    writing || status === "queued" || status === "awaiting_approval";
  const awaitingApproval = status === "awaiting_approval";
  const finished = status === "done" || status === "finished";

  const sources = useMemo<SourceOut[]>(() => {
    const map = new Map<number, SourceOut>();
    for (const s of detail?.sources ?? []) map.set(s.id, s);
    for (const [id, s] of stream.sources) {
      const old = map.get(id);
      map.set(id, {
        ...old,
        ...s,
        // A streamed source can be older than its retraction check.
        integrity: old?.integrity?.checked
          ? old.integrity
          : (s.integrity ?? old?.integrity),
      });
    }
    return [...map.values()];
  }, [detail?.sources, stream.sources]);
  const sourcesById = useMemo(
    () => new Map(sources.map((s) => [s.id, s])),
    [sources],
  );
  const sourceCounts = useMemo(() => {
    const out = new Map<number, number>();
    for (const s of sources)
      if (s.subtopic_id !== null)
        out.set(s.subtopic_id, (out.get(s.subtopic_id) ?? 0) + 1);
    return out;
  }, [sources]);

  const subtopics = useMemo(
    () =>
      stream.subtopics.length ? stream.subtopics : (detail?.subtopics ?? []),
    [stream.subtopics, detail?.subtopics],
  );
  const queries = stream.queries.length
    ? stream.queries
    : (detail?.queries ?? []);

  // ----- report -----

  /** One per language, the primary one first. */
  const reports = useMemo<ReportOut[]>(() => {
    const map = new Map<string, ReportOut>();
    for (const r of detail?.reports ?? []) map.set(r.language, r);
    for (const [code, r] of stream.reports) map.set(code, r);
    return [...map.values()].sort((a, b) => (a.ord ?? 0) - (b.ord ?? 0));
  }, [detail?.reports, stream.reports]);
  const report =
    reports.find((r) => r.language === pickedLang) ??
    reports[0] ??
    stream.report ??
    detail?.report ??
    null;
  const markdown = report?.markdown ?? stream.tokens;
  const hasText = markdown.length > 0;
  const blocks = useMemo(() => parseBlocks(markdown), [markdown]);
  const headings = useMemo(() => {
    const toc = report ? tocOf(blocks) : [];
    return toc.length >= MIN_HEADINGS ? toc : [];
  }, [report, blocks]);

  const references = report?.references;
  const isStored = report !== null;
  const sourceOf = useMemo(
    () =>
      citationResolver(
        isStored ? { references } : null,
        // Only reports without references need these; do not depend on the rest.
        references?.length ? [] : [...sourcesById.keys()],
      ),
    [isStored, references, sourcesById],
  );
  const citations = useMemo(
    () =>
      citedSources(
        [report?.markdown, report?.consensus_summary, report?.disagreements],
        sourceOf,
      ),
    [report, sourceOf],
  );
  const citedIds = useMemo(() => new Set(citations.keys()), [citations]);
  const claims = active ? undefined : detail?.claims;
  const checks = useMemo(
    () => sourceChecks(claims ?? [], stream.events),
    [claims, stream.events],
  );
  const conflicts = countConflicts(claims ?? []);

  const openSource = useCallback((id: number) => {
    setFocusSource(id);
    setPickedTab((tab) =>
      window.matchMedia("(min-width: 64rem)").matches ? tab : "sources",
    );
  }, []);
  const clearFocus = useCallback(() => setFocusSource(null), []);

  // ----- trace -----

  // Runs from before the event log only have their results to tell the story.
  const replayed = stream.events.some(
    (e) => e.type === "node_started" || e.type === "error",
  );
  const events = useMemo(
    () =>
      replayed
        ? stream.events
        : reconstructTrace({
            runId: runId ?? 0,
            status,
            subtopics,
            sources,
            claims: detail?.claims ?? [],
            hasReport: !!report,
            error: run?.error ?? null,
          }),
    [
      replayed,
      stream.events,
      runId,
      status,
      subtopics,
      sources,
      detail?.claims,
      report,
      run?.error,
    ],
  );
  const step = useMemo(
    () => currentStep(buildTrace(events, status)),
    [events, status],
  );

  // ----- tabs -----

  const autoTab =
    hasText || awaitingApproval || !active
      ? "report"
      : wide
        ? "graph"
        : "trace";
  const tabs = wide
    ? ["report", "graph", "trail"]
    : ["report", "sources", "trace", "graph"];
  const tab = pickedTab && tabs.includes(pickedTab) ? pickedTab : autoTab;
  // A plan needs an answer before anything goes on.
  useEffect(() => {
    if (awaitingApproval) setPickedTab(null);
  }, [awaitingApproval]);
  // Do not pull a reader away, but nobody reads in a hidden tab.
  const landed = !!report;
  const [reportSeen, setReportSeen] = useState(false);
  useEffect(() => {
    if (landed && document.hidden) setPickedTab(null);
  }, [landed]);
  useEffect(() => {
    if (landed && tab === "report") setReportSeen(true);
  }, [landed, tab]);
  const unread = landed && !reportSeen && tab !== "report";

  const side = pickedSide ?? (finished ? "contents" : "trace");
  const showSideContents = wide && headings.length > 0;

  // ----- actions -----

  const pause =
    status === "paused"
      ? (stream.pause ?? {
          reason: run?.pause_reason ?? "interrupted",
          message: run?.pause_message ?? "",
          provider: run?.pause_provider ?? null,
          resume_at: run?.resume_at ?? null,
        })
      : null;
  const failed = status === "error";
  const stopped = !!pause || failed;

  const goOn = () => {
    setFollowed(true);
    stream.reopen();
  };
  const onApprove = async (decision: ApprovalDecision) => {
    if (runId === null) return;
    await api.approve(runId, decision);
    goOn();
  };
  const onCancel = async () => {
    if (runId === null) return;
    setCancelling(true);
    try {
      await api.cancel(runId);
    } catch (e) {
      setCancelling(false);
      toast({
        tone: "danger",
        text: t("run.cancelFailed"),
        detail: errorText(e, t),
      });
    }
  };
  const toggleConsole = () => {
    setConsoleOpen(!consoleOpen);
    localStorage.setItem(CONSOLE_KEY, consoleOpen ? "0" : "1");
  };

  // ----- second look -----

  const hasOpinion =
    !!detail?.reports.some((r) => r.second_opinion) ||
    stream.events.some((e) => e.type === "second_opinion_started");
  // Asked for below the report, it is followed there: moving it to the top would
  // take the progress out of sight.
  const [askedBelow, setAskedBelow] = useState<number | null>(null);
  if (finished && detail && !hasOpinion && askedBelow !== runId)
    setAskedBelow(runId);
  const opinionBelow = !hasOpinion || askedBelow === runId;
  const opinion = detail && runId !== null && (
    <SecondOpinion
      detail={detail}
      runId={runId}
      finished={finished}
      events={stream.events}
      refresh={load}
    />
  );
  // The banner above the report says it in more detail.
  const warnings =
    hasText && flaggedSources(sources, citedIds).length > 0
      ? stream.warnings.filter((w) => w.kind !== "retracted")
      : stream.warnings;

  // ----- render -----

  if (!detail) {
    if (!loadError) return <PageSpinner />;
    const missing = loadError instanceof ApiError && loadError.status === 404;
    return (
      <div className="mx-auto max-w-md px-4 py-20 text-center">
        <h1 className="text-base font-semibold">
          {t(missing ? "research.notFound" : "research.loadFailed")}
        </h1>
        <p className="mt-1 text-sm text-[var(--color-muted)]" role="alert">
          {missing ? t("research.notFound.body") : errorText(loadError, t)}
        </p>
        <div className="mt-4 flex justify-center gap-2">
          {!missing && (
            <Button size="sm" onClick={() => void load()}>
              {t("common.retry")}
            </Button>
          )}
          <Link
            to="/"
            className={buttonVariants({ variant: "secondary", size: "sm" })}
          >
            {t("research.toProjects")}
          </Link>
        </div>
      </div>
    );
  }

  const { root_query: rootQuery } = detail.project;
  const title = detail.project.title || rootQuery;
  const stepText =
    active && step && step.state !== "pending"
      ? step.state === "active"
        ? t(`trace.now.${step.node}`)
        : t(`trace.state.${step.state}`)
      : null;
  const reportNote =
    report && writing && step
      ? step.node === "synthesizer"
        ? t("report.rewriting")
        : step.node === "verifier" || step.node === "finalizer"
          ? null
          : t("report.moreSources")
      : null;

  const trace = (
    <>
      {finished && hasText && <RunWarnings warnings={warnings} />}
      <AgentTrace
        events={events}
        status={status}
        run={run}
        cost={stream.cost}
        usesPlan={usesPlan}
      />
    </>
  );
  const note = "shrink-0 border-b border-[var(--color-border)] px-3 py-2";
  const sourceList = (
    <div className="flex h-full min-h-0 flex-col">
      <RunScope config={run?.config ?? {}} className={note} />
      {finished && <IntegrityCoverage sources={sources} className={note} />}
      <div className="min-h-0 flex-1">
        <SourceTable
          sources={sources}
          citations={citations}
          checks={checks}
          settled={!active}
          focusId={focusSource}
          onFocused={clearFocus}
        />
      </div>
    </div>
  );
  const trail = (
    <ResearchTrail
      queries={queries}
      subtopics={subtopics}
      sources={sources}
      citedSourceIds={citedIds}
    />
  );
  const graph = (
    <Suspense fallback={<PageSpinner />}>
      <TopicGraph
        rootQuery={rootQuery}
        subtopics={subtopics}
        sourceCounts={sourceCounts}
        outline={!wide}
      />
    </Suspense>
  );

  return (
    <div className="flex h-[var(--page-h)] flex-col max-lg:overflow-y-auto lg:overflow-clip">
      <p role="status" className="sr-only">
        {t("research.status", { status: t(`status.${status}`) })}
        {stepText && `. ${stepText}`}
        {unread && `. ${t("research.reportReady")}`}
      </p>

      <header className="flex shrink-0 items-center gap-2 border-b border-[var(--color-border)] px-2 py-2 sm:gap-3 sm:px-4">
        <Link
          to="/"
          aria-label={t("research.toProjects")}
          title={t("research.toProjects")}
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <ArrowLeft size={17} aria-hidden />
        </Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-sm font-semibold" title={rootQuery}>
            {title}
          </h1>
          {stream.connection === "reconnecting" ? (
            <p className="flex items-center gap-1.5 text-xs text-[var(--color-warn)]">
              <Spinner size={11} className="text-current!" />
              {t("research.reconnecting")}
            </p>
          ) : stepText ? (
            <p className="truncate text-xs text-[var(--color-muted)]">
              {stepText}
            </p>
          ) : (
            !rootQuery.startsWith(title) && (
              <p className="truncate text-xs text-[var(--color-muted)] max-sm:hidden">
                {rootQuery}
              </p>
            )
          )}
        </div>
        {/* On a phone the step line under the title already says as much. */}
        <span className={cn("flex shrink-0", stepText && "max-sm:hidden")}>
          <StatusBadge status={status} />
        </span>
        <ExportMenu
          runId={runId}
          disabled={!report && sources.length === 0}
          languages={reports.map((r) => r.language)}
          activeLang={report?.language}
        />
        {active && (
          <Button
            variant="danger"
            size="sm"
            onClick={onCancel}
            disabled={cancelling}
          >
            <X size={14} aria-hidden />
            {t(cancelling ? "run.cancelling" : "run.cancel")}
          </Button>
        )}
      </header>

      {active && !readiness.usable && (
        <div className="shrink-0 border-b border-[var(--color-border)] px-4 py-2 empty:hidden">
          <NoModelBanner />
        </div>
      )}
      {runId !== null && stopped && (
        <RunRecovery
          onResume={(body) => api.resume(runId, body)}
          pause={pause}
          error={stream.error ?? run?.error ?? null}
          onResumed={goOn}
        />
      )}
      {!(finished && hasText) && <RunWarnings warnings={warnings} />}

      <div
        className={cn(
          "flex min-h-0 flex-1",
          // On a small screen the panel above would squeeze these to nothing.
          stopped && "max-lg:min-h-[85vh] max-lg:shrink-0",
        )}
        style={
          {
            "--left-w": `min(${left.size}px, 24vw)`,
            "--right-w": `min(${right.size}px, 38vw)`,
          } as CSSProperties
        }
      >
        {wide && (
          <>
            <aside
              aria-label={t(
                showSideContents ? "research.sideLabel" : "research.trace",
              )}
              className="flex min-h-0 w-[var(--left-w)] shrink-0 flex-col bg-[var(--color-surface)]"
            >
              {showSideContents ? (
                <Tabs
                  value={side}
                  onValueChange={setPickedSide}
                  className="flex min-h-0 flex-1 flex-col"
                >
                  <TabsList
                    label={t("research.sideLabel")}
                    className="shrink-0 border-b border-[var(--color-border)] px-1.5"
                  >
                    <TabsTrigger value="contents">
                      {t("report.contents")}
                    </TabsTrigger>
                    <TabsTrigger value="trace">
                      {t("research.trace")}
                    </TabsTrigger>
                  </TabsList>
                  <TabsContent
                    value="contents"
                    className="scrollbar-thin min-h-0 flex-1 overflow-y-auto p-2"
                  >
                    <Contents
                      headings={headings}
                      activeId={heading}
                      onSelect={(id) => {
                        setPickedTab("report");
                        requestAnimationFrame(() => goToHeading(id));
                      }}
                    />
                  </TabsContent>
                  <TabsContent
                    value="trace"
                    className="scrollbar-thin min-h-0 flex-1 overflow-y-auto"
                  >
                    {trace}
                  </TabsContent>
                </Tabs>
              ) : (
                <>
                  <PaneHeader>
                    <h2 className={PANE_TITLE}>{t("research.trace")}</h2>
                  </PaneHeader>
                  <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">
                    {trace}
                  </div>
                </>
              )}
            </aside>
            <ResizeHandle
              axis="x"
              sign={1}
              value={left.size}
              onChange={left.set}
              onReset={left.reset}
              min={left.min}
              max={left.max}
              aria-label={t("research.resizeLeft")}
            />
          </>
        )}

        <section
          aria-label={t("research.main")}
          className="flex min-h-0 min-w-0 flex-1 flex-col"
        >
          <Tabs
            value={tab}
            onValueChange={setPickedTab}
            className="flex min-h-0 flex-1 flex-col"
          >
            <TabsList
              label={t("research.main")}
              className="shrink-0 border-b border-[var(--color-border)] px-1.5 lg:px-3"
            >
              {tabs.map((value) => (
                <TabsTrigger
                  key={value}
                  value={value}
                  className="max-lg:min-w-0 max-lg:flex-1"
                >
                  {t(
                    value === "report" && awaitingApproval
                      ? "research.approval"
                      : `research.tab.${value}`,
                  )}
                  {value === "sources" && sources.length > 0 && (
                    <span className="text-xs font-normal tabular-nums text-[var(--color-muted)]">
                      {sources.length}
                    </span>
                  )}
                  {value === "report" && unread && (
                    <span
                      title={t("research.reportReady")}
                      className="h-1.5 w-1.5 rounded-full bg-[var(--color-accent-text)]"
                    />
                  )}
                </TabsTrigger>
              ))}
            </TabsList>

            <TabsContent value="report" keepMounted className="min-h-0 flex-1">
              {awaitingApproval ? (
                <ApprovalPanel
                  tree={
                    stream.approvalTree.length ? stream.approvalTree : subtopics
                  }
                  onApprove={onApprove}
                  estimate={<ApprovalEstimate detail={detail} />}
                />
              ) : !hasText ? (
                <NoReport
                  status={status}
                  hasSources={sources.length > 0}
                  stepText={stepText}
                />
              ) : (
                <Suspense fallback={<PageSpinner />}>
                  <ReportPane
                    sources={sourcesById}
                    checks={checks}
                    sourceOf={sourceOf}
                    onOpenSource={openSource}
                    ask={
                      report && !active && runId !== null
                        ? {
                            runId,
                            initial: detail.asks,
                            language: report.language,
                          }
                        : null
                    }
                    report={report}
                    blocks={blocks}
                    headings={headings}
                    streaming={writing}
                    note={reportNote}
                    reports={reports}
                    onLangChange={setPickedLang}
                    conflicts={conflicts}
                    checking={writing}
                    header={
                      <IntegrityBanner
                        sources={sources}
                        citedIds={citedIds}
                        references={report?.references}
                        className="mb-3"
                      />
                    }
                    opinion={!opinionBelow && opinion}
                    footer={opinionBelow && opinion}
                    showContents={!wide}
                    onActiveHeading={setHeading}
                  />
                </Suspense>
              )}
            </TabsContent>
            <TabsContent
              value="graph"
              className="scrollbar-thin min-h-0 flex-1 overflow-y-auto"
            >
              {graph}
            </TabsContent>
            {wide ? (
              <TabsContent
                value="trail"
                className="scrollbar-thin min-h-0 flex-1 overflow-y-auto"
              >
                {trail}
              </TabsContent>
            ) : (
              <>
                <TabsContent value="sources" className="min-h-0 flex-1">
                  {sourceList}
                </TabsContent>
                <TabsContent
                  value="trace"
                  className="scrollbar-thin min-h-0 flex-1 overflow-y-auto"
                >
                  {trace}
                  <Section title={t("research.tab.trail")}>{trail}</Section>
                  <Section title={t("research.console")}>
                    <TerminalLog
                      events={events}
                      status={status as RunStatus}
                      className="h-80"
                    />
                  </Section>
                </TabsContent>
              </>
            )}
          </Tabs>
        </section>

        {wide && (
          <>
            <ResizeHandle
              axis="x"
              sign={-1}
              value={right.size}
              onChange={right.set}
              onReset={right.reset}
              min={right.min}
              max={right.max}
              aria-label={t("research.resizeRight")}
            />
            <aside
              aria-label={t("research.sources")}
              className="flex min-h-0 w-[var(--right-w)] shrink-0 flex-col"
            >
              <PaneHeader>
                <h2 className={PANE_TITLE}>{t("research.sources")}</h2>
                <span className="text-xs text-[var(--color-muted)]">
                  {sources.length > 0 &&
                    (citations.size > 0
                      ? t("source.countCited", {
                          n: sources.length.toLocaleString(lang),
                          cited: citations.size,
                        })
                      : sources.length.toLocaleString(lang))}
                </span>
              </PaneHeader>
              <div className="min-h-0 flex-1">{sourceList}</div>
            </aside>
          </>
        )}
      </div>

      {wide && (
        <>
          {consoleOpen && (
            <ResizeHandle
              axis="y"
              sign={-1}
              value={consoleH.size}
              onChange={consoleH.set}
              onReset={consoleH.reset}
              min={consoleH.min}
              max={consoleH.max}
              aria-label={t("research.resizeConsole")}
            />
          )}
          <ConsoleDock
            open={consoleOpen}
            onToggle={toggleConsole}
            events={stream.events}
            status={status as RunStatus}
            height={consoleH.size}
          />
        </>
      )}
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

function PaneHeader({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-[43px] shrink-0 items-center justify-between gap-2 border-b border-[var(--color-border)] px-3">
      {children}
    </div>
  );
}

/** A part of the phone's trace tab that stays closed until asked for. */
function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="group border-t border-[var(--color-border)]">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between px-3 text-[13px] font-medium [&::-webkit-details-marker]:hidden">
        {title}
        <ChevronDown
          size={14}
          className="text-[var(--color-muted)] transition-transform group-open:rotate-180"
          aria-hidden
        />
      </summary>
      {children}
    </details>
  );
}

/** What to say where the report will be. */
function NoReport({
  status,
  hasSources,
  stepText,
}: {
  status: string;
  hasSources: boolean;
  stepText: string | null;
}) {
  const { t } = useLang();
  const live = ["running", "connecting", "queued"].includes(status);
  const key = live
    ? status === "queued"
      ? "queued"
      : "writing"
    : status === "paused" || status === "error"
      ? "stopped"
      : status === "cancelled"
        ? "cancelled"
        : hasSources
          ? "none"
          : "noSources";
  return (
    <div className="mx-auto max-w-sm px-6 py-20 text-center">
      {live && <Spinner size={20} className="mx-auto mb-4" />}
      <p className="text-sm font-medium">
        {(key === "writing" && stepText) || t(`report.empty.${key}`)}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-[var(--color-muted)]">
        {t(`report.empty.${key}.body`)}
      </p>
    </div>
  );
}

function ConsoleDock({
  open,
  onToggle,
  events,
  status,
  height,
}: {
  open: boolean;
  onToggle: () => void;
  events: ResearchEvent[];
  status: RunStatus;
  height: number;
}) {
  const { t } = useLang();
  const Chevron = open ? ChevronDown : ChevronUp;
  return (
    <section
      aria-label={t("research.console")}
      className="shrink-0 border-t border-[var(--color-border)] bg-[var(--color-surface)]"
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex w-full items-center gap-2 px-4 py-1.5 text-left text-xs font-medium text-[var(--color-muted)] hover:text-[var(--color-fg)] focus-visible:-outline-offset-2"
      >
        <Terminal size={13} aria-hidden />
        {t("research.console")}
        <Chevron size={14} className="ml-auto" aria-hidden />
      </button>
      {open && (
        <TerminalLog events={events} status={status} style={{ height }} />
      )}
    </section>
  );
}
