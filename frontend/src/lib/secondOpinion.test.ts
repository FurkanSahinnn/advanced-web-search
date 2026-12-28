import { describe, expect, it } from "vitest";
import { cliWith, event, settingsWith } from "../test/fixtures";
import { modelGroups, modelVendor } from "./models";
import {
  compareVerdicts,
  firstVerdict,
  isSameVendor,
  opinionFromEvents,
  reviewedClaims,
  reviewerGroups,
  storedOpinion,
  suggestReviewer,
  writerModels,
} from "./secondOpinion";
import type { CitationVerdict, ClaimOut, ReportOut } from "./types";

const t = (key: string) => key;

const claim = (
  id: number,
  supports: CitationVerdict[],
  reviews: ClaimOut["reviews"] = [],
): ClaimOut => ({
  id,
  subtopic_id: null,
  text: `Claim ${id}`,
  status: "supported",
  citations: supports.map((support, i) => ({
    id: i,
    source_id: i,
    stance: "supporting",
    supporting_quote: null,
    verified: true,
    dead_link: false,
    support,
  })),
  reviews,
});

describe("modelVendor", () => {
  const opencode = cliWith({
    id: "opencode",
    models: [
      {
        id: "openai/gpt-6",
        label: "",
        efforts: [],
        default_effort: null,
        is_default: true,
      },
    ],
  });
  it.each([
    ["cli/claude/default", "Anthropic"],
    ["cli/claude/opus#high", "Anthropic"],
    ["cli/codex/default", "OpenAI"],
    ["cli/opencode/anthropic/claude-sonnet-5-6", "Anthropic"],
    ["cli/opencode/default", "OpenAI"],
    ["openrouter/google/gemini-3.8-flash", "Google"],
    ["groq/openai/gpt-oss-120b", "OpenAI"],
    ["ollama_chat/qwen3:8b", "Alibaba"],
    ["ollama_chat/llama4:8b", "Meta"],
    ["ollama_chat/something", null],
    ["custom/my-model", null],
  ])("%s is made by %s", (id, vendor) =>
    expect(modelVendor(id, [opencode])).toBe(vendor),
  );
});

describe("choosing a reviewer", () => {
  const suggest = (
    clis: Parameters<typeof cliWith>[0][],
    settings = settingsWith(),
  ) => {
    const list = clis.map(cliWith);
    const groups = reviewerGroups(
      modelGroups(settings, list, t),
      list,
      settings,
    );
    return suggestReviewer(groups, writerModels(settings), list);
  };

  it("prefers a company that did not write the report", () => {
    expect(suggest([{ id: "claude" }, { id: "codex" }])).toBe(
      "cli/codex/default",
    );
  });

  it("offers only what can answer now", () => {
    expect(
      suggest([{ id: "claude" }, { id: "codex", state: "limit_reached" }]),
    ).toBe("cli/claude/default");
    expect(suggest([{ id: "codex", state: "signed_out" }])).toBeNull();
  });

  it("falls back to a cloud provider before a local model", () => {
    const settings = settingsWith({
      providers: [
        {
          name: "gemini",
          kind: "cloud",
          available: true,
          requires_key: true,
          note: null,
        },
      ],
      cloud_defaults: { gemini: "gemini/gemini-3.8-flash" },
    });
    settings.llm.ollama_available = true;
    settings.llm.ollama_models = ["qwen3:8b"];
    expect(suggest([{ id: "claude" }], settings)).toBe(
      "gemini/gemini-3.8-flash",
    );
  });

  it("goes by the model a run was started with", () => {
    const config = {
      active_llm: { kind: "cli", provider: "codex", model: null, effort: null },
    };
    const writers = writerModels(settingsWith(), config);
    expect(writers).toEqual(["cli/codex/default"]);
    expect(isSameVendor("cli/codex/gpt-6", writers, null)).toBe(true);
    expect(isSameVendor("cli/claude/opus", writers, null)).toBe(false);
    // An unknown maker is not claimed to be the same one.
    expect(isSameVendor("custom/x", ["custom/y"], null)).toBe(false);
  });
});

describe("comparing verdicts", () => {
  it("takes the best citation as the first verdict", () => {
    expect(firstVerdict(claim(1, ["unsupported", "partial"]))).toBe("partial");
    expect(firstVerdict(claim(1, []))).toBeNull();
  });

  it.each([
    ["supported", "partial", "agree"],
    ["unsupported", "unsupported", "agree"],
    ["supported", "unsupported", "split"],
    ["unsupported", "partial", "split"],
    ["supported", "unverifiable", "undecided"],
    ["unverifiable", "unsupported", "undecided"],
    [null, "supported", "undecided"],
    ["supported", null, "unchecked"],
  ] as const)("%s and %s: %s", (first, second, result) =>
    expect(compareVerdicts(first, second)).toBe(result),
  );
});

describe("opinionFromEvents", () => {
  const started = event("second_opinion_started", 1, { model: "m", total: 2 });
  const review = (seq: number, claim_id: number, verdict: string) =>
    event("claim_review", seq, {
      claim_id,
      model: "m",
      verdict,
      rationale: "r",
    });

  it("counts the claims as they come in", () => {
    expect(opinionFromEvents([event("run_started", 1)])).toBeNull();
    const running = opinionFromEvents([started, review(2, 7, "supported")])!;
    expect(running).toMatchObject({ status: "running", checked: 1, total: 2 });
    expect(running.reviews.get(7)).toMatchObject({ verdict: "supported" });
  });

  it("ends with the totals of the backend", () => {
    const done = event("second_opinion_finished", 3, {
      model: "m",
      checked: 2,
      agreed: 1,
      disagreed: 1,
      error: null,
    });
    expect(opinionFromEvents([started, done])).toMatchObject({
      status: "done",
      checked: 2,
      agreed: 1,
      disagreed: 1,
    });
    const failed = event("second_opinion_finished", 3, { error: "limit" });
    expect(
      opinionFromEvents([started, review(2, 7, "supported"), failed]),
    ).toMatchObject({ status: "error", error: "limit", checked: 1 });
  });

  it("starts over when another model is asked", () => {
    const again = event("second_opinion_started", 4, { model: "n", total: 2 });
    const state = opinionFromEvents([
      started,
      review(2, 7, "supported"),
      again,
    ])!;
    expect(state).toMatchObject({ model: "n", checked: 0 });
    expect(state.reviews.size).toBe(0);
  });
});

it("shows disagreements first, from the stored reviews of that model", () => {
  const by = (model: string, verdict: CitationVerdict) => ({
    model,
    verdict,
    rationale: null,
  });
  const claims = [
    claim(1, ["supported"], [by("m", "supported")]),
    claim(2, ["supported"], [by("old", "supported"), by("m", "unsupported")]),
    claim(3, ["supported"]),
    claim(4, ["supported"], [by("m", "unverifiable")]),
  ];
  const report = {
    second_opinion: {
      model: "m",
      status: "done",
      checked: 3,
      agreed: 1,
      disagreed: 1,
      error: null,
    },
  } as ReportOut;
  const opinion = storedOpinion(report, claims)!;
  expect(
    reviewedClaims(claims, opinion).map((r) => [r.claim.id, r.agreement]),
  ).toEqual([
    [2, "split"],
    [4, "undecided"],
    [1, "agree"],
    [3, "unchecked"],
  ]);
  expect(
    storedOpinion({ second_opinion: null } as ReportOut, claims),
  ).toBeNull();
});
