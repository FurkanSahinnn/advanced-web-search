import { expect, it } from "vitest";
import { sourceWith } from "../test/fixtures";
import { flaggedSources, integrityCoverage } from "./integrity";
import type { IntegrityStatus, ScoreBreakdown } from "./types";

const notice = (status: IntegrityStatus | null, checked = true) => ({
  status,
  notice_url: null,
  checked,
});

it("lists only cited sources with a notice, retractions first", () => {
  const sources = [
    sourceWith({ id: 1, integrity: notice("corrected") }),
    sourceWith({ id: 2, integrity: notice("retracted") }),
    sourceWith({ id: 3, integrity: notice("retracted") }),
    sourceWith({ id: 4, integrity: notice(null) }),
    sourceWith({ id: 5 }),
  ];
  expect(
    flaggedSources(sources, new Set([1, 2, 4, 5])).map((s) => s.id),
  ).toEqual([2, 1]);
});

it("counts papers that were not looked up, and leaves out web pages and dropped papers", () => {
  expect(integrityCoverage([sourceWith({ id: 1 })])).toBeNull();
  expect(
    integrityCoverage([
      sourceWith({ id: 1, integrity: notice(null) }),
      sourceWith({ id: 2, integrity: notice(null, false) }),
      sourceWith({ id: 3, integrity: null }),
      sourceWith({ id: 4, kind: "web", integrity: notice(null, false) }),
      sourceWith({
        id: 5,
        score: { kept: false } as ScoreBreakdown,
        integrity: notice(null, false),
      }),
    ]),
  ).toEqual({ papers: 3, unchecked: 2 });
});
