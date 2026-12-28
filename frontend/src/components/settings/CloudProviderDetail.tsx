import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { failedProbe, llmErrorTitle } from "../../lib/errors";
import { useLang } from "../../lib/i18n";
import { activeFor, providerLabel } from "../../lib/models";
import { useDraft, useSettings } from "../../lib/settings-store";
import type { ProbeResult, ProviderStatus, SettingsOut } from "../../lib/types";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Notice } from "../ui/notice";
import { Spinner } from "../ui/spinner";
import { ProviderHeader } from "./ProviderHeader";
import { Group, ProbeOutcome, useAction } from "./shared";
import { StateDot } from "./StateDot";
import { VaultPanel } from "./VaultPanel";

export function CloudProviderDetail({
  provider,
  settings,
}: {
  provider: ProviderStatus;
  settings: SettingsOut;
}) {
  const { t } = useLang();
  const { name } = provider;
  const active =
    settings.active_llm.kind === "cloud" &&
    settings.active_llm.provider === name;
  return (
    <div className="space-y-4">
      <ProviderHeader
        name={providerLabel(name)}
        description={t("cloud.description")}
        active={active}
      />
      {settings.vault.unlocked || provider.key_source === "env" ? (
        <KeyPanel provider={provider} canStore={settings.vault.unlocked} />
      ) : (
        <VaultPanel vault={settings.vault} />
      )}
      {provider.available && (
        <CloudModelPanel name={name} settings={settings} active={active} />
      )}
    </div>
  );
}

function KeyPanel({
  provider,
  canStore,
}: {
  provider: ProviderStatus;
  canStore: boolean;
}) {
  const { t } = useLang();
  const { reload } = useSettings();
  const [key, setKey] = useState("");
  const [rejected, setRejected] = useState<ProbeResult | null>(null);
  const { busy, error, run } = useAction();
  const fromEnv = provider.key_source === "env";

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setRejected(null);
    return run(async () => {
      const r = await api.setProviderKey(provider.name, key.trim(), true);
      if (r.ok) {
        setKey("");
        await reload();
      } else if (r.validation && !r.validation.ok) setRejected(r.validation);
      else throw new Error(r.error || t("common.error"));
    });
  };

  const remove = () =>
    run(async () => {
      const r = await api.deleteProviderKey(provider.name);
      if (!r.ok) throw new Error(r.error || t("common.error"));
      await reload();
    });

  return (
    <Group>
      <div className="flex items-start gap-3">
        <StateDot tone={provider.key_set ? "good" : "off"} className="mt-1.5" />
        <div className="min-w-0 flex-1" aria-live="polite">
          <p className="text-sm font-medium text-[var(--color-fg)]">
            {provider.key_set
              ? fromEnv
                ? t("cloud.keyFromEnv")
                : t("cloud.keyStored")
              : t("providers.noKey")}
          </p>
          {provider.key_hint && (
            <p className="mt-0.5 font-mono text-xs text-[var(--color-muted)]">
              ••••{provider.key_hint}
            </p>
          )}
        </div>
        {provider.key_set && !fromEnv && (
          <Button size="sm" variant="ghost" onClick={remove} disabled={busy}>
            {t("cloud.removeKey")}
          </Button>
        )}
      </div>
      {canStore && (
        <form onSubmit={submit} className="mt-4 space-y-3">
          <Field
            label={provider.key_set ? t("cloud.replaceKey") : t("cloud.key")}
            hint={
              <>
                {t("cloud.keyHint")}{" "}
                <Link
                  to="/settings/providers?id=vault"
                  className="font-medium text-[var(--color-accent-text)] underline underline-offset-2"
                >
                  {t("vault.manage")}
                </Link>
              </>
            }
          >
            {(props) => (
              <Input
                {...props}
                type="password"
                value={key}
                onChange={(e) => setKey(e.target.value)}
                autoComplete="off"
                spellCheck={false}
              />
            )}
          </Field>
          <Button size="sm" type="submit" disabled={busy || !key.trim()}>
            {busy && <Spinner size={13} className="text-current!" />}
            {busy ? t("cloud.verifying") : t("cloud.verify")}
          </Button>
        </form>
      )}
      {rejected && (
        <Notice
          tone="danger"
          className="mt-3"
          title={llmErrorTitle(rejected.kind, t)}
        >
          {rejected.error} {t("cloud.notStored")}
        </Notice>
      )}
      {error && (
        <Notice tone="danger" className="mt-3">
          {error}
        </Notice>
      )}
    </Group>
  );
}

function CloudModelPanel({
  name,
  settings,
  active,
}: {
  name: string;
  settings: SettingsOut;
  active: boolean;
}) {
  const { t } = useLang();
  const { save } = useSettings();
  const fallback = settings.cloud_defaults[name] ?? "";
  const draft = useDraft(`cloud:${name}`, {
    model: (active && settings.active_llm.model) || "",
  });
  const model = draft.value.model.trim();
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<ProbeResult | null>(null);
  const { busy, error, run } = useAction();

  // Ids may be typed with or without the provider in front.
  const fullId = model
    ? model.startsWith(`${name}/`)
      ? model
      : `${name}/${model}`
    : fallback;

  const test = async () => {
    setTesting(true);
    setResult(null);
    try {
      setResult(await api.testLlm({ model: fullId }));
    } catch (e) {
      setResult(failedProbe(e, t));
    } finally {
      setTesting(false);
    }
  };

  return (
    <Group title={t("model.title")}>
      <div className="space-y-4">
        <Field
          label={t("model.label")}
          hint={t("cloud.modelHint", { model: fallback })}
        >
          {(props) => (
            <Input
              {...props}
              value={draft.value.model}
              onChange={(e) => {
                setResult(null);
                draft.set({ model: e.target.value });
              }}
              placeholder={fallback}
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              className="font-mono text-xs!"
            />
          )}
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            disabled={busy || (active && !draft.dirty)}
            onClick={() =>
              run(async () => {
                await save({
                  active_llm: activeFor("cloud", name, model ? fullId : null),
                });
                draft.clear();
              })
            }
          >
            {busy && <Spinner size={13} className="text-current!" />}
            {active
              ? draft.dirty
                ? t("settings.saveChoice")
                : t("providers.inUse")
              : t("providers.use")}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={test}
            disabled={testing}
          >
            {testing && <Spinner size={13} className="text-current!" />}
            {testing ? t("test.running") : t("test.action")}
          </Button>
        </div>
        {error && (
          <Notice tone="danger" title={t("settings.saveFailed")}>
            {error}
          </Notice>
        )}
        <div aria-live="polite" className="empty:-mt-4">
          {result && <ProbeOutcome result={result} />}
        </div>
      </div>
    </Group>
  );
}
