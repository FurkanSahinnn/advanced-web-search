import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, ChevronRight, RefreshCw } from "lucide-react";
import { api } from "../../lib/api";
import { failedProbe } from "../../lib/errors";
import { formatAgo, formatReset } from "../../lib/format";
import { useLang } from "../../lib/i18n";
import { activeFor, cliLabel } from "../../lib/models";
import { useDraft, useSettings } from "../../lib/settings-store";
import { useNow } from "../../lib/useNow";
import type {
  CliProviderStatus,
  CliState,
  ProbeResult,
  SettingsOut,
} from "../../lib/types";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Notice } from "../ui/notice";
import { Spinner } from "../ui/spinner";
import { CliStateHelp } from "../CliStateHelp";
import { LimitMeter } from "../LimitMeter";
import { cn } from "../../lib/cn";
import { CliModelPicker, type CliChoice } from "./CliModelPicker";
import { ProviderHeader } from "./ProviderHeader";
import { Group, ProbeOutcome, SaveBar, useAction } from "./shared";
import { StateDot, type DotTone } from "./StateDot";

export const CLI_TONE: Record<CliState, DotTone> = {
  checking: "off",
  not_installed: "off",
  signed_out: "warn",
  ready: "good",
  limit_reached: "warn",
  error: "danger",
  unreachable: "off",
};

export function CliProviderDetail({
  cli,
  settings,
}: {
  cli: CliProviderStatus;
  settings: SettingsOut;
}) {
  const { t } = useLang();
  const usable = cli.state === "ready" || cli.state === "limit_reached";
  const active =
    settings.active_llm.kind === "cli" &&
    settings.active_llm.provider === cli.id;

  return (
    <div className="space-y-4">
      <ProviderHeader
        name={cliLabel(cli.id)}
        description={t(
          cli.id === "opencode"
            ? "cli.description.opencode"
            : "cli.description",
          { name: cliLabel(cli.id) },
        )}
        active={active}
      />
      <StatusPanel cli={cli} />
      {active && !usable && cli.state !== "checking" && (
        <Notice tone="warn">{t("cli.activeButDown")}</Notice>
      )}
      {usable && cli.limits.length > 0 && (
        <Group title={t("limits.title")}>
          <div className="space-y-4">
            {cli.limits.map((l) => (
              <LimitMeter key={l.id} limit={l} />
            ))}
          </div>
        </Group>
      )}
      {usable && <ModelPanel cli={cli} settings={settings} active={active} />}
      {cli.state !== "unreachable" && <Advanced cli={cli} />}
    </div>
  );
}

function StatusPanel({ cli }: { cli: CliProviderStatus }) {
  const { t, lang } = useLang();
  const { checking, refreshCli } = useSettings();
  const now = useNow();
  const { error, run } = useAction();
  const busy = checking.has(cli.id) || cli.state === "checking";

  const nextReset = cli.limits
    .filter((l) => l.used_percent >= 100 && l.resets_at)
    .map((l) => l.resets_at as string)
    .sort()
    .at(-1);
  const facts = [
    cli.account,
    cli.plan && t("cli.plan", { plan: cli.plan }),
    cli.version && t("cli.version", { version: cli.version }),
    cli.state === "limit_reached" && formatReset(nextReset, now, lang, t),
  ].filter(Boolean);

  return (
    <Group>
      <div className="flex items-start gap-3 max-sm:flex-wrap">
        <StateDot tone={CLI_TONE[cli.state]} className="mt-1.5" />
        <div className="min-w-0 flex-1 max-sm:basis-[80%]" aria-live="polite">
          <p className="text-sm font-medium text-[var(--color-fg)]">
            {t(`cli.state.${cli.state}`)}
          </p>
          {facts.length > 0 && (
            <p className="mt-0.5 break-words text-xs text-[var(--color-muted)]">
              {facts.join(" · ")}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2 max-sm:flex-row-reverse sm:flex-col sm:items-end sm:gap-1">
          {cli.state !== "unreachable" && (
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => run(() => refreshCli(cli.id))}
            >
              <RefreshCw
                size={13}
                className={cn(busy && "animate-spin")}
                aria-hidden
              />
              {busy ? t("cli.checking") : t("cli.checkAgain")}
            </Button>
          )}
          {cli.checked_at && !busy && (
            <span className="text-[11px] text-[var(--color-muted)]">
              {formatAgo(cli.checked_at, now, t)}
            </span>
          )}
        </div>
      </div>
      <div className="mt-3 space-y-3 empty:hidden">
        <CliStateHelp cli={cli} />
        {error && (
          <Notice tone="danger" title={t("cli.checkFailed")}>
            {error}
          </Notice>
        )}
      </div>
    </Group>
  );
}

function ModelPanel({
  cli,
  settings,
  active,
}: {
  cli: CliProviderStatus;
  settings: SettingsOut;
  active: boolean;
}) {
  const { t } = useLang();
  const { save } = useSettings();
  const draft = useDraft<CliChoice>(
    `cli:${cli.id}`,
    active
      ? {
          model: settings.active_llm.model,
          effort: settings.active_llm.effort,
        }
      : { model: null, effort: null },
  );
  const { model, effort } = draft.value;
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<ProbeResult | null>(null);
  const { busy, error, run } = useAction();

  // A result only speaks for the choice it was made with.
  useEffect(() => setResult(null), [model, effort]);

  const test = async () => {
    setTesting(true);
    setResult(null);
    try {
      setResult(await api.testCliProvider(cli.id, { model, effort }));
    } catch (e) {
      setResult(failedProbe(e, t));
    } finally {
      setTesting(false);
    }
  };

  const use = () =>
    run(async () => {
      await save({ active_llm: activeFor("cli", cli.id, model, effort) });
      draft.clear();
    });

  const overrides = Object.values(settings.model_map).filter(Boolean).length;

  return (
    <Group title={t("model.title")} description={t("model.hint")}>
      <div className="space-y-4">
        <CliModelPicker status={cli} value={draft.value} onChange={draft.set} />
        <div className="flex flex-wrap items-center gap-2">
          {active && !draft.dirty ? (
            <span className="inline-flex h-8 items-center gap-1.5 pr-1 text-xs font-medium text-[var(--color-fg)]">
              <CheckCircle2
                size={14}
                className="text-[var(--color-good)]"
                aria-hidden
              />
              {t("providers.inUseLong")}
            </span>
          ) : (
            <Button size="sm" onClick={use} disabled={busy}>
              {busy && <Spinner size={13} className="text-current" />}
              {active ? t("settings.saveChoice") : t("providers.use")}
            </Button>
          )}
          <Button
            size="sm"
            variant="secondary"
            onClick={test}
            disabled={testing}
          >
            {testing && <Spinner size={13} className="text-current" />}
            {testing ? t("test.running") : t("test.action")}
          </Button>
          <span className="text-xs text-[var(--color-muted)]">
            {t("test.quotaNote")}
          </span>
        </div>
        {error && (
          <Notice tone="danger" title={t("settings.saveFailed")}>
            {error}
          </Notice>
        )}
        <div aria-live="polite" className="empty:-mt-4">
          {result && <ProbeOutcome result={result} />}
        </div>
        {active && overrides > 0 && (
          <p className="text-xs text-[var(--color-muted)]">
            {t("providers.overridesNote", { n: overrides })}{" "}
            <Link
              to="/settings/roles"
              className="font-medium text-[var(--color-accent-text)] underline underline-offset-2"
            >
              {t("providers.overridesLink")}
            </Link>
          </p>
        )}
      </div>
    </Group>
  );
}

function Advanced({ cli }: { cli: CliProviderStatus }) {
  const { t } = useLang();
  const { updateCli } = useSettings();
  const draft = useDraft(`cli-paths:${cli.id}`, {
    path: cli.custom_path ?? "",
    config_dir: cli.config_dir ?? "",
  });

  // Only the starting state; from then on the browser tracks open/closed.
  const [openAtFirst] = useState(cli.path_source === "custom" || draft.dirty);

  const save = async () => {
    const sent = draft.changes;
    await updateCli(
      cli.id,
      Object.fromEntries(
        Object.entries(sent).map(([k, v]) => [k, v?.trim() || null]),
      ),
    );
    draft.clear(sent);
  };

  return (
    <details
      className="group rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)]"
      open={openAtFirst}
    >
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-[var(--radius)] px-4 py-3 text-sm font-medium text-[var(--color-fg)] [&::-webkit-details-marker]:hidden">
        <ChevronRight
          size={14}
          className="text-[var(--color-muted)] transition-transform group-open:rotate-90"
          aria-hidden
        />
        {t("cli.advanced")}
      </summary>
      <div className="space-y-4 border-t border-[var(--color-border)] p-4">
        {cli.path && (
          <p className="text-xs text-[var(--color-muted)]">
            {t("cli.usedPath")}{" "}
            <span className="break-all font-mono text-[var(--color-fg)]">
              {cli.path}
            </span>
          </p>
        )}
        <Field label={t("cli.customPath")} hint={t("cli.customPathHint")}>
          {(props) => (
            <Input
              {...props}
              value={draft.value.path}
              onChange={(e) => draft.set({ path: e.target.value })}
              placeholder={cli.path ?? `/usr/local/bin/${cli.id}`}
              spellCheck={false}
              className="font-mono text-xs!"
            />
          )}
        </Field>
        <Field label={t("cli.configDir")} hint={t("cli.configDirHint")}>
          {(props) => (
            <Input
              {...props}
              value={draft.value.config_dir}
              onChange={(e) => draft.set({ config_dir: e.target.value })}
              spellCheck={false}
              className="font-mono text-xs!"
            />
          )}
        </Field>
        <SaveBar dirty={draft.dirty} onSave={save} onDiscard={draft.clear} />
        {cli.searched_paths.length > 0 && (
          <div>
            <p className="mb-1.5 text-xs font-medium text-[var(--color-fg)]">
              {t("cli.searchedPaths")}
            </p>
            <ul className="space-y-1 font-mono text-[11px] text-[var(--color-muted)]">
              {cli.searched_paths.map((p) => (
                <li key={p} className="break-all">
                  {p}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  );
}
