import { useEffect, useState } from "react";
import { Download, ExternalLink, FolderGit2, Plus, Trash2 } from "lucide-react";
import { api, repoCollectionExportUrl } from "../lib/api";
import type { RepoCollectionOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";

export function RepoCollections() {
  const { t } = useLang();
  const [collections, setCollections] = useState<RepoCollectionOut[]>([]);
  const [openId, setOpenId] = useState<number | null>(null);
  const [open, setOpen] = useState<RepoCollectionOut | null>(null);
  const [newName, setNewName] = useState("");

  const load = () =>
    api
      .listRepoCollections()
      .then(setCollections)
      .catch(() => setCollections([]));

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (openId == null) {
      setOpen(null);
      return;
    }
    api
      .getRepoCollection(openId)
      .then(setOpen)
      .catch(() => setOpen(null));
  }, [openId]);

  const create = async () => {
    if (!newName.trim()) return;
    await api.createRepoCollection(newName.trim()).catch(() => {});
    setNewName("");
    load();
  };

  const removeCollection = async (id: number) => {
    await api.deleteRepoCollection(id).catch(() => {});
    if (openId === id) setOpenId(null);
    load();
  };

  const removeItem = async (collectionId: number, itemId: number) => {
    await api.deleteRepoCollectionItem(collectionId, itemId).catch(() => {});
    if (openId === collectionId)
      api.getRepoCollection(collectionId).then(setOpen).catch(() => {});
    load();
  };

  return (
    <div className="mx-auto max-w-[900px] px-4 py-8">
      <div className="mb-6 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[var(--color-accent-soft)] text-[var(--color-accent)]">
          <FolderGit2 size={22} />
        </div>
        <h1 className="text-xl font-bold tracking-tight text-[var(--color-fg)]">
          {t("repo.collections")}
        </h1>
      </div>

      <div className="mb-6 flex items-center gap-2">
        <Input
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && create()}
          placeholder={t("repo.collectionName")}
          className="max-w-xs"
        />
        <Button onClick={create}>
          <Plus size={16} />
          {t("repo.newCollection")}
        </Button>
      </div>

      {collections.length === 0 ? (
        <p className="text-sm text-[var(--color-faint)]">
          {t("repo.noCollections")}
        </p>
      ) : (
        <div className="space-y-2">
          {collections.map((c) => (
            <div
              key={c.id}
              className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]"
            >
              <div className="flex items-center gap-2 px-3 py-2">
                <button
                  onClick={() => setOpenId(openId === c.id ? null : c.id)}
                  className="flex-1 text-left text-sm font-medium text-[var(--color-fg)]"
                >
                  {c.name}
                  <span className="ml-2 text-xs text-[var(--color-faint)]">
                    {c.item_count}
                  </span>
                </button>
                {c.item_count > 0 && (
                  <a
                    href={repoCollectionExportUrl(c.id, "markdown")}
                    download
                    title={t("repo.exportMd")}
                    className="text-[var(--color-faint)] hover:text-[var(--color-accent)]"
                  >
                    <Download size={15} />
                  </a>
                )}
                <button
                  onClick={() => removeCollection(c.id)}
                  className="text-[var(--color-faint)] hover:text-[var(--color-danger)]"
                >
                  <Trash2 size={15} />
                </button>
              </div>
              {openId === c.id && open && (
                <div className="border-t border-[var(--color-border)] px-3 py-2">
                  {open.items.length === 0 ? (
                    <p className="py-1 text-xs text-[var(--color-faint)]">
                      {t("repo.emptyCollection")}
                    </p>
                  ) : (
                    <ul className="space-y-1">
                      {open.items.map((it) => (
                        <li
                          key={it.id}
                          className="flex items-center gap-2 text-sm"
                        >
                          <a
                            href={it.url ?? `https://github.com/${it.full_name}`}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="flex-1 truncate text-[var(--color-fg)] hover:text-[var(--color-accent)]"
                          >
                            {it.full_name}
                            <ExternalLink size={11} className="mb-0.5 ml-1 inline" />
                          </a>
                          {it.note && (
                            <span className="text-xs text-[var(--color-faint)]">
                              {it.note}
                            </span>
                          )}
                          <button
                            onClick={() => removeItem(c.id, it.id)}
                            className="text-[var(--color-faint)] hover:text-[var(--color-danger)]"
                          >
                            <Trash2 size={13} />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
