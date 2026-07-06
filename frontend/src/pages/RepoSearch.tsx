import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  FolderGit2,
  Github,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { api, ApiError, cleanRepoFilters } from "../lib/api";
import type { RepoFilters, RepoSearchOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Select } from "../components/ui/select";
import { Textarea } from "../components/ui/textarea";
import { Spinner } from "../components/ui/spinner";
import { StatusBadge } from "../components/StatusBadge";

export function RepoSearch() {
  const { t, lang } = useLang();
  const nav = useNavigate();

  const [query, setQuery] = useState("");
  const [depth, setDepth] = useState("standard");
  const [filters, setFilters] = useState<RepoFilters>({ hide_forks: true });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [history, setHistory] = useState<RepoSearchOut[]>([]);
  const [tokenSet, setTokenSet] = useState(true);

  const loadHistory = () => {
    api
      .listRepoSearches()
      .then(setHistory)
      .catch(() => setHistory([]));
  };

  useEffect(() => {
    loadHistory();
    api
      .getSettings()
      .then((s) => setTokenSet(Boolean(s.github_key_set)))
      .catch(() => setTokenSet(true));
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
      setError(e instanceof ApiError ? e.message : t("common.error"));
      setSubmitting(false);
    }
  };

  const del = async (id: number, e: React.MouseEvent) => {
    e.stopPropagation();
    await api.deleteRepoSearch(id).catch(() => {});
    loadHistory();
  };

  const setF = (patch: Partial<RepoFilters>) =>
    setFilters((f) => ({ ...f, ...patch }));

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-8">
      <div className="mb-6 flex items-center gap-3">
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
        <div className="ml-auto flex gap-2">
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

      {!tokenSet && (
        <div className="mb-4 rounded-lg border border-[color-mix(in_srgb,var(--color-warn)_40%,transparent)] bg-[color-mix(in_srgb,var(--color-warn)_12%,transparent)] px-3 py-2 text-xs text-[var(--color-warn)]">
          {t("repo.addToken")}
        </div>
      )}

      <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <Textarea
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
            placeholder={t("repo.language")}
            value={filters.language ?? ""}
            onChange={(e) => setF({ language: e.target.value })}
            className="h-9 text-xs"
          />
          <Input
            type="number"
            placeholder={t("repo.minStars")}
            value={filters.min_stars ?? ""}
            onChange={(e) =>
              setF({ min_stars: e.target.value ? Number(e.target.value) : undefined })
            }
            className="h-9 text-xs"
          />
          <Input
            placeholder={t("repo.license")}
            value={filters.license ?? ""}
            onChange={(e) => setF({ license: e.target.value })}
            className="h-9 text-xs"
          />
          <Input
            type="date"
            title={t("repo.pushedAfter")}
            value={filters.pushed_after ?? ""}
            onChange={(e) => setF({ pushed_after: e.target.value })}
            className="h-9 text-xs"
          />
        </div>

        <div className="mt-3 flex items-center justify-between">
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
              value={depth}
              onChange={(e) => setDepth(e.target.value)}
              className="h-9 w-32 text-xs"
            >
              <option value="quick">quick</option>
              <option value="standard">standard</option>
              <option value="deep">deep</option>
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
                onClick={() => nav(`/repos/${s.id}`)}
                className={cn(
                  "group flex cursor-pointer items-center gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 transition-colors hover:border-[var(--color-border-strong)]",
                )}
              >
                <span className="shrink-0">
                  {s.mode === "trending" ? (
                    <TrendingUp size={15} className="text-[var(--color-accent)]" />
                  ) : (
                    <Github size={15} className="text-[var(--color-muted)]" />
                  )}
                </span>
                <span className="min-w-0 flex-1 truncate text-sm text-[var(--color-fg)]">
                  {s.query || t("repo.modeTrending")}
                </span>
                <StatusBadge status={s.status} />
                <button
                  onClick={(e) => del(s.id, e)}
                  className="text-[var(--color-faint)] opacity-0 transition-opacity hover:text-[var(--color-danger)] group-hover:opacity-100"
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
