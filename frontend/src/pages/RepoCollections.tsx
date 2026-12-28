import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ChevronDown, Download, ExternalLink, Plus, Trash2 } from "lucide-react";
import { api, repoCollectionExportUrl } from "../lib/api";
import { errorText } from "../lib/errors";
import type { RepoCollectionOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { deleteWithUndo, usePendingDeletes } from "../lib/undoableDelete";
import { cn } from "../lib/cn";
import { HISTORY_LIST } from "../components/HistoryRow";
import { RepoHeader } from "../components/RepoHeader";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { EmptyNote, LoadError } from "../components/ui/loadState";
import { PageSpinner } from "../components/ui/spinner";
import { toast } from "../components/ui/toast";

const ICON =
  "tap inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--color-muted)] hover:bg-[var(--color-elevated)]";

export function RepoCollections() {
  const { t } = useLang();
  const [collections, setCollections] = useState<RepoCollectionOut[] | null>(
    null,
  );
  const [loadError, setLoadError] = useState<unknown>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const [newName, setNewName] = useState("");
  const deleted = usePendingDeletes();

  const load = useCallback(async () => {
    try {
      setCollections(await api.listRepoCollections());
      setLoadError(null);
    } catch (e) {
      setLoadError(e);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    try {
      await api.createRepoCollection(name);
      setNewName("");
      await load();
    } catch (err) {
      toast({
        tone: "danger",
        text: t("repo.createFailed"),
        detail: errorText(err, t),
      });
    }
  };

  const rows = (collections ?? []).filter(
    (c) => !deleted.has(`collection-${c.id}`),
  );
  return (
    <div className="mx-auto max-w-3xl px-4 py-7 sm:py-10">
      <RepoHeader
        title={t("repo.collections")}
        description={t("repo.collectionsHint")}
      />

      <form onSubmit={create} className="mb-6 flex items-center gap-2">
        <Input
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          placeholder={t("repo.collectionName")}
          aria-label={t("repo.collectionName")}
          className="min-w-0 sm:max-w-xs"
        />
        <Button
          type="submit"
          disabled={!newName.trim()}
          className="shrink-0"
        >
          <Plus size={16} aria-hidden />
          {t("repo.newCollection")}
        </Button>
      </form>

      {loadError ? (
        <LoadError
          title={t("repo.collectionsFailed")}
          error={loadError}
          onRetry={load}
        />
      ) : collections === null ? (
        <PageSpinner className="py-8!" />
      ) : rows.length === 0 ? (
        <EmptyNote>{t("repo.noCollections")}</EmptyNote>
      ) : (
        <ul className={HISTORY_LIST}>
          {rows.map((c) => {
            const open = openId === c.id;
            return (
              <li key={c.id}>
                <div className="flex items-center gap-1 pr-2">
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => setOpenId(open ? null : c.id)}
                    className="flex min-h-12 min-w-0 flex-1 items-center gap-2 px-3 text-left text-sm font-medium focus-visible:-outline-offset-2"
                  >
                    <ChevronDown
                      size={14}
                      aria-hidden
                      className={cn(
                        "shrink-0 text-[var(--color-muted)] transition-transform",
                        !open && "-rotate-90",
                      )}
                    />
                    <span className="min-w-0 break-words">{c.name}</span>
                    <span className="text-xs font-normal text-[var(--color-muted)]">
                      {t(c.item_count === 1 ? "repo.count" : "repo.counts", {
                        n: c.item_count,
                      })}
                    </span>
                  </button>
                  {c.item_count > 0 && (
                    <a
                      href={repoCollectionExportUrl(c.id, "markdown")}
                      download
                      aria-label={`${t("repo.exportMd")}: ${c.name}`}
                      title={t("repo.exportMd")}
                      className={cn(ICON, "hover:text-[var(--color-fg)]")}
                    >
                      <Download size={15} aria-hidden />
                    </a>
                  )}
                  <button
                    type="button"
                    aria-label={`${t("common.delete")}: ${c.name}`}
                    onClick={() =>
                      deleteWithUndo({
                        key: `collection-${c.id}`,
                        message: t("repo.collectionDeleted"),
                        run: () => api.deleteRepoCollection(c.id),
                        onDone: load,
                        t,
                      })
                    }
                    className={cn(ICON, "hover:text-[var(--color-danger)]")}
                  >
                    <Trash2 size={15} aria-hidden />
                  </button>
                </div>
                {open && <Items collectionId={c.id} onChanged={load} />}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Items({
  collectionId,
  onChanged,
}: {
  collectionId: number;
  onChanged: () => Promise<void>;
}) {
  const { t } = useLang();
  const [items, setItems] = useState<RepoCollectionOut["items"] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const deleted = usePendingDeletes();

  const load = useCallback(async () => {
    try {
      setItems((await api.getRepoCollection(collectionId)).items);
      setError(null);
    } catch (e) {
      setError(e);
    }
  }, [collectionId]);
  useEffect(() => {
    void load();
  }, [load]);

  const rows = (items ?? []).filter(
    (it) => !deleted.has(`collection-item-${it.id}`),
  );
  return (
    <div className="border-t border-[var(--color-border)] bg-[var(--color-bg)] py-1.5 pl-9 pr-2">
      {error ? (
        <LoadError
          title={t("repo.collectionsFailed")}
          error={error}
          onRetry={load}
        />
      ) : items === null ? (
        <PageSpinner className="py-3!" />
      ) : rows.length === 0 ? (
        <p className="py-2 text-xs text-[var(--color-muted)]">
          {t("repo.emptyCollection")}
        </p>
      ) : (
        <ul>
          {rows.map((it) => (
            <li key={it.id} className="flex items-center gap-2 text-sm">
              <a
                href={it.url ?? `https://github.com/${it.full_name}`}
                target="_blank"
                rel="noreferrer noopener"
                className="tap flex min-w-0 flex-1 items-center gap-1.5 py-1 underline-offset-2 hover:underline"
              >
                <span className="truncate">{it.full_name}</span>
                <ExternalLink
                  size={12}
                  className="shrink-0 text-[var(--color-muted)]"
                  aria-hidden
                />
              </a>
              {it.note && (
                <span className="truncate text-xs text-[var(--color-muted)]">
                  {it.note}
                </span>
              )}
              <button
                type="button"
                aria-label={`${t("repo.removeItem")}: ${it.full_name}`}
                onClick={() =>
                  deleteWithUndo({
                    key: `collection-item-${it.id}`,
                    message: t("repo.itemRemoved"),
                    run: () => api.deleteRepoCollectionItem(collectionId, it.id),
                    onDone: () => Promise.all([load(), onChanged()]),
                    t,
                  })
                }
                className={cn(ICON, "hover:text-[var(--color-danger)]")}
              >
                <Trash2 size={14} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
