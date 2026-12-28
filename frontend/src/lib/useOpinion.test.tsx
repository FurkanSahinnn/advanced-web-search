import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { FakeEventSource } from "../test/event-source";
import { event } from "../test/fixtures";
import type { ClaimOut, ReportOut, ResearchEvent, SecondOpinion } from "./types";
import { useOpinion } from "./useOpinion";

const report = (over: Partial<SecondOpinion> | null) =>
  ({
    second_opinion: over && {
      model: "m",
      status: "running",
      checked: 0,
      agreed: 0,
      disagreed: 0,
      error: null,
      ...over,
    },
  }) as ReportOut;

const claims: ClaimOut[] = [];
const started = (seq: number) =>
  event("second_opinion_started", seq, { model: "m", total: 2 });
const review = (seq: number, claim_id: number) =>
  event("claim_review", seq, { claim_id, model: "m", verdict: "supported" });

const refresh = vi.fn(() => Promise.resolve());
const mount = (props: {
  finished: boolean;
  events: ResearchEvent[];
  report: ReportOut | null;
}) =>
  renderHook((p) => useOpinion({ runId: 1, claims, refresh, ...p }), {
    initialProps: props,
  });

beforeEach(() => {
  vi.useFakeTimers();
  FakeEventSource.install();
  refresh.mockClear();
});

it("reads a check that is part of the run from the run's own events", () => {
  const { result } = mount({
    finished: false,
    events: [started(5), review(6, 1)],
    report: null,
  });
  expect(result.current).toMatchObject({ status: "running", checked: 1 });
  expect(FakeEventSource.all).toHaveLength(0);
});

it("follows a check on a finished run until the stored result says it is over", async () => {
  const events = [event("run_finished", 9)];
  const { result, rerender } = mount({
    finished: true,
    events,
    report: report({}),
  });
  // Its events take the place of the one that ended the run.
  FakeEventSource.last.send(started(9), review(10, 1));
  expect(result.current).toMatchObject({ status: "running", checked: 1, total: 2 });

  // Cut off half-way: it asks for the stored state and goes on where it was.
  FakeEventSource.last.fail();
  expect(refresh).toHaveBeenCalledTimes(1);
  await act(() => vi.advanceTimersByTimeAsync(2100));
  expect(FakeEventSource.all).toHaveLength(2);
  expect(FakeEventSource.last.after).toBe("10");
  FakeEventSource.last.send(review(10, 1), review(11, 2));
  expect(result.current?.checked).toBe(2);

  rerender({
    finished: true,
    events,
    report: report({ status: "done", checked: 2, agreed: 2 }),
  });
  expect(result.current).toMatchObject({ status: "done", agreed: 2 });
  expect(FakeEventSource.last.closed).toBe(true);
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(FakeEventSource.all).toHaveLength(2);
});

it("does not show an earlier result while a new check is starting", () => {
  const { result } = mount({
    finished: true,
    events: [
      started(5),
      event("second_opinion_finished", 6, { checked: 2, agreed: 2, disagreed: 0 }),
      event("run_finished", 7),
    ],
    report: report({ model: "n" }),
  });
  expect(result.current).toMatchObject({ model: "n", status: "running" });
});

it("knows nothing on a backend without second opinions", () => {
  const { result } = mount({ finished: true, events: [], report: report(null) });
  expect(result.current).toBeNull();
});
