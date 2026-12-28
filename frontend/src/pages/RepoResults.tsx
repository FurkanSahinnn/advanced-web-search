import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertTriangle, Download, GitCompare, X } from "lucide-react";
import { api, repoExportUrl } from "../lib/api";
import { useRepoStream } from "../lib/sse";
import { reconstructRepoTrace } from "../lib/reconstructRepoTrace";
import type {
  RepoCardOut,
  RepoCollectionOut,
  RepoComparison,
  RepoSearchDetail,
} from "../lib/types";
import { useLang } from "../lib/i18n";
import { usageText, useUsesPlan } from "../lib/usage";
import { Button } from "../components/ui/button";
import { Spinner } from "../components/ui/spinner";
import { StatusBadge } from "../components/StatusBadge";
import { RepoGrid } from "../components/RepoCard";
import { RepoTrace } from "../components/RepoTrace";
import { RunRecovery } from "../components/RunRecovery";
import { RunWarnings } from "../components/RunWarnings";

export function RepoResults() {
  const { searchId } = useParams<{ searchId: string }>();
  const sid = Number(searchId);
  const { t, lang } = useLang();
  const usesPlan = useUsesPlan();

  const [detail, setDetail] = useState<RepoSearchDetail | null>(null);
  const [saveTarget, setSaveTarget] = useState<RepoCardOut | null>(null);
  const stream = useRepoStream(Number.isFinite(sid) ? sid : null);

  useEffect(() => {
    let active = true;
    api
      .getRepoSearch(sid)
      .then((d) => active && setDetail(d))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [sid, stream.status]);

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

  const effectiveStatus =
    stream.status === "idle" ? (detail?.status ?? "running") : stream.status;
  const comparison: RepoComparison | null =
    stream.comparison ?? detail?.comparison ?? null;
  const intent = stream.intent ?? detail?.intent ?? null;

  const liveHasTrace = stream.events.some(
    (e) => e.type === "node_started" || e.type === "repo_card",
  );
  const traceEvents = liveHasTrace
    ? stream.events
    : reconstructRepoTrace({
        searchId: sid,
        status: effectiveStatus,
        cardCount: mergedCards.length,
        hasComparison: Boolean(comparison?.summary),
      });

  const running =
    effectiveStatus === "running" || effectiveStatus === "connecting";

  const cancel = async () => {
    await api.cancelRepoSearch(sid).catch(() => {});
  };

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-6">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <StatusBadge status={effectiveStatus} />
        {intent && (
          <span className="text-sm text-[var(--color-muted)]">{intent}</span>
        )}
        <div className="ml-auto flex items-center gap-2">
          {stream.cost && stream.cost.calls > 0 && (
            <span className="text-xs text-[var(--color-muted)]">
              {usageText(stream.cost, usesPlan, lang, t)}
            </span>
          )}
          {running && (
            <Button
              variant="danger"
              size="sm"
              onClick={cancel}
              aria-label={t("run.cancel")}
            >
              <X size={14} aria-hidden />
            </Button>
          )}
          <a href={repoExportUrl(sid, "markdown")} download>
            <Button variant="outline" size="sm">
              <Download size={14} />
              {t("repo.exportMd")}
            </Button>
          </a>
          <a href={repoExportUrl(sid, "csv")} download>
            <Button variant="outline" size="sm">
              <Download size={14} />
              {t("repo.exportCsv")}
            </Button>
          </a>
        </div>
      </div>

      {effectiveStatus === "error" && (
        <div className="mb-4 overflow-hidden rounded-[var(--radius)] border border-[var(--color-border)] *:border-b-0">
          <RunRecovery
            onResume={(body) => api.resumeRepoSearch(sid, body)}
            pause={null}
            error={stream.error ?? detail?.error ?? null}
            onResumed={stream.reopen}
          />
        </div>
      )}
      {stream.warnings.length > 0 && (
        <div className="mb-4 *:border-b-0 *:px-0 *:py-0">
          <RunWarnings warnings={stream.warnings} />
        </div>
      )}

      <div className="mb-4">
        <RepoTrace events={traceEvents} activeNode={stream.activeNode} />
      </div>

      {stream.rateLimit && (
        <div className="mb-4 flex items-start gap-2 rounded-lg border border-[color-mix(in_srgb,var(--color-warn)_40%,transparent)] bg-[color-mix(in_srgb,var(--color-warn)_12%,transparent)] px-3 py-2 text-xs text-[var(--color-warn)]">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" />
          <span>{stream.rateLimit.message ?? t("repo.rateLimited")}</span>
        </div>
      )}

      {comparison?.summary && (
        <div className="mb-4 rounded-xl border border-[color-mix(in_srgb,var(--color-accent)_35%,transparent)] bg-[var(--color-accent-soft)] p-4">
          <div className="mb-1 flex items-center gap-1.5 text-sm font-semibold text-[var(--color-accent)]">
            <GitCompare size={15} />
            {t("repo.comparison")}
          </div>
          <p className="text-sm text-[var(--color-fg)]">{comparison.summary}</p>
          {comparison.recommendation && (
            <p className="mt-2 text-sm text-[var(--color-fg)]">
              <span className="font-medium">{t("repo.recommendation")}: </span>
              {comparison.recommendation}
            </p>
          )}
        </div>
      )}

      {mergedCards.length === 0 && running ? (
        <div className="flex items-center gap-2 py-12 text-sm text-[var(--color-muted)]">
          <Spinner size={16} />
          {t("repo.searching")}
        </div>
      ) : mergedCards.length === 0 && effectiveStatus === "error" ? null : mergedCards.length === 0 ? (
        <p className="py-12 text-center text-sm text-[var(--color-faint)]">
          {t("repo.noResults")}
        </p>
      ) : (
        <RepoGrid cards={mergedCards} searchId={sid} onSave={setSaveTarget} />
      )}

      {saveTarget && (
        <SaveToCollectionModal
          card={saveTarget}
          onClose={() => setSaveTarget(null)}
        />
      )}
    </div>
  );
}

/** Lightweight save-to-collection picker (create or pick, then add the repo). */
function SaveToCollectionModal({
  card,
  onClose,
}: {
  card: RepoCardOut | null;
  onClose: () => void;
}) {
  const { t } = useLang();
  const [collections, setCollections] = useState<RepoCollectionOut[]>([]);
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (card)
      api
        .listRepoCollections()
        .then(setCollections)
        .catch(() => setCollections([]));
  }, [card]);

  if (!card) return null;

  const addTo = async (collectionId: number) => {
    setBusy(true);
    await api
      .addRepoCollectionItem(collectionId, {
        full_name: card.full_name,
        url: card.url,
      })
      .catch(() => {});
    setBusy(false);
    onClose();
  };

  const createAndAdd = async () => {
    if (!newName.trim() || busy) return;
    setBusy(true);
    try {
      const { collection } = await api.createRepoCollection(newName.trim());
      await api.addRepoCollectionItem(collection.id, {
        full_name: card.full_name,
        url: card.url,
      });
    } catch {
      /* ignore */
    }
    setBusy(false);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-sm rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 text-sm font-semibold text-[var(--color-fg)]">
          {t("repo.saveToCollection")} — {card.full_name}
        </div>
        <div className="mb-3 max-h-48 space-y-1 overflow-auto">
          {collections.map((c) => (
            <button
              key={c.id}
              disabled={busy}
              onClick={() => addTo(c.id)}
              className="flex w-full items-center justify-between rounded-md border border-[var(--color-border)] px-3 py-2 text-left text-sm text-[var(--color-fg)] hover:border-[var(--color-border-strong)]"
            >
              <span>{c.name}</span>
              <span className="text-xs text-[var(--color-faint)]">
                {c.item_count}
              </span>
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1.5">
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder={t("repo.collectionName")}
            className="h-9 flex-1 rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface-2)] px-3 text-sm text-[var(--color-fg)] focus:border-[var(--color-accent)] focus:outline-none"
          />
          <Button size="sm" onClick={createAndAdd} disabled={busy}>
            {busy ? <Spinner size={14} /> : t("repo.newCollection")}
          </Button>
        </div>
      </div>
    </div>
  );
}
