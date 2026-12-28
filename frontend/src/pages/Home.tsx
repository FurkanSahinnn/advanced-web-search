import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, ChevronDown } from "lucide-react";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import {
  formatDay,
  formatPercent,
  parseServerTime,
  percentLeft,
} from "../lib/format";
import { useLang } from "../lib/i18n";
import { REPORT_LANGUAGE_CODES, langKey } from "../lib/languages";
import type {
  CliProviderStatus,
  ProjectOut,
  ResearchScope,
  SearchDepth,
} from "../lib/types";
import { Button } from "../components/ui/button";
import { Textarea } from "../components/ui/textarea";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { EmptyNote, LoadError } from "../components/ui/loadState";
import { Select } from "../components/ui/select";
import { PageSpinner, Spinner } from "../components/ui/spinner";
import { DepthPicker, toDepth } from "../components/DepthPicker";
import { HISTORY_LIST, HistoryRow } from "../components/HistoryRow";
import { limitLabel } from "../components/LimitMeter";
import { ModelSwitcher } from "../components/ModelSwitcher";
import { ReviewerPicker, useReviewers } from "../components/ReviewerPicker";
import { RunEstimate, useEstimate } from "../components/RunEstimate";
import { ScopeControls } from "../components/ScopeControls";
import { SetupCard } from "../components/SetupCard";
import { CheckboxRow } from "../components/ui/field";
import { Notice } from "../components/ui/notice";
import { activeCliStatus, cliLabel } from "../lib/models";
import { useHasRunExtras } from "../lib/optional";
import { useModelReadiness } from "../lib/readiness";
import { NO_SCOPE } from "../lib/scope";
import { useSettings } from "../lib/settings-store";
import { deleteWithUndo, usePendingDeletes } from "../lib/undoableDelete";
import { cn } from "../lib/cn";

// The question survives a detour to Settings.
const QUESTION_KEY = "aws.question";

function readQuestion(): string {
  try {
    return sessionStorage.getItem(QUESTION_KEY) ?? "";
  } catch {
    return "";
  }
}

function keepQuestion(text: string) {
  try {
    sessionStorage.setItem(QUESTION_KEY, text);
  } catch {
    /* storage can be blocked */
  }
}

export function Home() {
  const { t } = useLang();
  const nav = useNavigate();

  const { settings, clis } = useSettings();
  const readiness = useModelReadiness();

  const [query, setQuery] = useState(readQuestion);
  const [reportLanguages, setReportLanguages] = useState<string[]>(["auto"]);
  // Null until changed here; the saved defaults apply to this run otherwise.
  const [ownDepth, setOwnDepth] = useState<SearchDepth | null>(null);
  const [ownApproval, setOwnApproval] = useState<boolean | null>(null);
  const depth = ownDepth ?? toDepth(settings?.depth);
  const requireApproval = ownApproval ?? settings?.require_approval ?? false;
  const hasRunExtras = useHasRunExtras();
  const [scope, setScope] = useState<ResearchScope>(NO_SCOPE);
  const [scopeValid, setScopeValid] = useState(true);
  const { suggested } = useReviewers();
  const [wantsOpinion, setWantsOpinion] = useState(false);
  const [ownReviewer, setOwnReviewer] = useState<string | null>(null);
  const reviewer = ownReviewer ?? suggested;
  const cli = activeCliStatus(settings, clis);
  const estimate = useEstimate({
    depth,
    languages: reportLanguages.length,
    secondOpinion: wantsOpinion,
  });
  const [setupAttention, setSetupAttention] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => keepQuestion(query), [query]);

  const toggleLanguage = (code: string) => {
    setReportLanguages((prev) => {
      if (code === "auto") return ["auto"];
      const withoutAuto = prev.filter((c) => c !== "auto");
      const next = withoutAuto.includes(code)
        ? withoutAuto.filter((c) => c !== code)
        : [...withoutAuto, code];
      return next.length === 0 ? ["auto"] : next;
    });
  };

  const needsSetup = readiness.known && !readiness.usable;

  const submit = async () => {
    const q = query.trim();
    if (q.length < 3 || submitting) return;
    if (!scopeValid) {
      setError(t("scope.fix"));
      return;
    }
    if (needsSetup) {
      setSetupAttention((n) => n + 1);
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const { project } = await api.createProject(q, {
        report_languages: reportLanguages,
        language: reportLanguages.includes("auto")
          ? "auto"
          : reportLanguages[0],
        // Without settings the server's own defaults are the better guess.
        ...(settings || ownDepth ? { depth } : {}),
        ...(settings || ownApproval !== null
          ? { require_approval: requireApproval }
          : {}),
        ...(hasRunExtras && scope !== NO_SCOPE ? { scope } : {}),
        ...(hasRunExtras && wantsOpinion && reviewer
          ? { second_opinion: { enabled: true, model: reviewer } }
          : {}),
      });
      keepQuestion("");
      nav(`/research/${project.id}`);
    } catch (e) {
      setError(errorText(e, t));
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl px-4 py-7 sm:py-12">
      <h1 className="text-balance text-2xl font-bold tracking-tight sm:text-3xl">
        {t("home.heroTitle")}
      </h1>
      <p className="mt-2 max-w-2xl text-pretty text-sm leading-relaxed text-[var(--color-muted)]">
        {t("home.heroSub")}
      </p>

      {needsSetup && (
        <div className="mt-6">
          <SetupCard attention={setupAttention} />
        </div>
      )}

      <Card className="mt-6 p-3 sm:p-4">
        <Textarea
          ref={input}
          aria-label={t("home.queryLabel")}
          // On a phone this would open the keyboard over the page.
          autoFocus={window.matchMedia("(pointer: fine)").matches}
          rows={3}
          value={query}
          placeholder={t("home.queryPlaceholder")}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") void submit();
          }}
          className="max-h-[40vh] min-h-[5.75rem] text-base! field-sizing-content"
        />

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <ModelSwitcher className="max-w-full sm:max-w-[60%]" />
          <Button
            onClick={submit}
            disabled={submitting || query.trim().length < 3}
            className="ml-auto max-sm:w-full"
          >
            {submitting ? (
              <Spinner size={16} className="text-current!" />
            ) : (
              <ArrowRight size={16} aria-hidden />
            )}
            {submitting ? t("home.submitting") : t("home.submit")}
          </Button>
        </div>

        {error && (
          <Notice tone="danger" className="mt-3" title={t("home.startFailed")}>
            {error}
          </Notice>
        )}

        <div className="mt-4 border-t border-[var(--color-border)] pt-4">
          <DepthPicker
            label={t("home.depth")}
            value={depth}
            onChange={setOwnDepth}
          />
          <RunEstimate estimate={estimate} cli={cli} className="mt-2" />
          <QuotaHint
            cli={cli}
            heavy={!estimate && (depth === "deep" || depth === "exhaustive")}
          />
        </div>

        {hasRunExtras && (
          <div className="mt-3">
            <ScopeControls
              value={scope}
              onChange={setScope}
              onValidChange={setScopeValid}
            />
          </div>
        )}
        <details className={cn("group", hasRunExtras ? "mt-1" : "mt-3")}>
          <summary className="tap -mb-1 flex w-fit cursor-pointer list-none items-center gap-1 rounded-md py-1.5 text-xs font-medium text-[var(--color-muted)] hover:text-[var(--color-fg)] [&::-webkit-details-marker]:hidden">
            <ChevronDown
              size={14}
              className="-rotate-90 transition-transform group-open:rotate-0"
              aria-hidden
            />
            {t("home.moreOptions")}
            {/* What differs from the usual stays visible while this is closed. */}
            <span className="font-normal group-open:hidden">
              {[
                !reportLanguages.includes("auto") &&
                  reportLanguages.map((c) => t(langKey(c))).join(", "),
                requireApproval && t("home.approvalOn"),
                hasRunExtras && wantsOpinion && t("home.opinionOn"),
              ]
                .filter(Boolean)
                .map((x) => ` · ${x}`)}
            </span>
          </summary>
          <div className="space-y-4 pb-1 pt-3">
            <fieldset>
              <legend className="mb-1.5 text-xs font-medium text-[var(--color-fg)]">
                {t("home.reportLanguage")}
              </legend>
              <div className="flex flex-wrap gap-1.5">
                {REPORT_LANGUAGE_CODES.map((code) => {
                  const active = reportLanguages.includes(code);
                  return (
                    <button
                      key={code}
                      type="button"
                      onClick={() => toggleLanguage(code)}
                      aria-pressed={active}
                      className={cn(
                        "tap min-h-9 rounded-[var(--radius)] border px-2.5 py-1.5 text-xs font-medium transition-colors",
                        active
                          ? "border-[var(--color-accent-text)] bg-[var(--color-accent-soft)] text-[var(--color-fg)]"
                          : "border-[var(--color-border-strong)] bg-[var(--color-surface-2)] text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                      )}
                    >
                      {t(langKey(code))}
                    </button>
                  );
                })}
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-[var(--color-muted)]">
                {t("home.reportLanguageHint")}
              </p>
            </fieldset>
            <CheckboxRow
              label={t("home.requireApproval")}
              hint={t("home.requireApprovalHint")}
              checked={requireApproval}
              onChange={setOwnApproval}
            />
            {hasRunExtras && (
              <div>
                <CheckboxRow
                  label={t("opinion.get")}
                  hint={t("opinion.homeHint")}
                  checked={wantsOpinion}
                  onChange={setWantsOpinion}
                />
                {wantsOpinion && (
                  <div className="mt-3">
                    <ReviewerPicker
                      value={reviewer}
                      onChange={setOwnReviewer}
                    />
                  </div>
                )}
              </div>
            )}
          </div>
        </details>
      </Card>

      {!query.trim() && (
        <section className="mt-5" aria-labelledby="examples">
          <h2
            id="examples"
            className="text-xs font-medium text-[var(--color-muted)]"
          >
            {t("home.examples")}
          </h2>
          <ul className="mt-2 grid gap-2 sm:grid-cols-2">
            {[1, 2, 3, 4].map((n) => (
              <li key={n}>
                <button
                  type="button"
                  onClick={() => {
                    setQuery(t(`home.example.${n}`));
                    input.current?.focus();
                  }}
                  className="flex h-full min-h-11 w-full items-center rounded-[var(--radius)] border border-[var(--color-border)] px-3 py-2 text-left text-[13px] leading-snug text-[var(--color-fg)] transition-colors hover:border-[var(--color-border-strong)] hover:bg-[var(--color-surface-2)]"
                >
                  {t(`home.example.${n}`)}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Projects />
    </div>
  );
}

type Filter = "all" | "active" | "done" | "stopped";

/** What the status of a project means for someone looking for it. */
function groupOf(status: string): Filter {
  if (["done", "completed", "finished"].includes(status)) return "done";
  if (["error", "cancelled", "paused"].includes(status)) return "stopped";
  return "active";
}

/** Fewer projects than this fit on a screen without a search. */
const SEARCH_FROM = 6;

function Projects() {
  const { t, lang } = useLang();
  const [projects, setProjects] = useState<ProjectOut[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [needle, setNeedle] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const deleted = usePendingDeletes();

  const load = async () => {
    try {
      setProjects(await api.listProjects());
      setLoadError(null);
    } catch (e) {
      setLoadError(e);
    }
  };
  useEffect(() => {
    void load();
  }, []);

  const all = (projects ?? []).filter((p) => !deleted.has(`project-${p.id}`));
  const text = needle.trim().toLocaleLowerCase(lang);
  const rows = all.filter(
    (p) =>
      (filter === "all" || groupOf(p.status) === filter) &&
      `${p.title} ${p.root_query}`.toLocaleLowerCase(lang).includes(text),
  );
  const filters = (["all", "active", "done", "stopped"] as const).filter(
    (f) => f === "all" || all.some((p) => groupOf(p.status) === f),
  );

  return (
    <section className="mt-10" aria-labelledby="projects">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 id="projects" className="mr-auto text-sm font-semibold">
          {t("home.recent")}
        </h2>
        {all.length >= SEARCH_FROM && (
          <>
            {filters.length > 2 && (
              <Select
                aria-label={t("home.filter")}
                value={filter}
                onChange={(e) => setFilter(e.target.value as Filter)}
                className="h-9! w-36! text-xs! max-sm:flex-1"
              >
                {filters.map((f) => (
                  <option key={f} value={f}>
                    {t(`home.filter.${f}`)}
                  </option>
                ))}
              </Select>
            )}
            <Input
              type="search"
              value={needle}
              onChange={(e) => setNeedle(e.target.value)}
              placeholder={t("home.searchProjects")}
              aria-label={t("home.searchProjects")}
              className="h-9! w-52! text-xs! max-sm:flex-1"
            />
          </>
        )}
      </div>

      {loadError ? (
        <LoadError
          title={t("home.loadFailed")}
          error={loadError}
          onRetry={load}
        />
      ) : projects === null ? (
        <PageSpinner className="py-8!" />
      ) : all.length === 0 ? (
        <EmptyNote>{t("home.noProjects")}</EmptyNote>
      ) : rows.length === 0 ? (
        <EmptyNote>
          {t("home.noMatch")}
          <Button
            variant="secondary"
            size="sm"
            className="mx-auto mt-3 flex"
            onClick={() => {
              setNeedle("");
              setFilter("all");
            }}
          >
            {t("filter.clear")}
          </Button>
        </EmptyNote>
      ) : (
        <ul className={HISTORY_LIST}>
          {rows.map((p) => (
            <HistoryRow
              key={p.id}
              to={`/research/${p.id}`}
              title={p.title || p.root_query}
              meta={formatDay(parseServerTime(p.created_at), lang)}
              status={p.status}
              onDelete={() =>
                deleteWithUndo({
                  key: `project-${p.id}`,
                  message: t("home.deleted"),
                  run: () => api.deleteProject(p.id),
                  onDone: load,
                  t,
                })
              }
            />
          ))}
        </ul>
      )}
    </section>
  );
}

/** What a CLI run costs in terms of the plan, where it matters. */
function QuotaHint({
  cli,
  heavy,
}: {
  cli: CliProviderStatus | undefined;
  heavy: boolean;
}) {
  const { t, lang } = useLang();
  if (!cli) return null;
  const name = cliLabel(cli.id);
  if (cli.state === "limit_reached")
    return (
      <Notice tone="warn" className="mt-2">
        {t("home.quotaReached", { name })}
      </Notice>
    );
  if (!heavy) return null;
  const tightest = [...cli.limits].sort(
    (a, b) => b.used_percent - a.used_percent,
  )[0];
  return (
    <Notice className="mt-2">
      {t("home.quotaHint", { name })}
      {tightest &&
        ` ${t("home.quotaLeft", {
          limit: limitLabel(tightest, t),
          percent: formatPercent(percentLeft(tightest.used_percent), lang),
        })}`}
    </Notice>
  );
}
