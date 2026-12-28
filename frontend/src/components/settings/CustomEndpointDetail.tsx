import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { failedProbe } from "../../lib/errors";
import { useLang } from "../../lib/i18n";
import { activeFor } from "../../lib/models";
import { useDraft, useSettings } from "../../lib/settings-store";
import type { ProbeResult, SettingsOut } from "../../lib/types";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Spinner } from "../ui/spinner";
import { ProviderHeader } from "./ProviderHeader";
import { Group, ProbeOutcome, SaveBar, useAction } from "./shared";
import { UseBackend } from "./UseBackend";

export function CustomEndpointDetail({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  const { save, reload } = useSettings();
  const { custom_endpoint: saved, vault } = settings;
  const draft = useDraft("custom", {
    custom_base_url: saved.base_url ?? "",
    custom_model: saved.model ?? "",
  });
  const url = draft.value.custom_base_url.trim();
  const model = draft.value.custom_model.trim();
  // A typed key stays in this component only.
  const [key, setKey] = useState("");
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<ProbeResult | null>(null);
  const removal = useAction();
  const active = settings.active_llm.kind === "custom";

  useEffect(() => setResult(null), [url, model, key]);

  const test = async () => {
    setTesting(true);
    setResult(null);
    try {
      setResult(await api.testEndpoint(url, model, key.trim() || undefined));
    } catch (e) {
      setResult(failedProbe(e, t));
    } finally {
      setTesting(false);
    }
  };

  const onSave = async () => {
    const sent = draft.changes;
    if (draft.dirty) {
      await save({
        ...("custom_base_url" in sent && { custom_base_url: url || null }),
        ...("custom_model" in sent && { custom_model: model || null }),
      });
      draft.clear(sent);
    }
    if (key.trim()) {
      const r = await api.setProviderKey("custom", key.trim(), false);
      if (!r.ok) throw new Error(r.error || t("common.error"));
      setKey("");
      await reload();
    }
  };

  const removeKey = () =>
    removal.run(async () => {
      const r = await api.deleteProviderKey("custom");
      if (!r.ok) throw new Error(r.error || t("common.error"));
      await reload();
    });

  return (
    <div className="space-y-4">
      <ProviderHeader
        name={t("providers.custom")}
        description={t("custom.description")}
        active={active}
      />
      <Group title={t("providers.connection")}>
        <div className="space-y-4">
          <Field label={t("custom.url")} hint={t("custom.urlHint")}>
            {(props) => (
              <Input
                {...props}
                value={draft.value.custom_base_url}
                onChange={(e) => draft.set({ custom_base_url: e.target.value })}
                placeholder="http://localhost:1234/v1"
                inputMode="url"
                spellCheck={false}
                autoCapitalize="off"
              />
            )}
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("custom.model")}>
              {(props) => (
                <Input
                  {...props}
                  value={draft.value.custom_model}
                  onChange={(e) => draft.set({ custom_model: e.target.value })}
                  placeholder="qwen3-8b"
                  spellCheck={false}
                  autoCapitalize="off"
                />
              )}
            </Field>
            <Field
              label={t("custom.key")}
              hint={
                !vault.unlocked ? (
                  <>
                    {t("vault.neededForKey")}{" "}
                    <Link
                      to="/settings/providers?id=vault"
                      className="font-medium text-[var(--color-accent-text)] underline underline-offset-2"
                    >
                      {t("vault.open")}
                    </Link>
                  </>
                ) : saved.key_set ? (
                  t("custom.keyStored")
                ) : undefined
              }
            >
              {(props) => (
                <Input
                  {...props}
                  type="password"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  disabled={!vault.unlocked}
                  placeholder={saved.key_set ? "••••••••" : ""}
                  autoComplete="off"
                />
              )}
            </Field>
          </div>
          <SaveBar
            dirty={draft.dirty || !!key.trim()}
            onSave={onSave}
            onDiscard={() => {
              draft.clear();
              setKey("");
            }}
            extra={
              saved.key_set &&
              vault.unlocked && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={removeKey}
                  disabled={removal.busy}
                >
                  {t("cloud.removeKey")}
                </Button>
              )
            }
          />
          {removal.error && (
            <p role="alert" className="text-xs text-[var(--color-danger)]">
              {removal.error}
            </p>
          )}
        </div>
      </Group>
      <Group>
        <div className="space-y-3">
          <UseBackend
            active={active}
            target={activeFor("custom")}
            disabledReason={
              saved.base_url && saved.model ? null : t("custom.saveFirst")
            }
          >
            <Button
              size="sm"
              variant="secondary"
              onClick={test}
              disabled={testing || !url || !model}
            >
              {testing && <Spinner size={13} className="text-current!" />}
              {testing ? t("test.running") : t("test.action")}
            </Button>
          </UseBackend>
          <div aria-live="polite" className="empty:-mt-3">
            {result && <ProbeOutcome result={result} />}
          </div>
        </div>
      </Group>
    </div>
  );
}
