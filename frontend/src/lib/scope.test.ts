import { describe, expect, it } from "vitest";
import { t as translate, type T } from "./i18n";
import {
  NO_SCOPE,
  parseDomain,
  runScope,
  scopeParts,
  scopeProblem,
} from "./scope";

const en: T = (key, params) => translate(key, "en", params);
const tr: T = (key, params) => translate(key, "tr", params);

describe("parseDomain", () => {
  it.each([
    ["example.com", "example.com"],
    [" https://www.Example.com/page?q=1#x ", "example.com"],
    ["http://example.com:8080", "example.com"],
    ["*.nih.gov", "nih.gov"],
    [".gov", "gov"],
    ["edu", "edu"],
    ["müze.com.tr", "xn--mze-hoa.com.tr"],
  ])("reads %s as %s", (raw, domain) => expect(parseDomain(raw)).toBe(domain));

  it.each([
    "",
    "wikipedia",
    "not a domain",
    "a..b.com",
    "ex ample.com",
    "-",
    "@me",
  ])("refuses %j", (raw) => expect(parseDomain(raw)).toBeNull());
});

describe("scopeProblem", () => {
  it("finds a reversed range and a site in both lists", () => {
    expect(scopeProblem(NO_SCOPE)).toBeNull();
    expect(
      scopeProblem({ ...NO_SCOPE, since: "2024-02-01", until: "2024-01-01" }),
    ).toBe("scope.badRange");
    expect(
      scopeProblem({ ...NO_SCOPE, since: "2024-01-01", until: "2024-01-01" }),
    ).toBeNull();
    expect(
      scopeProblem({
        ...NO_SCOPE,
        include_domains: ["a.com"],
        exclude_domains: ["a.com"],
      }),
    ).toBe("scope.bothLists");
  });
});

describe("scopeParts", () => {
  it("names every restriction", () => {
    expect(scopeParts(NO_SCOPE, "en", en)).toEqual([]);
    expect(
      scopeParts(
        {
          kinds: ["academic"],
          include_domains: ["nih.gov", "who.int"],
          exclude_domains: ["example.com"],
          since: "2020-01-01",
          until: null,
        },
        "en",
        en,
      ),
    ).toEqual([
      "Academic sources only",
      "Only nih.gov, who.int",
      "Without example.com",
      "Since Jan 1, 2020",
    ]);
  });

  it("does not shift a date by the time zone", () => {
    expect(
      scopeParts({ ...NO_SCOPE, until: "2024-05-01" }, "tr", tr)[0],
    ).toContain("1 May 2024");
  });
});

it("a run without a scope has no restrictions", () => {
  expect(runScope(null)).toEqual(NO_SCOPE);
  expect(runScope({ scope: null })).toEqual(NO_SCOPE);
  expect(runScope({ scope: { since: "2024-01-01" } })).toEqual({
    ...NO_SCOPE,
    since: "2024-01-01",
  });
});
