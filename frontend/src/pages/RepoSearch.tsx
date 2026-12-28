import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  FolderGit2,
  Github,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { api, cleanRepoFilters } from "../lib/api";
import { errorText } from "../lib/errors";
import type { RepoFilters, RepoSearchOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Select } from "../components/ui/select";
import { Textarea } from "../components/ui/textarea";
import { Spinner } from "../components/ui/spinner";
import { StatusBadge } from "../components/StatusBadge";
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

  const [history, setHistory] = useState<RepoSearchOut[]>([]);
  const { settings } = useSettings();

  const loadHistory = () => {
    api
      .listRepoSearches()
      .then(setHistory)
      .catch(() => setHistory([]));
  };

  useEffect(() => {
    loadHistory();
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

  const del = async (id: number) => {
    await api.deleteRepoSearch(id).catch(() => {});
    loadHistory();
  };

  const setF = (patch: Partial<RepoFilters>) =>
    setFilters((f) => ({ ...f, ...patch }));

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-8">
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[var(--color-accent-soft)] text-[var(--color-accent)]">
          <Github size={22} />
        </div>
        <div>
          <h1 className="text-xl font-bold tracking-tight text-[var(--color-fg)]">
            {t("repo.title")}
          </h1>
          <p className="text-sm text-[var(--color-muted)]">
            {t("repo.tagline")}
          </p>
        </div>
        <div className="flex flex-wrap gap-2 sm:ml-auto">
          <Button variant="outline" size="sm" onClick={() => nav("/repos/trending")}>
            <TrendingUp size={15} />
            {t("trending.title")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => nav("/repos/collections")}
          >
            <FolderGit2 size={15} />
            {t("repo.collections")}
          </Button>
        </div>
      </div>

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

      <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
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

        {/* filters */}
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Input
            aria-label={t("repo.programmingLanguage")}
            placeholder={t("repo.programmingLanguage")}
            value={filters.language ?? ""}
            onChange={(e) => setF({ language: e.target.value })}
            className="h-9 text-xs"
          />
          <Input
            type="number"
            min={0}
            aria-label={t("repo.minStars")}
            placeholder={t("repo.minStars")}
            value={filters.min_stars ?? ""}
            onChange={(e) =>
              setF({ min_stars: e.target.value ? Number(e.target.value) : undefined })
            }
            className="h-9 text-xs"
          />
          <Input
            aria-label={t("repo.license")}
            placeholder={t("repo.license")}
            value={filters.license ?? ""}
            onChange={(e) => setF({ license: e.target.value })}
            className="h-9 text-xs"
          />
          <Input
            type="date"
            aria-label={t("repo.pushedAfter")}
            title={t("repo.pushedAfter")}
            value={filters.pushed_after ?? ""}
            onChange={(e) => setF({ pushed_after: e.target.value })}
            className="h-9 text-xs"
          />
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-[var(--color-muted)]">
              <input
                type="checkbox"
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
            {submitting ? <Spinner size={16} /> : <ArrowRight size={16} />}
            {submitting ? t("repo.searching") : t("repo.search")}
          </Button>
        </div>
        {error && (
          <p className="mt-2 text-xs text-[var(--color-danger)]">{error}</p>
        )}
      </div>

      {/* history */}
      <div className="mt-8">
        <h2 className="mb-3 text-sm font-semibold text-[var(--color-fg)]">
          {t("repo.history")}
        </h2>
        {history.length === 0 ? (
          <p className="text-sm text-[var(--color-faint)]">
            {t("repo.noHistory")}
          </p>
        ) : (
          <div className="space-y-1.5">
            {history.map((s) => (
              <div
                key={s.id}
                className={cn(
                  "group relative flex items-center gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 transition-colors hover:border-[var(--color-border-strong)]",
                )}
              >
                <span className="shrink-0">
                  {s.mode === "trending" ? (
                    <TrendingUp size={15} className="text-[var(--color-accent)]" />
                  ) : (
                    <Github size={15} className="text-[var(--color-muted)]" />
                  )}
                </span>
                <Link
                  to={`/repos/${s.id}`}
                  className="min-w-0 flex-1 truncate text-sm text-[var(--color-fg)] after:absolute after:inset-0"
                >
                  {s.query || t("repo.modeTrending")}
                </Link>
                <StatusBadge status={s.status} />
                <button
                  type="button"
                  onClick={() => del(s.id)}
                  aria-label={t("common.delete")}
                  className="relative rounded text-[var(--color-muted)] transition-opacity hover:text-[var(--color-danger)] focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
