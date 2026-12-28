import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, ShieldCheck, Clock, Award, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { formatPercent, percentLeft } from "../lib/format";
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
import { Spinner } from "../components/ui/spinner";
import { StatusBadge } from "../components/StatusBadge";
import { DepthPicker, toDepth } from "../components/DepthPicker";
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

  const [projects, setProjects] = useState<ProjectOut[] | null>(null);

  const loadProjects = async () => {
    try {
      setProjects(await api.listProjects());
    } catch {
      setProjects([]);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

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

  const onDelete = async (id: number) => {
    await api.deleteProject(id).catch(() => {});
    loadProjects();
  };

  const values = [
    { icon: ShieldCheck, title: t("home.value1"), desc: t("home.value1d") },
    { icon: Clock, title: t("home.value2"), desc: t("home.value2d") },
    { icon: Award, title: t("home.value3"), desc: t("home.value3d") },
  ];

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:py-10">
      <div className="mb-6 text-center">
        <h1 className="text-balance text-3xl font-bold tracking-tight text-[var(--color-fg)] sm:text-4xl">
          {t("home.heroTitle")}
        </h1>
        <p className="mx-auto mt-3 max-w-xl text-balance text-sm text-[var(--color-muted)]">
          {t("home.heroSub")}
        </p>
      </div>

      {needsSetup && <SetupCard attention={setupAttention} />}

      <Card className="p-4">
        <label
          htmlFor="question"
          className="mb-1.5 block text-xs font-medium text-[var(--color-fg)]"
        >
          {t("home.queryLabel")}
        </label>
        <Textarea
          id="question"
          autoFocus
          rows={4}
          value={query}
          placeholder={t("home.queryPlaceholder")}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") submit();
          }}
          className="text-base"
        />

        <div className="mt-4">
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

        <fieldset className="mt-4">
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
                    "min-h-9 rounded-[var(--radius)] border px-2.5 py-1.5 text-xs font-medium transition-colors",
                    active
                      ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-fg)]"
                      : "border-[var(--color-border)] bg-[var(--color-surface-2)] text-[var(--color-muted)] hover:border-[var(--color-border-strong)] hover:text-[var(--color-fg)]",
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

        {hasRunExtras && (
          <div className="mt-4 border-t border-[var(--color-border)] pt-2">
            <ScopeControls
              value={scope}
              onChange={setScope}
              onValidChange={setScopeValid}
            />
          </div>
        )}

        <div
          className={cn(
            "space-y-4 border-t border-[var(--color-border)] pt-4",
            hasRunExtras ? "mt-2" : "mt-4",
          )}
        >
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
                  <ReviewerPicker value={reviewer} onChange={setOwnReviewer} />
                </div>
              )}
            </div>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <ModelSwitcher className="max-w-full sm:max-w-[60%]" />
          <Button
            onClick={submit}
            disabled={submitting || query.trim().length < 3}
            className="ml-auto max-sm:w-full"
          >
            {submitting ? (
              <Spinner size={16} className="text-current" />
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
      </Card>

      <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {values.map((v) => (
          <div
            key={v.title}
            className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
          >
            <v.icon size={18} className="mb-2 text-[var(--color-accent)]" />
            <p className="text-sm font-medium text-[var(--color-fg)]">
              {v.title}
            </p>
            <p className="mt-0.5 text-xs text-[var(--color-muted)]">{v.desc}</p>
          </div>
        ))}
      </div>

      <section className="mt-9">
        <h2 className="mb-3 text-sm font-semibold text-[var(--color-fg)]">
          {t("home.recent")}
        </h2>
        {projects === null ? (
          <div className="flex justify-center py-8">
            <Spinner />
          </div>
        ) : projects.length === 0 ? (
          <p className="rounded-lg border border-dashed border-[var(--color-border)] px-4 py-8 text-center text-xs text-[var(--color-muted)]">
            {t("home.noProjects")}
          </p>
        ) : (
          <ul className="space-y-2">
            {projects.map((p) => (
              <li
                key={p.id}
                className={cn(
                  "group relative flex items-center gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5 transition-colors hover:border-[var(--color-border-strong)] hover:bg-[var(--color-surface-2)]",
                )}
              >
                <div className="min-w-0 flex-1">
                  {/* The link covers the whole row; the delete button sits above it. */}
                  <Link
                    to={`/research/${p.id}`}
                    className="block truncate text-sm font-medium text-[var(--color-fg)] after:absolute after:inset-0 after:rounded-lg"
                  >
                    {p.title || p.root_query}
                  </Link>
                  <p className="truncate text-[11px] text-[var(--color-muted)]">
                    {p.root_query}
                  </p>
                </div>
                <StatusBadge status={p.status} />
                <button
                  type="button"
                  onClick={() => onDelete(p.id)}
                  className="relative rounded text-[var(--color-muted)] transition-opacity hover:text-[var(--color-danger)] focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                  aria-label={t("common.delete")}
                >
                  <Trash2 size={15} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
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
