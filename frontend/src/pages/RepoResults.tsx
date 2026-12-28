import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Download, X } from "lucide-react";
import { api, ApiError, repoExportUrl } from "../lib/api";
import { errorText } from "../lib/errors";
import { useRepoStream } from "../lib/sse";
import type {
  RepoCardOut,
  RepoCollectionOut,
  RepoComparison,
  RepoSearchDetail,
} from "../lib/types";
import { useLang } from "../lib/i18n";
import { usageText, useUsesPlan } from "../lib/usage";
import { Button, buttonVariants } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Input } from "../components/ui/input";
import { EmptyNote, LoadError } from "../components/ui/loadState";
import { Notice } from "../components/ui/notice";
import { PageSpinner, Spinner } from "../components/ui/spinner";
import { toast } from "../components/ui/toast";
import { StatusBadge } from "../components/StatusBadge";
import { RepoGrid } from "../components/RepoCard";
import { RepoHeader } from "../components/RepoHeader";
import { RepoTrace } from "../components/RepoTrace";
import { RunRecovery } from "../components/RunRecovery";
import { RunWarnings } from "../components/RunWarnings";

export function RepoResults() {
  const { searchId } = useParams<{ searchId: string }>();
  const sid = Number(searchId);
  const { t, lang } = useLang();
  const usesPlan = useUsesPlan();

  const [detail, setDetail] = useState<RepoSearchDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [saveTarget, setSaveTarget] = useState<RepoCardOut | null>(null);
  const stream = useRepoStream(Number.isFinite(sid) ? sid : null);

  const [loads, setLoads] = useState(0);
  useEffect(() => {
    let active = true;
    api
      .getRepoSearch(sid)
      .then((d) => {
        if (!active) return;
        setDetail(d);
        setLoadError(null);
      })
      .catch((e: unknown) => active && setLoadError(e));
    return () => {
      active = false;
    };
  }, [sid, stream.status, loads]);

  // Merge discovered (found) + persisted + live-streamed cards. Precedence:
  // found (lightweight, shown immediately during discovery) < persisted < live.
  const mergedCards = useMemo<RepoCardOut[]>(() => {
    const map = new Map<string, RepoCardOut>();
    for (const [name, f] of stream.found) {
      map.set(name, {
        id: 0,
        full_name: name,
        url: f.url ?? `https://github.com/${name}`,
        description: f.description ?? null,
        stars: f.stars ?? 0,
        forks: 0,
        open_issues: 0,
        language: f.language ?? null,
        topics: f.topics ?? [],
        license: null,
        pushed_at: null,
        created_at_gh: null,
        momentum: null,
        readme_excerpt: null,
        ai_summary: null,
        ai_problem: null,
        ai_how: null,
        ai_when: null,
        ai_maturity: null,
        why_relevant: null,
        score: {},
        ord: 9000, // sorts below explained cards until a real card overwrites it
      });
    }
    for (const c of detail?.cards ?? []) map.set(c.full_name, c);
    for (const [name, c] of stream.cards) {
      map.set(name, { ...map.get(name), ...(c as RepoCardOut) });
    }
    return [...map.values()].sort((a, b) => (a.ord ?? 0) - (b.ord ?? 0));
  }, [detail?.cards, stream.cards, stream.found]);

  // A finished search is sent again from its log; it is not running because of that.
  const live = ["running", "connecting", "queued"].includes(stream.status);
  const over = ["done", "finished", "error", "cancelled"].includes(
    detail?.status ?? "",
  );
  const [resumed, setResumed] = useState(false);
  const effectiveStatus: string =
    stream.status === "idle" || (live && over && !resumed)
      ? (detail?.status ?? "running")
      : stream.status;
  const comparison: RepoComparison | null =
    stream.comparison ?? detail?.comparison ?? null;
  const intent = stream.intent ?? detail?.intent ?? null;

  const running = ["running", "connecting", "queued"].includes(effectiveStatus);

  const cancel = async () => {
    try {
      await api.cancelRepoSearch(sid);
    } catch (e) {
      toast({
        tone: "danger",
        text: t("run.cancelFailed"),
        detail: errorText(e, t),
      });
    }
  };

  if (!detail && loadError) {
    const missing = loadError instanceof ApiError && loadError.status === 404;
    return (
      <div className="mx-auto max-w-3xl px-4 py-7 sm:py-10">
        <RepoHeader
          title={t(missing ? "repo.searchNotFound" : "repo.searchLoadFailed")}
          description={missing ? t("repo.searchNotFound.body") : undefined}
        />
        {!missing && (
          <LoadError
            title={t("repo.searchLoadFailed")}
            error={loadError}
            onRetry={() => setLoads((n) => n + 1)}
          />
        )}
      </div>
    );
  }

  const query = detail?.query;
  return (
    <div className="mx-auto max-w-[1400px] px-4 py-6">
      <header className="mb-5">
        <Link
          to="/repos"
          className="tap inline-flex items-center gap-1.5 text-xs font-medium text-[var(--color-muted)] hover:text-[var(--color-fg)]"
        >
          <ArrowLeft size={14} aria-hidden />
          {t("repo.allSearches")}
        </Link>
        <div className="mt-2 flex flex-wrap items-start gap-x-4 gap-y-3">
          <div className="min-w-0 flex-1 basis-72">
            <h1 className="break-words text-xl font-bold leading-snug tracking-tight">
              {query || t("repo.modeTrending")}
            </h1>
            {intent && intent !== query && (
              <p className="mt-1 text-sm text-[var(--color-muted)]">{intent}</p>
            )}
            <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--color-muted)]">
              <StatusBadge status={effectiveStatus} />
              {mergedCards.length > 0 &&
                t(mergedCards.length === 1 ? "repo.count" : "repo.counts", {
                  n: mergedCards.length,
                })}
              {stream.cost && stream.cost.calls > 0 && (
                <span>{usageText(stream.cost, usesPlan, lang, t)}</span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {running && (
              <Button variant="danger" size="sm" onClick={cancel}>
                <X size={14} aria-hidden />
                {t("run.cancel")}
              </Button>
            )}
            {mergedCards.length > 0 &&
              (["markdown", "csv"] as const).map((format) => (
                <a
                  key={format}
                  href={repoExportUrl(sid, format)}
                  download
                  className={buttonVariants({ variant: "outline", size: "sm" })}
                >
                  <Download size={14} aria-hidden />
                  {t(format === "csv" ? "repo.exportCsv" : "repo.exportMd")}
                </a>
              ))}
          </div>
        </div>
      </header>

      {effectiveStatus === "error" && (
        <div className="mb-4 overflow-hidden rounded-[var(--radius)] border border-[var(--color-border)] *:border-b-0">
          <RunRecovery
            onResume={(body) => api.resumeRepoSearch(sid, body)}
            pause={null}
            error={stream.error ?? detail?.error ?? null}
            onResumed={() => {
              setResumed(true);
              stream.reopen();
            }}
          />
        </div>
      )}
      {stream.warnings.length > 0 && (
        <div className="mb-4 *:border-b-0 *:px-0 *:py-0">
          <RunWarnings warnings={stream.warnings} />
        </div>
      )}
      {running && (
        <RepoTrace events={stream.events} activeNode={stream.activeNode} />
      )}
      {stream.rateLimit && (
        <Notice tone="warn" className="mb-4">
          {stream.rateLimit.message ?? t("repo.rateLimited")}
        </Notice>
      )}

      {comparison?.summary && (
        <section className="mb-5 rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm leading-relaxed">
          <h2 className="font-semibold">{t("repo.comparison")}</h2>
          <p className="mt-1 max-w-4xl">{comparison.summary}</p>
          {comparison.recommendation && (
            <p className="mt-2 max-w-4xl">
              <span className="font-semibold">
                {t("repo.recommendation")}:{" "}
              </span>
              {comparison.recommendation}
            </p>
          )}
        </section>
      )}

      {mergedCards.length > 0 ? (
        <RepoGrid cards={mergedCards} searchId={sid} onSave={setSaveTarget} />
      ) : running ? (
        <p className="flex items-center gap-2 py-12 text-sm text-[var(--color-muted)]">
          <Spinner size={16} />
          {t("repo.searching")}
        </p>
      ) : effectiveStatus === "error" ? null : (
        <EmptyNote>{t("repo.noResults")}</EmptyNote>
      )}

      {saveTarget && (
        <SaveToCollection
          card={saveTarget}
          onClose={() => setSaveTarget(null)}
        />
      )}
    </div>
  );
}

/** Puts a repository into a collection, an existing or a new one. */
function SaveToCollection({
  card,
  onClose,
}: {
  card: RepoCardOut;
  onClose: () => void;
}) {
  const { t } = useLang();
  const [collections, setCollections] = useState<RepoCollectionOut[] | null>(
    null,
  );
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listRepoCollections()
      .then(setCollections)
      .catch((e: unknown) => {
        setCollections([]);
        setError(errorText(e, t));
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async (into: () => Promise<{ id: number; name: string }>) => {
    setBusy(true);
    setError(null);
    try {
      const { id, name } = await into();
      await api.addRepoCollectionItem(id, {
        full_name: card.full_name,
        url: card.url,
      });
      toast({ text: t("repo.savedTo", { name }) });
      onClose();
    } catch (e) {
      setError(errorText(e, t));
      setBusy(false);
    }
  };

  return (
    <Dialog
      title={`${t("repo.saveToCollection")}: ${card.full_name}`}
      onClose={onClose}
      className="max-w-sm"
    >
      <div className="overflow-y-auto p-4">
        {collections === null ? (
          <PageSpinner className="py-4!" />
        ) : (
          collections.length > 0 && (
            <ul className="mb-4 space-y-1.5">
              {collections.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => save(async () => c)}
                    className="flex min-h-11 w-full items-center justify-between gap-3 rounded-[var(--radius)] border border-[var(--color-border-strong)] px-3 text-left text-sm hover:bg-[var(--color-surface-2)] disabled:opacity-50"
                  >
                    <span className="min-w-0 break-words">{c.name}</span>
                    <span className="text-xs text-[var(--color-muted)]">
                      {c.item_count}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )
        )}
        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const name = newName.trim();
            if (name && !busy)
              void save(
                async () => (await api.createRepoCollection(name)).collection,
              );
          }}
        >
          <Input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder={t("repo.collectionName")}
            aria-label={t("repo.collectionName")}
            className="min-w-0 flex-1"
          />
          <Button type="submit" disabled={busy || !newName.trim()}>
            {busy ? (
              <Spinner size={14} className="text-current!" />
            ) : (
              t("repo.createAndSave")
            )}
          </Button>
        </form>
        {error && (
          <Notice tone="danger" className="mt-3" title={t("repo.saveFailed")}>
            {error}
          </Notice>
        )}
      </div>
    </Dialog>
  );
}
