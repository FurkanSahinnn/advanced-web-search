import { describe, expect, it } from "vitest";
import { cliWith, settingsWith } from "../test/fixtures";
import { t as translate, type T } from "./i18n";
import {
  backendValue,
  cliFromProvider,
  describeModel,
  formatCliModel,
  modelProblem,
  parseCliModel,
  providerLabel,
  usableBackends,
} from "./models";

const t: T = (key, params) => translate(key, "en", params);

describe("CLI model ids", () => {
  it.each([
    ["cli/claude/opus#high", { cli: "claude", model: "opus", effort: "high" }],
    ["cli/codex/default", { cli: "codex", model: null, effort: null }],
    [
      "cli/opencode/anthropic/claude-x#max",
      { cli: "opencode", model: "anthropic/claude-x", effort: "max" },
    ],
  ])("%s survives a round trip", (id, parsed) => {
    expect(parseCliModel(id)).toEqual(parsed);
    expect(formatCliModel(parseCliModel(id)!)).toBe(id);
  });

  it.each(["openai/gpt-6", "cli/unknown/x", "cli/claude", "cli/claude/", ""])(
    "%j is not one",
    (id) => expect(parseCliModel(id)).toBeNull(),
  );
});

describe("describeModel", () => {
  const clis = [
    cliWith({
      id: "claude",
      models: [
        {
          id: "opus",
          label: "Opus 5.6",
          efforts: ["high"],
          default_effort: null,
          is_default: true,
        },
      ],
    }),
  ];
  it.each([
    ["cli/claude/opus#high", "Claude Code · Opus 5.6 (High effort)"],
    ["cli/claude/default", "Claude Code · Opus 5.6"],
    ["cli/codex/gpt-6", "Codex · gpt-6"],
    ["groq/openai/gpt-oss", "Groq · openai/gpt-oss"],
    ["ollama_chat/qwen3:8b", "Ollama · qwen3:8b"],
    ["something/else", "something/else"],
  ])("%s", (id, label) => expect(describeModel(id, clis, t)).toBe(label));
});

it("recognises a CLI however an event names it", () => {
  for (const name of ["claude", "cli/claude", "cli/claude/opus#high", "Claude Code"])
    expect(cliFromProvider(name)).toBe("claude");
  expect(cliFromProvider("anthropic")).toBeNull();
  expect(cliFromProvider(null)).toBeNull();
  expect(providerLabel("cli/codex")).toBe("Codex");
});

describe("what can be used", () => {
  const settings = settingsWith({
    providers: [
      { name: "openai", kind: "cloud", available: true, requires_key: true, note: null },
      { name: "groq", kind: "cloud", available: false, requires_key: true, note: null },
    ],
    custom_endpoint: { base_url: "http://x/v1", model: null, key_set: false },
  });
  const clis = [
    cliWith({ id: "claude" }),
    cliWith({ id: "codex", state: "signed_out" }),
    cliWith({ id: "opencode", state: "limit_reached" }),
  ];

  it("lists only backends that would work now", () => {
    expect(usableBackends(settings, clis, t).map((o) => o.value)).toEqual([
      "cli:claude",
      "cloud:openai",
    ]);
  });

  it("names the reason a model cannot be used", () => {
    expect(modelProblem("cli/claude/opus", settings, clis)).toBeNull();
    expect(modelProblem("cli/codex/x", settings, clis)).toBe("cli.state.signed_out");
    expect(modelProblem("groq/x", settings, clis)).toBe("providers.noKey");
    expect(modelProblem("ollama_chat/x", settings, clis)).toBe("providers.ollamaDown");
  });

  it("identifies the active backend", () => {
    expect(backendValue(settings.active_llm)).toBe("cli:claude");
    expect(
      backendValue({ kind: "auto", provider: null, model: null, effort: null }),
    ).toBe("auto");
  });
});
