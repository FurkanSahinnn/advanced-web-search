import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { useLang } from "../../lib/i18n";
import { activeFor } from "../../lib/models";
import { useDraft, useSettings } from "../../lib/settings-store";
import type { SettingsOut } from "../../lib/types";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { CopyCommand } from "../ui/copy-command";
import { CheckboxRow, Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { cn } from "../../lib/cn";
import { ProviderHeader } from "./ProviderHeader";
import { Group, SaveBar } from "./shared";
import { StateDot } from "./StateDot";
import { UseBackend } from "./UseBackend";

export function OllamaDetail({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  const { save, reload } = useSettings();
  const [checking, setChecking] = useState(false);
  const { llm, hardware } = settings;
  const active = settings.active_llm.kind === "ollama";
  const draft = useDraft("ollama", {
    use_local_llm: settings.use_local_llm,
    ollama_base_url: settings.ollama_base_url,
    local_model: settings.local_model ?? "",
  });
  const { use_local_llm, ollama_base_url, local_model } = draft.value;

  const onSave = async () => {
    const sent = draft.changes;
    await save({
      ...sent,
      ...("ollama_base_url" in sent && {
        ollama_base_url: sent.ollama_base_url?.trim() || null,
      }),
      ...("local_model" in sent && { local_model: sent.local_model || null }),
    });
    draft.clear(sent);
  };

  const check = async () => {
    setChecking(true);
    await reload();
    setChecking(false);
  };

  return (
    <div className="space-y-4">
      <ProviderHeader
        name="Ollama"
        description={t("ollama.description")}
        active={active}
      />
      <Group>
        <div className="flex items-start gap-3">
          <StateDot
            tone={llm.ollama_available ? "good" : "off"}
            className="mt-1.5"
          />
          <div className="min-w-0 flex-1" aria-live="polite">
            <p className="text-sm font-medium text-[var(--color-fg)]">
              {!settings.use_local_llm
                ? t("ollama.off")
                : llm.ollama_available
                  ? t("ollama.connected", { n: llm.ollama_models.length })
                  : t("providers.ollamaDown")}
            </p>
            {settings.use_local_llm && !llm.ollama_available && (
              <p className="mt-0.5 text-xs leading-relaxed text-[var(--color-muted)]">
                {t("ollama.downHint")}
              </p>
            )}
          </div>
          <Button
            size="sm"
            variant="secondary"
            onClick={check}
            disabled={checking}
          >
            <RefreshCw
              size={13}
              className={cn(checking && "animate-spin")}
              aria-hidden
            />
            {t("cli.checkAgain")}
          </Button>
        </div>
        {settings.use_local_llm && !llm.ollama_available && (
          <CopyCommand
            className="mt-3"
            command={`ollama pull ${hardware.recommended_local_model.replace(/^ollama(_chat)?\//, "")}`}
          />
        )}
        <div className="mt-4 border-t border-[var(--color-border)] pt-4">
          <UseBackend
            active={active}
            target={activeFor("ollama")}
            disabledReason={
              llm.ollama_available ? null : t("ollama.connectFirst")
            }
          />
        </div>
      </Group>

      <Group title={t("providers.connection")}>
        <div className="space-y-4">
          <CheckboxRow
            label={t("ollama.enable")}
            hint={t("ollama.enableHint")}
            checked={use_local_llm}
            onChange={(v) => draft.set({ use_local_llm: v })}
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("ollama.url")}>
              {(props) => (
                <Input
                  {...props}
                  value={ollama_base_url}
                  onChange={(e) =>
                    draft.set({ ollama_base_url: e.target.value })
                  }
                  placeholder="http://localhost:11434"
                  spellCheck={false}
                />
              )}
            </Field>
            <Field label={t("model.label")}>
              {(props) => (
                <Select
                  {...props}
                  value={local_model}
                  onChange={(e) => draft.set({ local_model: e.target.value })}
                >
                  <option value="">{t("ollama.autoModel")}</option>
                  {llm.ollama_models.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                  {/* keep a saved model selectable while Ollama is down */}
                  {local_model && !llm.ollama_models.includes(local_model) && (
                    <option value={local_model}>{local_model}</option>
                  )}
                </Select>
              )}
            </Field>
          </div>
          <SaveBar
            dirty={draft.dirty}
            onSave={onSave}
            onDiscard={draft.clear}
          />
        </div>
      </Group>

      <Group
        title={t("ollama.fits")}
        description={t("ollama.hardware", {
          ram: hardware.total_ram_gb,
          free: hardware.available_ram_gb,
          cpu: hardware.cpu_count,
        })}
      >
        <ul className="divide-y divide-[var(--color-border)]">
          {hardware.options.map((o) => (
            <li
              key={o.model}
              className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0"
            >
              <div className="min-w-0">
                <p className="truncate text-[13px] text-[var(--color-fg)]">
                  {o.label}
                  {o.model === hardware.recommended_local_model && (
                    <span className="ml-2 text-xs text-[var(--color-accent-text)]">
                      {t("ollama.recommended")}
                    </span>
                  )}
                </p>
                <p className="truncate font-mono text-[11px] text-[var(--color-muted)]">
                  {o.model} · ≥{o.min_ram_gb} GB
                </p>
              </div>
              <Badge variant={o.fits ? "good" : "default"}>
                {o.fits ? t("settings.fits") : t("settings.tooBig")}
              </Badge>
            </li>
          ))}
        </ul>
      </Group>
    </div>
  );
}
