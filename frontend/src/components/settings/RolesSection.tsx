import { useState } from "react";
import { AlertTriangle, ChevronRight } from "lucide-react";
import { useLang } from "../../lib/i18n";
import {
  activeCliStatus,
  cliLabel,
  describeModel,
  effortLabel,
  findCliModel,
  formatCliModel,
  modelProblem,
  parseCliModel,
  providerLabel,
  ROLES,
} from "../../lib/models";
import {
  useCliAutoRefresh,
  useDraft,
  useSettings,
} from "../../lib/settings-store";
import type {
  CliPresetName,
  CliProviderStatus,
  ModelMap,
  SettingsOut,
} from "../../lib/types";
import { ModelSwitcher } from "../ModelSwitcher";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { cn } from "../../lib/cn";
import { Group, SaveBar, SectionHeader } from "./shared";

const PRESETS: CliPresetName[] = ["balanced", "best", "economical"];
const OTHER = "__other__";

type Role = keyof ModelMap;

function presetMap(cli: CliProviderStatus, name: CliPresetName): ModelMap {
  return Object.fromEntries(
    ROLES.map((r) => [r, cli.presets?.[name]?.[r] ?? null]),
  ) as unknown as ModelMap;
}

const sameMap = (a: ModelMap, b: ModelMap) =>
  ROLES.every((r) => (a[r] ?? null) === (b[r] ?? null));

export function RolesSection({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  const { clis, save } = useSettings();
  useCliAutoRefresh();
  const draft = useDraft<ModelMap>("roles", settings.model_map);
  const map = draft.value;

  const withPresets = (clis ?? []).filter(
    (c) =>
      (c.state === "ready" || c.state === "limit_reached") &&
      PRESETS.some((p) => Object.keys(c.presets?.[p] ?? {}).length > 0),
  );
  const inherits = ROLES.every((r) => !map[r]);
  const match = withPresets
    .flatMap((cli) => PRESETS.map((name) => ({ cli, name })))
    .find(({ cli, name }) => !inherits && sameMap(map, presetMap(cli, name)));

  const [presetCli, setPresetCli] = useState<string | null>(null);
  const cli =
    withPresets.find((c) => c.id === presetCli) ??
    match?.cli ??
    withPresets.find((c) => c.id === activeCliStatus(settings, clis)?.id) ??
    withPresets[0];

  const [expanded, setExpanded] = useState(!inherits && !match);

  const onSave = async () => {
    const sent = draft.changes;
    await save({
      model_map: Object.fromEntries(
        Object.entries(sent).map(([r, v]) => [r, v?.trim() || null]),
      ),
    });
    draft.clear(sent);
  };

  return (
    <div>
      <SectionHeader
        title={t("settings.section.roles")}
        description={t("roles.intro")}
      />
      <div className="space-y-4">
        <Group title={t("roles.default")} description={t("roles.defaultHint")}>
          <ModelSwitcher className="w-fit max-w-full" />
        </Group>

        {cli && (
          <Group
            title={t("roles.presets")}
            description={t("roles.presetsHint")}
            aside={
              withPresets.length > 1 && (
                <Select
                  aria-label={t("roles.presetCli")}
                  value={cli.id}
                  onChange={(e) => setPresetCli(e.target.value)}
                  className="h-9! w-40! text-xs!"
                >
                  {withPresets.map((c) => (
                    <option key={c.id} value={c.id}>
                      {cliLabel(c.id)}
                    </option>
                  ))}
                </Select>
              )
            }
          >
            <fieldset>
              <legend className="sr-only">{t("roles.presets")}</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                <PresetCard
                  title={t("roles.preset.same")}
                  text={t("roles.preset.sameHint")}
                  checked={inherits}
                  onPick={() =>
                    draft.set(Object.fromEntries(ROLES.map((r) => [r, null])))
                  }
                />
                {PRESETS.map((name) => (
                  <PresetCard
                    key={name}
                    title={t(`roles.preset.${name}`)}
                    text={t(`roles.preset.${name}Hint`)}
                    checked={match?.cli === cli && match.name === name}
                    onPick={() => draft.set(presetMap(cli, name))}
                  />
                ))}
              </div>
            </fieldset>
          </Group>
        )}

        <Group>
          <button
            type="button"
            aria-expanded={expanded}
            onClick={() => setExpanded((e) => !e)}
            className="flex w-full items-center gap-2 rounded-md text-left text-sm font-semibold text-[var(--color-fg)]"
          >
            <ChevronRight
              size={14}
              aria-hidden
              className={cn(
                "text-[var(--color-muted)] transition-transform",
                expanded && "rotate-90",
              )}
            />
            {t("roles.customise")}
            <span className="ml-auto text-xs font-normal text-[var(--color-muted)]">
              {t("roles.overridden", {
                n: ROLES.filter((r) => map[r]).length,
                total: ROLES.length,
              })}
            </span>
          </button>
          {expanded && (
            <ul className="mt-4 divide-y divide-[var(--color-border)] border-t border-[var(--color-border)]">
              {ROLES.map((role) => (
                <RoleRow
                  key={role}
                  role={role}
                  value={map[role]}
                  settings={settings}
                  onChange={(v) => draft.set({ [role]: v })}
                />
              ))}
            </ul>
          )}
        </Group>

        <SaveBar dirty={draft.dirty} onSave={onSave} onDiscard={draft.clear} />
      </div>
    </div>
  );
}

function PresetCard({
  title,
  text,
  checked,
  onPick,
}: {
  title: string;
  text: string;
  checked: boolean;
  onPick: () => void;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-2.5 rounded-[var(--radius)] border px-3 py-2.5 transition-colors",
        checked
          ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)]"
          : "border-[var(--color-border)] bg-[var(--color-surface-2)] hover:border-[var(--color-border-strong)]",
      )}
    >
      <input
        type="radio"
        name="role-preset"
        checked={checked}
        onChange={onPick}
        className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent)]"
      />
      <span className="min-w-0">
        <span className="block text-[13px] font-medium text-[var(--color-fg)]">
          {title}
        </span>
        <span className="mt-0.5 block text-xs leading-relaxed text-[var(--color-muted)]">
          {text}
        </span>
      </span>
    </label>
  );
}

interface ModelOption {
  value: string;
  label: string;
}

/** Every model that can be named without typing, by provider. */
function optionGroups(
  settings: SettingsOut,
  clis: CliProviderStatus[] | null,
  defaultLabel: string,
  customLabel: string,
): { label: string; options: ModelOption[] }[] {
  const groups = (clis ?? [])
    .filter((c) => c.state === "ready" || c.state === "limit_reached")
    .map((c) => ({
      label: cliLabel(c.id),
      options: [
        {
          value: formatCliModel({ cli: c.id, model: null, effort: null }),
          label: defaultLabel,
        },
        ...c.models.map((m) => ({
          value: formatCliModel({ cli: c.id, model: m.id, effort: null }),
          label: m.label || m.id,
        })),
      ],
    }));
  if (settings.llm.ollama_models.length > 0)
    groups.push({
      label: "Ollama",
      options: settings.llm.ollama_models.map((m) => ({
        value: `ollama_chat/${m}`,
        label: m,
      })),
    });
  const { base_url, model } = settings.custom_endpoint;
  if (base_url && model)
    groups.push({
      label: customLabel,
      options: [{ value: `custom/${model}`, label: model }],
    });
  for (const p of settings.providers) {
    const id = settings.cloud_defaults[p.name];
    if (p.kind === "cloud" && p.available && id)
      groups.push({
        label: providerLabel(p.name),
        options: [{ value: id, label: id.slice(p.name.length + 1) }],
      });
  }
  return groups;
}

function RoleRow({
  role,
  value,
  settings,
  onChange,
}: {
  role: Role;
  value: string | null;
  settings: SettingsOut;
  onChange: (value: string | null) => void;
}) {
  const { t } = useLang();
  const { clis } = useSettings();
  const [typing, setTyping] = useState(false);
  const { default_model, mode } = settings.llm;
  const cli = value ? parseCliModel(value) : null;
  // The effort is a separate control; the model list is keyed without it.
  const base = cli ? formatCliModel({ ...cli, effort: null }) : value;
  const groups = optionGroups(
    settings,
    clis,
    t("model.cliDefaultOption"),
    t("providers.custom"),
  );
  const listed = groups.some((g) => g.options.some((o) => o.value === base));
  const efforts = cli
    ? (findCliModel(
        clis?.find((c) => c.id === cli.cli),
        cli.model,
      )?.efforts ?? [])
    : [];
  const problem = value ? modelProblem(value, settings, clis) : null;
  const name = t(`settings.role.${role}`);

  return (
    <li className="grid gap-x-6 gap-y-2 py-3.5 last:pb-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
      <div>
        <p className="text-[13px] font-medium text-[var(--color-fg)]">{name}</p>
        <p className="mt-0.5 text-xs leading-relaxed text-[var(--color-muted)]">
          {t(`roles.about.${role}`)}
        </p>
      </div>
      <div className="min-w-0 space-y-2">
        <div className="flex gap-2">
          <div className="min-w-0 flex-1">
            <Select
              aria-label={t("roles.modelFor", { role: name })}
              value={typing ? OTHER : (base ?? "")}
              onChange={(e) => {
                const v = e.target.value;
                setTyping(v === OTHER);
                if (v !== OTHER) onChange(v || null);
              }}
              className="text-[13px]!"
            >
              <option value="">
                {t("roles.inherit", {
                  model:
                    mode !== "none" && default_model
                      ? describeModel(default_model, clis, t)
                      : t("providers.notConfigured"),
                })}
              </option>
              {base && !listed && (
                <option value={base}>
                  {describeModel(efforts.length ? base : value!, clis, t)}
                </option>
              )}
              {groups.map((g) => (
                <optgroup key={g.label} label={g.label}>
                  {g.options.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </optgroup>
              ))}
              <option value={OTHER}>{t("model.otherId")}</option>
            </Select>
          </div>
          {cli && efforts.length > 0 && !typing && (
            <div className="w-32 shrink-0">
              <Select
                aria-label={t("roles.effortFor", { role: name })}
                value={cli.effort ?? ""}
                onChange={(e) =>
                  onChange(
                    formatCliModel({ ...cli, effort: e.target.value || null }),
                  )
                }
                className="text-[13px]!"
              >
                <option value="">{t("model.effortDefault")}</option>
                {efforts.map((e) => (
                  <option key={e} value={e}>
                    {effortLabel(e, t)}
                  </option>
                ))}
              </Select>
            </div>
          )}
        </div>
        {typing && (
          <Input
            aria-label={t("model.otherLabel")}
            placeholder="openrouter/anthropic/claude-sonnet-5.6"
            value={value ?? ""}
            autoFocus
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            className="font-mono text-xs!"
            onChange={(e) => onChange(e.target.value.trim() || null)}
          />
        )}
        {problem && (
          <p className="flex items-center gap-1.5 text-xs text-[var(--color-warn)]">
            <AlertTriangle size={13} className="shrink-0" aria-hidden />
            {t("roles.unavailable", { reason: t(problem) })}
          </p>
        )}
      </div>
    </li>
  );
}
