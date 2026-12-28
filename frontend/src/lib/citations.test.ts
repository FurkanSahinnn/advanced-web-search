import { describe, expect, it } from "vitest";
import {
  citedNumbers,
  citedSources,
  parseMarker,
  remarkCitations,
  splitCitations,
} from "./citations";

describe("parseMarker", () => {
  it.each([
    ["1", [1]],
    [" 2 , 3 ", [2, 3]],
    ["1;4", [1, 4]],
    ["3-5", [3, 4, 5]],
    ["3–5, 5, 1", [3, 4, 5, 1]],
  ])("reads [%s]", (inner, numbers) => expect(parseMarker(inner)).toEqual(numbers));

  it.each(["", "a", "0", "5-3", "1-99", "2023", "1,,2", "1-"])("refuses [%s]", (inner) =>
    expect(parseMarker(inner)).toBeNull(),
  );
});

describe("splitCitations", () => {
  it("joins neighbouring markers and keeps the rest as text", () => {
    expect(splitCitations("A [1][2, 1]. B")).toEqual([
      { type: "text", value: "A " },
      { type: "cite", numbers: [1, 2], raw: "[1][2, 1]" },
      { type: "text", value: ". B" },
    ]);
    expect(splitCitations("In [2023], a[i]")).toEqual([
      { type: "text", value: "In [2023], a[i]" },
    ]);
  });

  it("leaves unknown numbers out, and a marker of only unknown ones as text", () => {
    const known = (n: number) => n < 3;
    expect(splitCitations("x [1, 9]", known)[1]).toMatchObject({ numbers: [1] });
    expect(splitCitations("x [9]", known)).toEqual([{ type: "text", value: "x [9]" }]);
  });
});

describe("citedNumbers", () => {
  it("does not count code and math, closed or still streaming in", () => {
    const text = [
      "Cited [1].",
      "`a[2]` and $x[3]$",
      "```",
      "b[4]",
      "```",
      "Then [5-6] and `open[7]",
    ].join("\n");
    expect([...citedNumbers(text)]).toEqual([1, 5, 6]);
    expect([...citedNumbers("[1]\n```\nc[2]")]).toEqual([1]);
  });

  it("is not thrown off by prices", () => {
    expect([...citedNumbers("From $5 [1] to $10 [2]")]).toEqual([1, 2]);
  });
});

it("maps sources to the numbers that cite them", () => {
  const ids: Record<number, number> = { 1: 10, 2: 20, 3: 10 };
  expect([...citedSources(["b [3]", null, "a [1][2][8]"], (n) => ids[n])]).toEqual([
    [10, [1, 3]],
    [20, [2]],
  ]);
});

describe("remarkCitations", () => {
  const text = (value: string) => ({ type: "text", value });
  const run = (children: object[], isKnown?: (n: number) => boolean) => {
    const tree = { type: "root", children };
    remarkCitations({ isKnown })(tree);
    return tree.children;
  };
  const cite = (numbers: string) => ({
    type: "citation",
    children: [],
    data: { hName: "cite-ref", hProperties: { numbers } },
  });

  it("replaces markers at any depth, but not in links or code", () => {
    expect(
      run([
        { type: "emphasis", children: [text("a [1]")] },
        { type: "link", children: [text("b [2]")] },
        { type: "inlineCode", value: "c [3]" },
      ]),
    ).toEqual([
      { type: "emphasis", children: [text("a "), cite("1")] },
      { type: "link", children: [text("b [2]")] },
      { type: "inlineCode", value: "c [3]" },
    ]);
  });

  it("takes back a marker that Markdown read as a link reference", () => {
    const reference = {
      type: "linkReference",
      referenceType: "shortcut",
      identifier: "1",
      children: [text("1")],
    };
    expect(run([reference])).toEqual([cite("1")]);
    expect(run([reference], () => false)).toEqual([reference]);
  });
});
