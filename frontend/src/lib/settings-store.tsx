import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api } from "./api";
import type {
  CliId,
  CliProviderStatus,
  CliProviderUpdate,
  LLMMode,
  SettingsOut,
  SettingsUpdate,
} from "./types";

type Edits = Record<string, unknown>;

interface SettingsStore {
  settings: SettingsOut | null;
  /** Why the settings could not be loaded; null once they are. */
  loadError: unknown;
  mode: LLMMode | null;
  reload: () => Promise<void>;
  /** PATCH /settings. Rejects on failure; every screen sees the new values. */
  save: (body: SettingsUpdate) => Promise<SettingsOut>;

  /** null until the first answer (or when the server has no such endpoint). */
  clis: CliProviderStatus[] | null;
  clisError: unknown;
  checking: ReadonlySet<CliId>;
  refreshCli: (id: CliId) => Promise<void>;
  updateCli: (id: CliId, body: CliProviderUpdate) => Promise<void>;

  drafts: Readonly<Record<string, Edits>>;
  editDraft: (key: string, change: (edits: Edits) => Edits) => void;
}

const Ctx = createContext<SettingsStore | null>(null);

const POLL_MS = 1500;
const MAX_POLLS = 40;

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<SettingsOut | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [clis, setClis] = useState<CliProviderStatus[] | null>(null);
  const [clisError, setClisError] = useState<unknown>(null);
  const [checking, setChecking] = useState<ReadonlySet<CliId>>(new Set());
  const [drafts, setDrafts] = useState<Record<string, Edits>>({});

  // Reads and writes of the settings run one after another, so an older
  // response can never overwrite a newer one.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const enqueue = useCallback(
    (call: () => Promise<SettingsOut>): Promise<SettingsOut> => {
      const next = queue.current.then(call, call).then((s) => {
        setSettings(s);
        setLoadError(null);
        return s;
      });
      queue.current = next;
      return next;
    },
    [],
  );

  const reload = useCallback(async () => {
    try {
      await enqueue(api.getSettings);
    } catch (e) {
      setLoadError(e ?? new Error());
    }
  }, [enqueue]);

  const save = useCallback(
    (body: SettingsUpdate) => enqueue(() => api.patchSettings(body)),
    [enqueue],
  );

  const loadClis = useCallback(async () => {
    try {
      setClis(await api.getCliProviders());
      setClisError(null);
    } catch (e) {
      setClisError(e ?? new Error());
    }
  }, []);

  useEffect(() => {
    void reload();
    void loadClis();
  }, [reload, loadClis]);

  // The server answers "checking" while its first probe is still running.
  const polls = useRef(0);
  useEffect(() => {
    if (!clis?.some((c) => c.state === "checking")) {
      polls.current = 0;
      return;
    }
    if (polls.current >= MAX_POLLS) return;
    const id = setTimeout(() => {
      polls.current += 1;
      void loadClis();
    }, POLL_MS);
    return () => clearTimeout(id);
  }, [clis, loadClis]);

  const activeCli =
    settings?.active_llm.kind === "cli" ? settings.active_llm.provider : null;

  const runCheck = useCallback(
    async (id: CliId, call: () => Promise<CliProviderStatus>) => {
      setChecking((prev) => new Set(prev).add(id));
      try {
        const status = await call();
        setClis((prev) =>
          prev ? prev.map((c) => (c.id === id ? status : c)) : [status],
        );
        setClisError(null);
        // Whether the active CLI works is part of the settings as well.
        if (id === activeCli) void reload();
      } finally {
        setChecking((prev) => {
          const next = new Set(prev);
          next.delete(id);
          return next;
        });
      }
    },
    [activeCli, reload],
  );

  const refreshCli = useCallback(
    (id: CliId) => runCheck(id, () => api.refreshCliProvider(id)),
    [runCheck],
  );

  const updateCli = useCallback(
    (id: CliId, body: CliProviderUpdate) =>
      runCheck(id, () => api.patchCliProvider(id, body)),
    [runCheck],
  );

  const editDraft = useCallback(
    (key: string, change: (edits: Edits) => Edits) => {
      setDrafts((prev) => {
        const { [key]: current = {}, ...rest } = prev;
        const next = change(current);
        return Object.keys(next).length > 0 ? { ...rest, [key]: next } : rest;
      });
    },
    [],
  );

  const value = useMemo<SettingsStore>(
    () => ({
      settings,
      loadError: settings ? null : loadError,
      mode: settings?.llm.mode ?? null,
      reload,
      save,
      clis,
      clisError,
      checking,
      refreshCli,
      updateCli,
      drafts,
      editDraft,
    }),
    [
      settings,
      loadError,
      reload,
      save,
      clis,
      clisError,
      checking,
      refreshCli,
      updateCli,
      drafts,
      editDraft,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSettings(): SettingsStore {
  const store = useContext(Ctx);
  if (!store) throw new Error("useSettings needs a <SettingsProvider>");
  return store;
}

const same = (a: unknown, b: unknown) =>
  JSON.stringify(a) === JSON.stringify(b);

export interface Draft<V extends object> {
  value: V;
  /** Only the fields that differ from what is saved. */
  changes: Partial<V>;
  dirty: boolean;
  set: (patch: Partial<V>) => void;
  /** Forget the edits; with `sent`, only those still equal to what was sent. */
  clear: (sent?: Partial<V>) => void;
}

/**
 * Unsaved edits on top of the saved values. Only edited fields are kept, so a
 * refresh updates everything the user has not touched, and the edits survive
 * moving between pages.
 */
export function useDraft<V extends object>(key: string, saved: V): Draft<V> {
  const { drafts, editDraft } = useSettings();
  const edits = (drafts[key] ?? {}) as Partial<V>;
  const changes = Object.fromEntries(
    Object.entries(edits).filter(([k, v]) => !same(v, saved[k as keyof V])),
  ) as Partial<V>;
  return {
    value: { ...saved, ...edits },
    changes,
    dirty: Object.keys(changes).length > 0,
    set: (patch) =>
      editDraft(key, (cur) =>
        Object.fromEntries(
          Object.entries({ ...cur, ...patch }).filter(
            ([k, v]) => !same(v, saved[k as keyof V]),
          ),
        ),
      ),
    clear: (sent) =>
      editDraft(key, (cur) =>
        sent
          ? Object.fromEntries(
              Object.entries(cur).filter(
                ([k, v]) => !(k in sent && same(v, sent[k as keyof V])),
              ),
            )
          : {},
      ),
  };
}

const READY_MAX_AGE_MS = 5 * 60_000;
// Someone who is being told to install or sign in comes back right after.
const PENDING_MAX_AGE_MS = 10_000;

function isStale(cli: CliProviderStatus): boolean {
  if (cli.state === "checking" || cli.state === "unreachable") return false;
  if (!cli.checked_at) return true;
  const maxAge = cli.state === "ready" ? READY_MAX_AGE_MS : PENDING_MAX_AGE_MS;
  return Date.now() - new Date(cli.checked_at).getTime() > maxAge;
}

/** Re-checks stale CLIs when the caller appears and when the window is focused. */
export function useCliAutoRefresh(enabled = true) {
  const { clis, checking, refreshCli } = useSettings();
  const loaded = clis !== null;
  const run = useRef(() => {});
  run.current = () => {
    for (const cli of clis ?? [])
      if (isStale(cli) && !checking.has(cli.id))
        refreshCli(cli.id).catch(() => {});
  };
  useEffect(() => {
    if (!enabled || !loaded) return;
    const onFocus = () => run.current();
    onFocus();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [enabled, loaded]);
}
