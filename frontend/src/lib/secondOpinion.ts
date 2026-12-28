// A second model's verdicts on the claims of a report. Pure functions.
import { modelVendor, type ModelGroup } from "./models";
import type {
  ActiveLLM,
  CitationVerdict,
  ClaimOut,
  ClaimReview,
  CliProviderStatus,
  ReportOut,
  ResearchEvent,
  RunOut,
  SecondOpinion,
  SettingsOut,
} from "./types";

// ----- Which model to ask -----

/** The models whose work gets checked: the writer's first, then the verifier's. */
export function writerModels(
  settings: SettingsOut,
  config?: RunOut["config"],
): string[] {
  const own = config?.active_llm as ActiveLLM | null | undefined;
  if (own?.provider && (own.kind === "cli" || own.kind === "cloud"))
    return [
      own.kind === "cli"
        ? `cli/${own.provider}/${own.model ?? "default"}`
        : (own.model ?? settings.cloud_defaults[own.provider] ?? own.provider),
    ];
  const { synthesizer, verifier } = settings.llm.effective_models;
  return [synthesizer, verifier].filter((m): m is string => !!m);
}

// A small local model is the weakest judge.
const KIND_ORDER: ModelGroup["kind"][] = ["cli", "cloud", "custom", "ollama"];

/** Providers that can answer right now. */
export function reviewerGroups(
  groups: ModelGroup[],
  clis: CliProviderStatus[] | null,
  settings: SettingsOut,
): ModelGroup[] {
  return groups
    .filter((g) =>
      g.kind === "cli"
        ? clis?.find((c) => c.id === g.provider)?.state === "ready"
        : g.kind !== "ollama" || settings.llm.ollama_available,
    )
    .sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind));
}

/** The model to suggest: one from a company that did not write the report. */
export function suggestReviewer(
  groups: ModelGroup[],
  writers: string[],
  clis: CliProviderStatus[] | null,
): string | null {
  const vendors = writers.map((m) => modelVendor(m, clis));
  const options = groups.flatMap((g) => g.options.map((o) => o.value));
  const from = (avoid: (string | null)[]) =>
    options.find((id) => {
      const vendor = modelVendor(id, clis);
      return vendor !== null && !avoid.includes(vendor);
    });
  return from(vendors) ?? from(vendors.slice(0, 1)) ?? options[0] ?? null;
}

export function isSameVendor(
  model: string,
  writers: string[],
  clis: CliProviderStatus[] | null,
): boolean {
  const vendor = modelVendor(model, clis);
  return (
    vendor !== null && writers.some((w) => modelVendor(w, clis) === vendor)
  );
}

// ----- What it said -----

const BEST_FIRST: CitationVerdict[] = [
  "supported",
  "partial",
  "unsupported",
  "unverifiable",
];

/** The first check's verdict on a claim: that of its best citation. */
export function firstVerdict(claim: ClaimOut): CitationVerdict | null {
  return (
    BEST_FIRST.find((v) => claim.citations.some((c) => c.support === v)) ?? null
  );
}

export type Agreement = "split" | "agree" | "undecided" | "unchecked";

/** Supported and partly supported are the same side. */
export function compareVerdicts(
  first: CitationVerdict | null,
  second: CitationVerdict | null | undefined,
): Agreement {
  if (!second) return "unchecked";
  if (!first || first === "unverifiable" || second === "unverifiable")
    return "undecided";
  return (first === "unsupported") === (second === "unsupported")
    ? "agree"
    : "split";
}

export interface ReviewedClaim {
  claim: ClaimOut;
  first: CitationVerdict | null;
  review: ClaimReview | null;
  agreement: Agreement;
}

const ORDER: Agreement[] = ["split", "undecided", "agree", "unchecked"];

/** The claims with both verdicts, disagreements first. */
export function reviewedClaims(
  claims: ClaimOut[],
  opinion: OpinionState,
): ReviewedClaim[] {
  return claims
    .map((claim) => {
      const review = opinion.reviews.get(claim.id) ?? null;
      const first = firstVerdict(claim);
      return {
        claim,
        first,
        review,
        agreement: compareVerdicts(first, review?.verdict),
      };
    })
    .sort((a, b) => ORDER.indexOf(a.agreement) - ORDER.indexOf(b.agreement));
}

export interface OpinionState extends SecondOpinion {
  /** How many claims will be checked; null = not known. */
  total: number | null;
  reviews: Map<number, ClaimReview>; // by claim id
}

/** The opinion stored with a run. */
export function storedOpinion(
  report: ReportOut | null | undefined,
  claims: ClaimOut[],
): OpinionState | null {
  const opinion = report?.second_opinion;
  if (!opinion) return null;
  const reviews = new Map<number, ClaimReview>();
  for (const claim of claims)
    for (const review of claim.reviews ?? [])
      if (review.model === opinion.model) reviews.set(claim.id, review);
  return { ...opinion, total: null, reviews };
}

/** The latest opinion in a run's events; null when there is none. */
export function opinionFromEvents(
  events: ResearchEvent[],
): OpinionState | null {
  let state = null as OpinionState | null;
  for (const { type, data } of events) {
    if (type === "second_opinion_started")
      state = {
        model: data.model,
        status: "running",
        checked: 0,
        agreed: 0,
        disagreed: 0,
        error: null,
        total: data.total ?? null,
        reviews: new Map(),
      };
    else if (type === "claim_review" && state) {
      state.reviews.set(data.claim_id, {
        model: data.model,
        verdict: data.verdict,
        rationale: data.rationale ?? null,
      });
      state.checked = state.reviews.size;
    } else if (type === "second_opinion_finished" && state)
      state = {
        ...state,
        status: data.error ? "error" : "done",
        checked: data.checked ?? state.checked,
        agreed: data.agreed ?? 0,
        disagreed: data.disagreed ?? 0,
        error: data.error ?? null,
      };
  }
  return state;
}
