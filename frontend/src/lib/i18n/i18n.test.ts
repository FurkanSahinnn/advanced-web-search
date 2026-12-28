import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { dicts, t, useLang } from ".";

describe("dictionaries", () => {
  it("have the same keys in both languages", () => {
    expect(Object.keys(dicts.en).sort()).toEqual(Object.keys(dicts.tr).sort());
  });
  it("have no empty text", () => {
    for (const lang of ["tr", "en"] as const)
      for (const [key, text] of Object.entries(dicts[lang]))
        expect(text.trim(), `${lang} ${key}`).not.toBe("");
  });
  it("do not define a key in two areas", async () => {
    const files = import.meta.glob<Record<string, { tr?: object }>>("./*.ts", {
      eager: true,
    });
    const keys = Object.entries(files)
      .filter(([file]) => !/index|messages|test/.test(file))
      .flatMap(([, m]) => Object.values(m).flatMap((a) => Object.keys(a.tr!)));
    expect(new Set(keys).size).toBe(keys.length);
    expect(keys).toHaveLength(Object.keys(dicts.tr).length);
  });
});

describe("t", () => {
  it("fills in parameters and leaves unknown ones visible", () => {
    expect(t("limits.left", "en", { percent: "19%" })).toContain("19%");
    expect(t("limits.left", "en", { other: 1 })).toContain("{percent}");
  });
  it("returns the key when there is no text", () => {
    expect(t("no.such.key", "en")).toBe("no.such.key");
  });
});

describe("useLang", () => {
  it("follows the browser until a language is chosen", () => {
    const browser = vi.spyOn(navigator, "language", "get");
    browser.mockReturnValue("tr-TR");
    expect(renderHook(() => useLang()).result.current.lang).toBe("tr");
    browser.mockReturnValue("de-DE");
    expect(renderHook(() => useLang()).result.current.lang).toBe("en");
    localStorage.setItem("aws.lang", "tr");
    expect(renderHook(() => useLang()).result.current.lang).toBe("tr");
  });

  it("switches every component, the document and the stored choice", () => {
    localStorage.setItem("aws.lang", "en");
    const a = renderHook(() => useLang());
    const b = renderHook(() => useLang());
    act(() => a.result.current.setLang("tr"));
    expect(b.result.current.lang).toBe("tr");
    expect(b.result.current.t("nav.settings")).toBe("Ayarlar");
    expect(document.documentElement.lang).toBe("tr");
    expect(localStorage.getItem("aws.lang")).toBe("tr");
  });
});
