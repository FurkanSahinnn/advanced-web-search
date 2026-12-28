import { useEffect } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { errorText } from "../../lib/errors";
import { useLang } from "../../lib/i18n";
import type { T } from "../../lib/i18n";
import {
  backendValue,
  cliLabel,
  isCliId,
  providerLabel,
} from "../../lib/models";
import { useCliAutoRefresh, useSettings } from "../../lib/settings-store";
import type { CliProviderStatus, SettingsOut } from "../../lib/types";
import { ModelSwitcher } from "../ModelSwitcher";
import { Notice } from "../ui/notice";
import { Spinner } from "../ui/spinner";
import { cn } from "../../lib/cn";
import { CLI_TONE, CliProviderDetail } from "./CliProviderDetail";
import { CloudProviderDetail } from "./CloudProviderDetail";
import { CustomEndpointDetail } from "./CustomEndpointDetail";
import { OllamaDetail } from "./OllamaDetail";
import { ProviderHeader } from "./ProviderHeader";
import { SectionHeader } from "./shared";
import { StateDot, type DotTone } from "./StateDot";
import { VaultPanel } from "./VaultPanel";

interface Entry {
  id: string;
  name: string;
  status: string;
  tone: DotTone;
  backend?: string;
}

function buildGroups(
  settings: SettingsOut,
  clis: CliProviderStatus[] | null,
  t: T,
): { title: string; entries: Entry[] }[] {
  const { llm, custom_endpoint: custom, vault } = settings;
  const customReady = !!(custom.base_url && custom.model);
  return [
    {
      title: t("providers.group.computer"),
      entries: (clis ?? []).map((c) => ({
        id: c.id,
        name: cliLabel(c.id),
        status: t(`cli.state.${c.state}`),
        tone: CLI_TONE[c.state],
        backend: `cli:${c.id}`,
      })),
    },
    {
      title: t("providers.group.local"),
      entries: [
        {
          id: "ollama",
          name: "Ollama",
          status: !settings.use_local_llm
            ? t("ollama.offShort")
            : llm.ollama_available
              ? t("providers.models", { n: llm.ollama_models.length })
              : t("providers.ollamaDown"),
          tone: llm.ollama_available ? "good" : "off",
          backend: "ollama",
        },
        {
          id: "custom",
          name: t("providers.custom"),
          status: customReady
            ? (custom.model ?? "")
            : t("providers.notConfigured"),
          tone: customReady ? "good" : "off",
          backend: "custom",
        },
      ],
    },
    {
      title: t("providers.group.cloud"),
      entries: [
        ...settings.providers
          .filter((p) => p.kind === "cloud")
          .map((p): Entry => ({
            id: p.name,
            name: providerLabel(p.name),
            status: p.available
              ? t("providers.keySet")
              : p.key_set
                ? t("vault.locked")
                : t("providers.noKey"),
            tone: p.available ? "good" : p.key_set ? "warn" : "off",
            backend: `cloud:${p.name}`,
          })),
        {
          id: "vault",
          name: t("vault.title"),
          status: t(
            !vault.configured
              ? "vault.new"
              : vault.unlocked
                ? "vault.unlocked"
                : "vault.locked",
          ),
          tone: !vault.configured ? "off" : vault.unlocked ? "good" : "warn",
        },
      ],
    },
  ];
}

function defaultEntry(settings: SettingsOut, entries: Entry[]): string {
  const current = backendValue(settings.active_llm);
  return (entries.find((e) => e.backend === current) ?? entries[0]).id;
}

export function ProvidersSection({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  const { clis, clisError } = useSettings();
  const [params, setParams] = useSearchParams();
  useCliAutoRefresh();

  const groups = buildGroups(settings, clis, t);
  const entries = groups.flatMap((g) => g.entries);
  const requested = params.get("id");
  const chosen = entries.some((e) => e.id === requested) ? requested : null;
  const selected = chosen ?? defaultEntry(settings, entries);

  // On a phone the list and the details are separate screens.
  useEffect(() => {
    if (chosen && window.matchMedia("(max-width: 1023px)").matches)
      window.scrollTo({ top: 0 });
  }, [chosen]);

  return (
    <div>
      <div className={cn(chosen && "max-lg:hidden")}>
        <SectionHeader
          title={t("settings.section.providers")}
          description={t("providers.intro")}
        />
        <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="text-[13px] text-[var(--color-muted)]">
            {t("providers.current")}
          </span>
          <ModelSwitcher />
        </div>
        {settings.active_llm.kind === "auto" && (
          <p className="-mt-3 mb-5 max-w-2xl text-xs leading-relaxed text-[var(--color-muted)]">
            {t("providers.autoHint")}
          </p>
        )}
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <nav
          aria-label={t("settings.section.providers")}
          className={cn("space-y-5", chosen && "max-lg:hidden")}
        >
          {groups.map((g) => (
            <div key={g.title}>
              <h3 className="mb-1.5 px-2.5 text-xs font-medium text-[var(--color-muted)]">
                {g.title}
              </h3>
              {g.entries.length === 0 &&
                (clisError ? (
                  <Notice tone="danger">{errorText(clisError, t)}</Notice>
                ) : (
                  <p className="flex items-center gap-2 px-2.5 py-2 text-xs text-[var(--color-muted)]">
                    <Spinner size={13} /> {t("cli.state.checking")}
                  </p>
                ))}
              <ul className="space-y-0.5">
                {g.entries.map((e) => (
                  <li key={e.id}>
                    <EntryButton
                      entry={e}
                      selected={e.id === selected}
                      current={
                        !!e.backend &&
                        e.backend === backendValue(settings.active_llm)
                      }
                      onSelect={() => setParams({ id: e.id })}
                    />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className={cn("min-w-0", !chosen && "max-lg:hidden")}>
          <Link
            to="/settings/providers"
            className="mb-4 inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-accent-text)] lg:hidden"
          >
            <ArrowLeft size={14} aria-hidden /> {t("providers.back")}
          </Link>
          <Detail key={selected} id={selected} settings={settings} />
        </div>
      </div>
    </div>
  );
}

function EntryButton({
  entry,
  selected,
  current,
  onSelect,
}: {
  entry: Entry;
  selected: boolean;
  current: boolean;
  onSelect: () => void;
}) {
  const { t } = useLang();
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "flex w-full items-center gap-2.5 rounded-[var(--radius)] px-2.5 py-2 text-left transition-colors hover:bg-[var(--color-surface-2)]",
        // On a phone the list is a menu; nothing in it is open yet.
        selected && "lg:bg-[var(--color-elevated)]",
      )}
    >
      <StateDot tone={entry.tone} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[13px] font-medium text-[var(--color-fg)]">
          {entry.name}
        </span>
        <span className="block truncate text-[11px] text-[var(--color-muted)]">
          {entry.status}
        </span>
      </span>
      {current && (
        <span className="shrink-0 text-[11px] font-medium text-[var(--color-accent-text)]">
          {t("providers.inUse")}
        </span>
      )}
    </button>
  );
}

function Detail({ id, settings }: { id: string; settings: SettingsOut }) {
  const { t } = useLang();
  const { clis } = useSettings();
  if (isCliId(id)) {
    const cli = clis?.find((c) => c.id === id);
    return cli ? <CliProviderDetail cli={cli} settings={settings} /> : null;
  }
  if (id === "ollama") return <OllamaDetail settings={settings} />;
  if (id === "custom") return <CustomEndpointDetail settings={settings} />;
  if (id === "vault")
    return (
      <div className="space-y-4">
        <ProviderHeader
          name={t("vault.title")}
          description={t("vault.description")}
        />
        <VaultPanel vault={settings.vault} />
      </div>
    );
  const cloud = settings.providers.find(
    (p) => p.kind === "cloud" && p.name === id,
  );
  return cloud ? (
    <CloudProviderDetail provider={cloud} settings={settings} />
  ) : null;
}
