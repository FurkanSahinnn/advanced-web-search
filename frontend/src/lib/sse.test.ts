import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource } from "../test/event-source";
import { event, sourceWith } from "../test/fixtures";
import { useRepoStream, useRunStream } from "./sse";

beforeEach(() => {
  vi.useFakeTimers();
  FakeEventSource.install();
});

const follow = (id: number | null = 1) =>
  renderHook(({ runId }) => useRunStream(runId), {
    initialProps: { runId: id },
  });
const token = (seq: number, text: string) => event("token", seq, { text });
const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms));

describe("connection", () => {
  it("replays the log, skips what it already has and drops broken frames", () => {
    const { result } = follow();
    const es = FakeEventSource.last;
    expect(es.url).toBe("/api/runs/1/stream");
    es.send(event("run_started", 1), token(2, "Hello "), token(3, "world"));
    act(() => es.onmessage?.({ data: "{broken" }));
    es.send(token(2, "Hello "), token(3, "world"), token(4, "!"));
    expect(result.current.tokens).toBe("Hello world!");
    expect(result.current.connection).toBe("open");
    expect(result.current.status).toBe("running");
  });

  it("reconnects from the last event it has, more slowly each time", () => {
    const { result } = follow();
    FakeEventSource.last.send(event("run_started", 1), token(2, "a"));
    FakeEventSource.last.fail();
    expect(result.current.connection).toBe("reconnecting");
    expect(result.current.tokens).toBe("a");
    wait(1300);
    expect(FakeEventSource.all).toHaveLength(2);
    expect(FakeEventSource.last.after).toBe("2");
    FakeEventSource.last.fail();
    wait(1300);
    expect(FakeEventSource.all).toHaveLength(2);
    wait(1300);
    expect(FakeEventSource.all).toHaveLength(3);
    FakeEventSource.last.send(token(3, "b"));
    expect(result.current.tokens).toBe("ab");
    expect(result.current.connection).toBe("open");
  });

  it("retries at once when the computer comes back online", () => {
    follow();
    FakeEventSource.last.fail();
    act(() => void window.dispatchEvent(new Event("online")));
    expect(FakeEventSource.all).toHaveLength(2);
  });

  it.each(["finished", "error", "cancelled", "paused", "awaiting_approval"])(
    "does not reconnect to a run that is %s",
    (status) => {
      const { result } = follow();
      FakeEventSource.last.send(
        status === "paused"
          ? event("run_paused", 1, { reason: "auth", message: "" })
          : status === "awaiting_approval"
            ? event("awaiting_approval", 1, { subtopics: [] })
            : status === "error"
              ? event("error", 1, { message: "boom" })
              : event("run_finished", 1, { status }),
      );
      expect(result.current.status).toBe(status);
      expect(result.current.connection).toBe("closed");
      wait(60_000);
      expect(FakeEventSource.all).toHaveLength(1);
      expect(FakeEventSource.last.closed).toBe(true);
    },
  );

  it("goes on after a resume without losing or repeating anything", () => {
    const { result } = follow();
    FakeEventSource.last.send(
      event("run_started", 1),
      event("source_found", 2, { source: sourceWith({ id: 5 }) }),
      event("run_paused", 3, {
        reason: "rate_limit",
        message: "limit",
        provider: "claude",
        resume_at: "2030-01-01T00:00:00Z",
      }),
    );
    expect(result.current.pause).toEqual({
      reason: "rate_limit",
      message: "limit",
      provider: "claude",
      resume_at: "2030-01-01T00:00:00Z",
    });
    act(() => result.current.reopen());
    expect(result.current.pause).toBeNull();
    expect(FakeEventSource.last.after).toBe("3");
    FakeEventSource.last.send(event("run_started", 4), token(5, "text"));
    expect(result.current.sources.size).toBe(1);
    expect(result.current.status).toBe("running");
    expect(result.current.tokens).toBe("text");
  });

  it("starts over for another run and closes when it is left", () => {
    const { result, rerender, unmount } = follow();
    FakeEventSource.last.send(token(1, "first"));
    rerender({ runId: 2 });
    expect(result.current.tokens).toBe("");
    expect(FakeEventSource.all[0].closed).toBe(true);
    expect(FakeEventSource.last.url).toBe("/api/runs/2/stream");
    rerender({ runId: null });
    expect(result.current.status).toBe("idle");
    rerender({ runId: 3 });
    unmount();
    expect(FakeEventSource.last.closed).toBe(true);
  });
});

it("a burst of events is one render, and old collections are not mutated", () => {
  let renders = 0;
  const { result } = renderHook(() => {
    renders++;
    return useRunStream(1);
  });
  FakeEventSource.last.send(event("run_started", 1));
  const before = renders;
  const oldSources = result.current.sources;
  FakeEventSource.last.send(
    ...Array.from({ length: 200 }, (_, i) =>
      event("source_found", i + 2, { source: sourceWith({ id: i }) }),
    ),
  );
  expect(result.current.sources.size).toBe(200);
  expect(oldSources.size).toBe(0);
  expect(renders - before).toBeLessThanOrEqual(2);
});

describe("report text", () => {
  const report = (language: string, ord: number, markdown: string) => ({
    report: { id: ord, run_id: 1, language, ord, markdown },
  });

  it("report_reset discards what was streamed so far", () => {
    const { result } = follow();
    FakeEventSource.last.send(
      token(1, "half a rep"),
      event("report_reset", 2, { language: "en" }),
      token(3, "again"),
    );
    expect(result.current.tokens).toBe("again");
  });

  it("only the main report replaces the streamed text", () => {
    const { result } = follow();
    FakeEventSource.last.send(
      token(1, "draft"),
      event("report", 2, report("tr", 1, "# TR")),
    );
    expect(result.current.tokens).toBe("draft");
    FakeEventSource.last.send(event("report", 3, report("en", 0, "# EN")));
    expect(result.current.report?.markdown).toBe("# EN");
    expect([...result.current.reports.keys()]).toEqual(["tr", "en"]);
    // A rewrite streams a new text, it does not append to the finished one.
    FakeEventSource.last.send(token(4, "# EN v2"));
    expect(result.current.tokens).toBe("# EN v2");
  });

  it("verification results reach every language", () => {
    const { result } = follow();
    FakeEventSource.last.send(
      event("report", 1, report("en", 0, "x")),
      event("report", 2, report("tr", 1, "y")),
      event("report_grounding", 3, { certainty: 0.8, grounding: { graded: 4 } }),
      event("report_quality", 4, { quality: { overall: 0.7 } }),
    );
    for (const lang of ["en", "tr"])
      expect(result.current.reports.get(lang)).toMatchObject({
        certainty: 0.8,
        grounding: { graded: 4 },
        quality: { overall: 0.7 },
      });
    expect(result.current.report?.certainty).toBe(0.8);
  });
});

it("collects warnings, scores and nested sub-questions", () => {
  const { result } = follow();
  const sub = (id: number, parent_id: number | null, ord: number) => ({
    subtopic: { id, parent_id, ord, question: `q${id}`, children: [] },
  });
  FakeEventSource.last.send(
    event("subtopic", 1, sub(2, 1, 0)),
    event("subtopic", 2, sub(1, null, 0)),
    event("source_found", 3, { source: sourceWith({ id: 9 }) }),
    event("source_scored", 4, { source_id: 9, kept: true, score: { match_score: 80 } }),
    event("llm_warning", 5, { kind: "timeout", message: "slow", provider: "codex" }),
  );
  expect(result.current.subtopics[0].children[0].question).toBe("q2");
  expect(result.current.sources.get(9)?.score).toMatchObject({
    match_score: 80,
    kept: true,
  });
  expect(result.current.warnings).toEqual([
    { kind: "timeout", message: "slow", provider: "codex" },
  ]);
});

it("follows a repository search to its end", () => {
  const { result } = renderHook(() => useRepoStream(4));
  FakeEventSource.last.send(
    event("run_started", 1),
    event("repo_found", 2, { repo: { full_name: "a/b" } }),
    event("repo_card", 3, { card: { full_name: "a/b", stars: 3 } }),
    event("repo_finished", 4, { status: "done" }),
  );
  expect(FakeEventSource.last.url).toBe("/api/repo/searches/4/stream");
  expect(result.current.cards.get("a/b")?.stars).toBe(3);
  expect(result.current.status).toBe("finished");
});
