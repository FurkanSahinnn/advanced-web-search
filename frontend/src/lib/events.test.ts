import { describe, expect, it } from "vitest";
import { event } from "../test/fixtures";
import { llmErrorTitle } from "./errors";
import { eventText, knownMessage, localMessage, nodeLabel } from "./events";
import { t as translate, type T } from "./i18n";
import type { LLMWarningKind } from "./types";

const tr: T = (key, params) => translate(key, "tr", params);
const en: T = (key, params) => translate(key, "en", params);

describe("backend messages in the UI language", () => {
  it.each([
    ["The model did not respond in time.", "Yanıt zamanında gelmedi"],
    ["The usage limit of Claude Code was reached.", "Kullanım limitine ulaşıldı"],
    ["Retrieving sources (round 2)", "Kaynaklar toplanıyor (2. tur)"],
    ["reranked 40 candidates -> keep top 8", "40 adaydan en uygun 8 tanesi seçildi"],
    [
      'search: "coffee and sleep" -> querying 5 providers (EN)',
      "“coffee and sleep” 5 kaynakta aranıyor",
    ],
    ["loading the embedding model (12 s, 40%)", "Yerel model yükleniyor (12 sn)"],
  ])("%s", (raw, text) => {
    expect(knownMessage(raw, tr)).toBe(text);
  });

  it("keeps what it does not know", () => {
    const raw = "No output for 120 s; retried.";
    expect(knownMessage(raw, tr)).toBeNull();
    expect(localMessage(raw, tr)).toBe(raw);
  });
});

it("never shows a raw key for something newer than this interface", () => {
  expect(llmErrorTitle("brand_new" as LLMWarningKind, tr)).toBe("Yanıt alınamadı");
  expect(nodeLabel("fact_checker", tr)).toBe("fact checker");
  for (const kind of ["budget", "embeddings", "reranker"] as const)
    expect(llmErrorTitle(kind, tr)).not.toMatch(/llmError|Yanıt alınamadı/);
});

describe("eventText", () => {
  it("names a step by its node, whatever the backend wrote", () => {
    const ev = event("node_started", 1, {}, { node: "planner", message: "Decomposing the research question" });
    expect(eventText(ev, tr)).toBe("Soru alt sorulara ayrılıyor");
    expect(eventText(ev, en)).toBe("Breaking the question into sub-questions");
  });
  it("shows the message of a step it does not know", () => {
    const ev = event("node_started", 1, {}, { node: "new_step", message: "Doing it" });
    expect(eventText(ev, tr)).toBe("Doing it");
  });
  it("leaves technical log lines alone", () => {
    const ev = event("log", 1, {}, { message: "GET https://example.org" });
    expect(eventText(ev, tr)).toBe("GET https://example.org");
  });
  it("words every kind of event it is given", () => {
    for (const ev of [
      event("run_started"),
      event("status", 1, { status: "queued" }),
      event("source_found", 1, { source: { title: null } }),
      event("source_scored", 1, { source_id: 1, kept: true }),
      event("citation_verified", 1, { source_id: 1, verified: false }),
      event("run_paused", 1, { reason: "auth" }),
      event("llm_warning", 1, { kind: "server" }),
      event("claim_review", 1, { claim_id: 1, verdict: "partial" }),
      event("second_opinion_finished", 1, { checked: 3 }),
      event("error"),
    ]) {
      expect(eventText(ev, tr), ev.type).toBeTruthy();
      expect(eventText(ev, tr), ev.type).not.toMatch(/^[a-z]+\.[a-z]/);
      expect(eventText(ev, tr), ev.type).not.toMatch(/undefined|\{/);
    }
  });
});
