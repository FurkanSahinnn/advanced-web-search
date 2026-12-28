import { describe, expect, it } from "vitest";
import { sourceWith } from "../test/fixtures";
import { reconstructRepoTrace } from "./reconstructRepoTrace";
import { reconstructTrace } from "./reconstructTrace";
import type { ClaimOut, ScoreBreakdown, SubtopicOut } from "./types";

const subtopic = (id: number, children: SubtopicOut[] = []): SubtopicOut => ({
  id,
  parent_id: null,
  question: `q${id}`,
  perspective: null,
  rationale: null,
  depth: 0,
  ord: id,
  approved: true,
  status: "done",
  children,
});
const claim: ClaimOut = {
  id: 1,
  subtopic_id: 1,
  text: "c",
  status: "supported",
  citations: [
    { id: 1, source_id: 1, stance: "supporting", supporting_quote: null, verified: true, dead_link: false },
    { id: 2, source_id: 2, stance: "supporting", supporting_quote: null, verified: false, dead_link: true },
  ],
};
const full = {
  runId: 7,
  status: "done",
  subtopics: [subtopic(1, [subtopic(2)])],
  sources: [
    sourceWith({ id: 1, score: { kept: true } as ScoreBreakdown }),
    sourceWith({ id: 2 }),
  ],
  claims: [claim],
  hasReport: true,
};

describe("reconstructTrace", () => {
  it("rebuilds every step a finished run went through", () => {
    const events = reconstructTrace(full);
    expect(
      events.filter((e) => e.type === "node_finished").map((e) => e.node),
    ).toEqual([
      "planner",
      "moderator",
      "researcher",
      "ranker",
      "synthesizer",
      "verifier",
      "finalizer",
    ]);
    const count = (type: string) => events.filter((e) => e.type === type).length;
    expect(count("subtopic")).toBe(2);
    expect(count("source_found")).toBe(2);
    expect(count("source_scored")).toBe(1);
    expect(count("citation_verified")).toBe(1);
    expect(new Set(events.map((e) => e.seq)).size).toBe(events.length);
  });

  it("claims nothing for a new run", () => {
    expect(
      reconstructTrace({
        ...full,
        status: "created",
        subtopics: [],
        sources: [],
        claims: [],
        hasReport: false,
      }),
    ).toEqual([]);
  });

  it("keeps the error of a failed run and does not call it finished", () => {
    const events = reconstructTrace({ ...full, status: "error", error: "boom" });
    expect(events.at(-1)).toMatchObject({ type: "error", data: { message: "boom" } });
    expect(events.some((e) => e.node === "finalizer")).toBe(false);
  });
});

it("reconstructRepoTrace shows only the steps that left something behind", () => {
  const nodes = (o: { cardCount: number; hasComparison: boolean; status?: string }) =>
    reconstructRepoTrace({ searchId: 1, status: "done", ...o })
      .filter((e) => e.type === "node_started")
      .map((e) => e.node);
  expect(nodes({ cardCount: 0, hasComparison: false })).not.toContain("explainer");
  expect(nodes({ cardCount: 3, hasComparison: true })).toContain("comparator");
  expect(nodes({ cardCount: 3, hasComparison: true, status: "error" })).toEqual([]);
});
