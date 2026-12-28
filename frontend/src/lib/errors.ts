import { ApiError } from "./api";
import { tOr, type T } from "./i18n";
import type { LLMWarningKind, ProbeResult } from "./types";

/** Message for a failed request, in the UI language where we know the cause. */
export function errorText(e: unknown, t: T): string {
  if (e instanceof ApiError) return e.message || t("common.error");
  // fetch() rejects with a TypeError when the server cannot be reached.
  if (e instanceof TypeError) return t("common.networkError");
  return e instanceof Error && e.message ? e.message : t("common.error");
}

export function llmErrorTitle(kind: LLMWarningKind | null | undefined, t: T) {
  return tOr(t, `llmError.${kind ?? "unknown"}`, t("llmError.unknown"));
}

/** A thrown request error in the shape of a failed Test result. */
export function failedProbe(e: unknown, t: T): ProbeResult {
  return { ok: false, latency_ms: 0, sample: "", error: errorText(e, t) };
}
