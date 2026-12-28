import { describe, expect, it, vi } from "vitest";
import { api, ApiError, cleanRepoFilters, formatErrorBody } from "./api";
import { errorText } from "./errors";
import { t as translate, type T } from "./i18n";

const t: T = (key, params) => translate(key, "en", params);

describe("formatErrorBody", () => {
  it.each([
    [{ detail: "run not found" }, "run not found"],
    [
      {
        detail: [
          { loc: ["body", "keep_threshold"], msg: "Input should be at most 1" },
          { loc: ["body", "path"], msg: "Value error, no such file" },
        ],
      },
      "keep_threshold: Input should be at most 1; path: no such file",
    ],
    [{ detail: [{ loc: ["body"], msg: "Field required" }] }, "Field required"],
    [{ message: "nope" }, "nope"],
    [{ error: "broken" }, "broken"],
    ["  plain  ", "plain"],
    [{ detail: [] }, null],
    [{}, null],
    [null, null],
    ["", null],
  ])("%j -> %j", (body, text) => {
    expect(formatErrorBody(body)).toBe(text);
  });
});

function answer(body: BodyInit | null, init: ResponseInit = {}) {
  const fetchMock = vi.fn(async () => new Response(body, init));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("requests", () => {
  it("sends JSON and returns the parsed body", async () => {
    const fetchMock = answer('{"ok":true}');
    await expect(api.vaultUnlock("pw")).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/settings/vault/unlock",
      expect.objectContaining({
        method: "POST",
        body: '{"master_password":"pw"}',
        headers: expect.objectContaining({ "Content-Type": "application/json" }),
      }),
    );
  });

  it("accepts an empty body", async () => {
    answer(null, { status: 204 });
    await expect(api.cancel(1)).resolves.toBeUndefined();
  });

  it("rejects with the status and a readable message", async () => {
    answer('{"detail":"This run is not paused."}', { status: 409 });
    const error = await api.resume(1).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      message: "This run is not paused.",
    });
    expect(errorText(error, t)).toBe("This run is not paused.");
  });

  it("falls back to the status line for an HTML error page", async () => {
    answer("<html>", { status: 502, statusText: "Bad Gateway" });
    await expect(api.getSettings()).rejects.toThrow("502 Bad Gateway");
  });
});

describe("errorText", () => {
  it("explains an unreachable server in the UI language", () => {
    const failed = new TypeError("Failed to fetch");
    expect(errorText(failed, t)).toBe(t("common.networkError"));
  });
  it("never shows an empty message", () => {
    expect(errorText(new ApiError(500, ""), t)).toBe(t("common.error"));
    expect(errorText(undefined, t)).toBe(t("common.error"));
  });
});

it("cleanRepoFilters drops what is empty and keeps explicit false", () => {
  expect(
    cleanRepoFilters({ language: " ", min_stars: 0, topics: [], hide_forks: false }),
  ).toEqual({ hide_forks: false });
});
