import type { T } from "./i18n";
import type {
  ActiveLLM,
  CliId,
  CliModelInfo,
  CliProviderStatus,
  ModelMap,
  RunOut,
  SettingsOut,
} from "./types";

export const CLI_IDS: readonly CliId[] = ["claude", "codex", "opencode"];

const CLI_LABEL: Record<CliId, string> = {
  claude: "Claude Code",
  codex: "Codex",
  opencode: "OpenCode",
};

export const CLOUD_LABEL: Record<string, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  gemini: "Google Gemini",
  groq: "Groq",
  deepseek: "DeepSeek",
  openrouter: "OpenRouter",
};

export const ROLES: readonly (keyof ModelMap)[] = [
  "planner",
  "moderator",
  "synthesizer",
  "verifier",
  "repo_planner",
  "repo_explainer",
];

export function isCliId(s: string | null | undefined): s is CliId {
  return CLI_IDS.includes(s as CliId);
}

export function cliLabel(id: string): string {
  return isCliId(id) ? CLI_LABEL[id] : id;
}

/** The CLI an event or an error names ("claude", "cli/claude/…", "Claude Code"). */
export function cliFromProvider(provider?: string | null): CliId | null {
  const name = (provider ?? "").toLowerCase().replace(/^cli[/:]/, "");
  return (
    CLI_IDS.find(
      (id) =>
        name === id ||
        name.startsWith(`${id}/`) ||
        name === CLI_LABEL[id].toLowerCase(),
    ) ?? null
  );
}

export function providerLabel(provider: string): string {
  const cli = cliFromProvider(provider);
  if (cli) return CLI_LABEL[cli];
  if (provider === "ollama" || provider === "ollama_chat") return "Ollama";
  return CLOUD_LABEL[provider] ?? provider;
}

// ----- "cli/<cli>/<model>[#<effort>]" -----

export interface CliModelId {
  cli: CliId;
  model: string | null; // null = the CLI's own default
  effort: string | null;
}

export function parseCliModel(id: string): CliModelId | null {
  const m = /^cli\/([^/]+)\/([^#]+)(?:#(.+))?$/.exec(id.trim());
  if (!m || !isCliId(m[1])) return null;
  return {
    cli: m[1],
    model: m[2] === "default" ? null : m[2],
    effort: m[3] ?? null,
  };
}

export function formatCliModel({ cli, model, effort }: CliModelId): string {
  return `cli/${cli}/${model || "default"}${effort ? `#${effort}` : ""}`;
}

/** The reported entry for a chosen model; null model = the CLI's default. */
export function findCliModel(
  status: CliProviderStatus | undefined,
  model: string | null,
): CliModelInfo | undefined {
  return status?.models.find((m) => (model ? m.id === model : m.is_default));
}

export function effortLabel(effort: string, t: T): string {
  const key = `effort.${effort}`;
  const label = t(key);
  return label === key ? effort : label;
}

/** Human-readable name of any model id: "Claude Code · Opus (high effort)". */
export function describeModel(
  id: string,
  clis: CliProviderStatus[] | null,
  t: T,
): string {
  const cli = parseCliModel(id);
  if (cli) {
    const status = clis?.find((c) => c.id === cli.cli);
    const model =
      findCliModel(status, cli.model)?.label ||
      cli.model ||
      t("model.cliDefault");
    const effort = cli.effort
      ? ` (${t("model.effortSuffix", { effort: effortLabel(cli.effort, t) })})`
      : "";
    return `${CLI_LABEL[cli.cli]} · ${model}${effort}`;
  }
  const [prefix, ...rest] = id.split("/");
  if (rest.length === 0) return id;
  if (prefix === "custom")
    return `${t("providers.customShort")} · ${rest.join("/")}`;
  if (prefix === "ollama_chat" || CLOUD_LABEL[prefix])
    return `${providerLabel(prefix)} · ${rest.join("/")}`;
  return id;
}

/** i18n key of the reason a model cannot be used right now; null = fine. */
export function modelProblem(
  id: string,
  settings: SettingsOut,
  clis: CliProviderStatus[] | null,
): string | null {
  const cli = parseCliModel(id);
  if (cli) {
    const state = clis?.find((c) => c.id === cli.cli)?.state;
    return !state || state === "ready" || state === "checking"
      ? null
      : `cli.state.${state}`;
  }
  const [prefix, ...rest] = id.split("/");
  if (prefix === "custom")
    return settings.custom_endpoint.base_url ? null : "providers.notConfigured";
  if (prefix === "ollama_chat") {
    if (!settings.llm.ollama_available) return "providers.ollamaDown";
    return settings.llm.ollama_models.includes(rest.join("/"))
      ? null
      : "providers.modelMissing";
  }
  const cloud = settings.providers.find(
    (p) => p.kind === "cloud" && p.name === prefix,
  );
  return cloud && !cloud.available ? "providers.noKey" : null;
}

// ----- Every model that can be named without typing -----

export interface ModelOption {
  value: string; // full model id
  label: string;
}

export interface ModelGroup {
  kind: Exclude<ActiveLLM["kind"], "auto">;
  provider: string; // CLI id, cloud provider, "ollama" or "custom"
  label: string;
  options: ModelOption[];
}

/** The models of every provider that is set up, in the order they are offered. */
export function modelGroups(
  settings: SettingsOut,
  clis: CliProviderStatus[] | null,
  t: T,
): ModelGroup[] {
  const groups: ModelGroup[] = (clis ?? [])
    .filter((c) => c.state === "ready" || c.state === "limit_reached")
    .map((c) => ({
      kind: "cli",
      provider: c.id,
      label: cliLabel(c.id),
      options: [
        {
          value: formatCliModel({ cli: c.id, model: null, effort: null }),
          label: t("model.cliDefaultOption"),
        },
        ...c.models.map((m) => ({
          value: formatCliModel({ cli: c.id, model: m.id, effort: null }),
          label: m.label || m.id,
        })),
      ],
    }));
  if (settings.llm.ollama_models.length > 0)
    groups.push({
      kind: "ollama",
      provider: "ollama",
      label: "Ollama",
      options: settings.llm.ollama_models.map((m) => ({
        value: `ollama_chat/${m}`,
        label: m,
      })),
    });
  const { base_url, model } = settings.custom_endpoint;
  if (base_url && model)
    groups.push({
      kind: "custom",
      provider: "custom",
      label: t("providers.custom"),
      options: [{ value: `custom/${model}`, label: model }],
    });
  for (const p of settings.providers) {
    const id = settings.cloud_defaults[p.name];
    if (p.kind === "cloud" && p.available && id)
      groups.push({
        kind: "cloud",
        provider: p.name,
        label: providerLabel(p.name),
        options: [{ value: id, label: id.slice(p.name.length + 1) }],
      });
  }
  return groups;
}

// The first match counts: a distilled model is named after its teacher first.
const VENDORS: [RegExp, string][] = [
  [/claude|anthropic/, "Anthropic"],
  [/gpt|openai|codex|\/o\d/, "OpenAI"],
  [/gemini|gemma/, "Google"],
  [/deepseek/, "DeepSeek"],
  [/llama/, "Meta"],
  [/qwen/, "Alibaba"],
  [/mistral|mixtral|devstral/, "Mistral AI"],
  [/grok/, "xAI"],
  [/kimi/, "Moonshot AI"],
  [/glm/, "Z.ai"],
];

/** The company that trained a model, or null when the name does not tell. */
export function modelVendor(
  id: string,
  clis: CliProviderStatus[] | null = null,
): string | null {
  const cli = parseCliModel(id);
  const name =
    cli?.cli === "opencode"
      ? (cli.model ??
        findCliModel(
          clis?.find((c) => c.id === "opencode"),
          null,
        )?.id ??
        "")
      : id.replace(/^ollama_chat\//, "");
  return VENDORS.find(([re]) => re.test(name.toLowerCase()))?.[1] ?? null;
}

// ----- Which backend research uses -----

export interface BackendOption {
  value: string; // "auto" | "ollama" | "custom" | "cloud:<name>" | "cli:<id>"
  label: string;
  active: ActiveLLM;
}

export function backendValue({ kind, provider }: ActiveLLM): string {
  return provider && (kind === "cloud" || kind === "cli")
    ? `${kind}:${provider}`
    : kind;
}

export function activeFor(
  kind: ActiveLLM["kind"],
  provider: string | null = null,
  model: string | null = null,
  effort: string | null = null,
): ActiveLLM {
  return { kind, provider, model, effort };
}

/** Every backend that would work if it were picked now. */
export function usableBackends(
  settings: SettingsOut,
  clis: CliProviderStatus[] | null,
  t: T,
): BackendOption[] {
  const out: BackendOption[] = [];
  for (const c of clis ?? [])
    if (c.state === "ready")
      out.push({
        value: `cli:${c.id}`,
        label: cliLabel(c.id),
        active: activeFor("cli", c.id),
      });
  if (settings.llm.ollama_available)
    out.push({
      value: "ollama",
      label: "Ollama",
      active: activeFor("ollama"),
    });
  if (settings.custom_endpoint.base_url && settings.custom_endpoint.model)
    out.push({
      value: "custom",
      label: t("providers.custom"),
      active: activeFor("custom"),
    });
  for (const p of settings.providers)
    if (p.kind === "cloud" && p.available)
      out.push({
        value: `cloud:${p.name}`,
        label: providerLabel(p.name),
        active: activeFor("cloud", p.name),
      });
  return out;
}

/** The CLI research runs on by default, or that a run was given, if any. */
export function activeCliStatus(
  settings: SettingsOut | null,
  clis: CliProviderStatus[] | null,
  config?: RunOut["config"],
): CliProviderStatus | undefined {
  const own = config?.active_llm as ActiveLLM | null | undefined;
  const { kind, provider } = own ?? settings?.active_llm ?? {};
  return kind === "cli" ? clis?.find((c) => c.id === provider) : undefined;
}
