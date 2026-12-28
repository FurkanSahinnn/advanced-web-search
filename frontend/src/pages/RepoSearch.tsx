import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { api, cleanRepoFilters } from "../lib/api";
import { errorText } from "../lib/errors";
import type { RepoFilters, RepoSearchOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { formatDay, parseServerTime } from "../lib/format";
import { deleteWithUndo, usePendingDeletes } from "../lib/undoableDelete";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Select } from "../components/ui/select";
import { Textarea } from "../components/ui/textarea";
import { PageSpinner, Spinner } from "../components/ui/spinner";
import { HISTORY_LIST, HistoryRow } from "../components/HistoryRow";
import { FilterField, RepoHeader } from "../components/RepoHeader";
import { EmptyNote, LoadError } from "../components/ui/loadState";
import { NoModelBanner } from "../components/NoModelBanner";
import { Notice } from "../components/ui/notice";
import { useSettings } from "../lib/settings-store";

export function RepoSearch() {
  const { t, lang } = useLang();
  const nav = useNavigate();

  const [query, setQuery] = useState("");
  const [depth, setDepth] = useState("standard");
  const [filters, setFilters] = useState<RepoFilters>({ hide_forks: true });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [history, setHistory] = useState<RepoSearchOut[] | null>(null);
  const [historyError, setHistoryError] = useState<unknown>(null);
  const deleted = usePendingDeletes();
  const { settings } = useSettings();

  const loadHistory = async () => {
    try {
      setHistory(await api.listRepoSearches());
      setHistoryError(null);
    } catch (e) {
      setHistoryError(e);
    }
  };
  useEffect(() => {
    void loadHistory();
  }, []);

  const submit = async () => {
    const q = query.trim();
    if (q.length < 3 || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const { search } = await api.createRepoSearch({
        mode: "search",
        query: q,
        ui_language: lang,
        filters: cleanRepoFilters(filters),
        depth,
      });
      nav(`/repos/${search.id}`);
    } catch (e) {
      setError(errorText(e, t));
      setSubmitting(false);
    }
  };

  const rows = (history ?? []).filter(
    (s) => !deleted.has(`repo-search-${s.id}`),
  );

  const setF = (patch: Partial<RepoFilters>) =>
    setFilters((f) => ({ ...f, ...patch }));

  return (
    <div className="mx-auto max-w-3xl px-4 py-7 sm:py-10">
      <RepoHeader title={t("repo.title")} description={t("repo.tagline")} />

      <div className="mb-4 space-y-2 empty:hidden">
        <NoModelBanner />
        {settings && !settings.github_key_set && (
          <Notice>
            {t("repo.addToken")}{" "}
            <Link
              to="/settings/sources"
              className="font-medium text-[var(--color-accent-text)] underline underline-offset-2"
            >
              {t("banner.openSettings")}
            </Link>
          </Notice>
        )}
      </div>

      <div className="rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 sm:p-4">
        <Textarea
          aria-label={t("repo.title")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") submit();
          }}
          placeholder={t("repo.searchPlaceholder")}
          className="min-h-[92px]"
        />

        <div className="mt-3 grid grid-cols-2 gap-x-2 gap-y-3 sm:grid-cols-4">
          <FilterField label={t("repo.programmingLanguage")}>
            <Input
              value={filters.language ?? ""}
              placeholder="Python"
              onChange={(e) => setF({ language: e.target.value })}
              className="h-9! text-xs"
            />
          </FilterField>
          <FilterField label={t("repo.minStars")}>
            <Input
              type="number"
              min={0}
              value={filters.min_stars ?? ""}
              placeholder="0"
              onChange={(e) =>
                setF({
                  min_stars: e.target.value
                    ? Number(e.target.value)
                    : undefined,
                })
              }
              className="h-9! text-xs"
            />
          </FilterField>
          <FilterField label={t("repo.license")}>
            <Input
              value={filters.license ?? ""}
              placeholder="MIT"
              onChange={(e) => setF({ license: e.target.value })}
              className="h-9! text-xs"
            />
          </FilterField>
          <FilterField label={t("repo.updatedAfter")}>
            <Input
              type="date"
              value={filters.pushed_after ?? ""}
              onChange={(e) => setF({ pushed_after: e.target.value })}
              className="h-9! text-xs"
            />
          </FilterField>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <label className="tap flex cursor-pointer items-center gap-1.5 text-xs text-[var(--color-muted)]">
              <input
                type="checkbox"
                className="h-4 w-4 accent-[var(--color-accent)]"
                checked={filters.hide_forks ?? true}
                onChange={(e) => setF({ hide_forks: e.target.checked })}
              />
              {t("repo.hideForks")}
            </label>
            <Select
              aria-label={t("home.depth")}
              value={depth}
              onChange={(e) => setDepth(e.target.value)}
              className="h-9 w-32 text-xs"
            >
              <option value="quick">{t("depth.quick")}</option>
              <option value="standard">{t("depth.standard")}</option>
              <option value="deep">{t("depth.deep")}</option>
            </Select>
          </div>
          <Button
            onClick={submit}
            disabled={submitting || query.trim().length < 3}
          >
            {submitting ? <Spinner size={16} className="text-current!" /> : <ArrowRight size={16} aria-hidden />}
            {submitting ? t("repo.searching") : t("repo.search")}
          </Button>
        </div>
        {error && (
          <Notice tone="danger" className="mt-3" title={t("home.startFailed")}>
            {error}
          </Notice>
        )}
      </div>

      <section className="mt-10" aria-labelledby="history">
        <h2 id="history" className="mb-3 text-sm font-semibold">
          {t("repo.history")}
        </h2>
        {historyError ? (
          <LoadError
            title={t("repo.historyFailed")}
            error={historyError}
            onRetry={loadHistory}
          />
        ) : history === null ? (
          <PageSpinner className="py-8!" />
        ) : rows.length === 0 ? (
          <EmptyNote>{t("repo.noHistory")}</EmptyNote>
        ) : (
          <ul className={HISTORY_LIST}>
            {rows.map((s) => (
              <HistoryRow
                key={s.id}
                to={`/repos/${s.id}`}
                title={s.query || t("repo.modeTrending")}
                meta={[
                  s.mode === "trending" && s.query && t("repo.modeTrending"),
                  s.created_at && formatDay(parseServerTime(s.created_at), lang),
                ]
                  .filter(Boolean)
                  .join(" · ")}
                status={s.status}
                onDelete={() =>
                  deleteWithUndo({
                    key: `repo-search-${s.id}`,
                    message: t("repo.searchDeleted"),
                    run: () => api.deleteRepoSearch(s.id),
                    onDone: loadHistory,
                    t,
                  })
                }
              />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
