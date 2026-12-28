import { llmErrorTitle } from "./errors";
import { tOr, type T } from "./i18n";
import type { LLMWarningKind, ResearchEvent } from "./types";

// The backend writes its event messages in English. What a person should be
// able to read is translated here; technical log lines stay as they are.
type Rule = [pattern: RegExp, key: string, ...names: string[]];

const MESSAGES: Rule[] = [
  // Provider failures without anything specific to say
  [/^Authentication failed\. Check the API key or sign in again\.$/, "llmError.auth"],
  [/^The usage limit(?: of .+)? was reached\.$/, "llmError.rate_limit"],
  [/^The model did not respond in time\.$/, "llmError.timeout"],
  [/^The tool or model is not installed\.$/, "llmError.not_installed"],
  [/^The model provider could not be reached\.$/, "llmError.unavailable"],
  [/^The provider rejected the request\.$/, "llmError.bad_request"],
  [/^The provider had an internal error\.$/, "llmError.server"],
  [/^The model call failed\.$/, "llmError.unknown"],
  // Consequences the warning's title already states
  [/^The limit of \d+ model calls for this run is nearly used up\./, "llmError.budget"],
  [/^The embedding model could not be loaded\./, "llmError.embeddings"],
  [/^The reranker model could not be loaded\./, "llmError.reranker"],
  [/^Within the limits set for this run .+ were found\./, "llmError.scope"],
  // Second opinion
  [/^The second opinion was stopped before it was finished\.$/, "opinion.stopped"],
  [/^No model of another vendor is available/, "opinion.noOther"],
  [/^A second opinion on this report is already being prepared\.$/, "opinion.already"],
  [/^This report has no cited claims to check\.$/, "opinion.noClaims"],
  // Progress
  [/^Retrieving sources \(round (\d+)\)$/, "event.retrieving", "round"],
  [/^Searching GitHub \((\d+) queries\)$/, "event.searchingGithub", "n"],
  [/^Fetching READMEs \+ metadata \((\d+) repos\)$/, "event.fetchingRepos", "n"],
  [/^Writing (\d+) repo cards$/, "event.writingCards", "n"],
  [/^Ranking (\d+) repos$/, "event.rankingRepos", "n"],
  [/^Plan ready$/, "event.planReady"],
  [/^Auto-approved$/, "event.autoApproved"],
  [/^Awaiting human approval$/, "event.awaitingApproval"],
  [/^Run complete$/, "event.runComplete"],
  [/^Search complete$/, "event.searchComplete"],
  [/^GitHub rate limit reached\b/, "event.githubLimit"],
  // Log lines worth reading
  [/^loading the .+ \((\d+) s/, "event.loadingModel", "seconds"],
  [/^search: "(.+)" -> querying (\d+) providers/, "event.searching", "query", "n"],
  [/^reranked (\d+) candidates -> keep top (\d+)$/, "event.reranked", "n", "kept"],
  [/^ranking (\d+) sources/, "event.ranking", "n"],
  [/^reranker unavailable/, "event.rerankerMissing"],
  [/^snowball: expanding citations from (\d+) seed sources$/, "event.snowballStart", "n"],
  [/^snowball: (\d+) citation sources added$/, "event.snowballDone", "n"],
  [/^synthesizing report\.\.\.$/, "event.writingReport"],
  [/^self-refine: critiquing/, "event.refining"],
  [/research-round cap reached/, "event.roundCap"],
  [/sub-questions sufficiently covered/, "event.allCovered"],
  [/^second look at (\d+) unsupported citation/, "event.secondLook", "n"],
  [/^grounding: (\d+)\/(\d+) claims/, "event.grounding", "n", "total"],
];

/** The message in the UI language, or null when it is not one we know. */
export function knownMessage(message: string, t: T): string | null {
  const text = message.trim();
  for (const [pattern, key, ...names] of MESSAGES) {
    const m = pattern.exec(text);
    if (m)
      return t(key, Object.fromEntries(names.map((name, i) => [name, m[i + 1]])));
  }
  return null;
}

/** The message in the UI language where possible, otherwise as it came. */
export function localMessage(message: string, t: T): string {
  return knownMessage(message, t) ?? message;
}

/** The name of a step; a step newer than this interface keeps its own name. */
export function nodeLabel(node: string, t: T): string {
  return tOr(t, `node.${node}`, node.replace(/_/g, " "));
}

/** One line for a trace event, in the UI language where the event is known. */
export function eventText(ev: ResearchEvent, t: T): string {
  const raw =
    ev.message || (typeof ev.data?.message === "string" ? ev.data.message : "");
  const known = raw ? knownMessage(raw, t) : null;
  if (known) return known;

  const data = ev.data ?? {};
  switch (ev.type) {
    case "node_started":
      return tOr(t, `event.start.${ev.node}`, raw || t("event.started"));
    case "node_finished":
      return raw || t("event.done");
    case "run_started":
      return t("event.runStarted");
    case "status":
      return tOr(t, `status.${data.status}`, raw);
    case "plan":
    case "subtopic":
      return raw || data.subtopic?.question || t("event.planReady");
    case "awaiting_approval":
      return t("event.awaitingApproval");
    case "source_found":
      return data.source
        ? `+ ${data.source.provider ?? "?"}: ${data.source.title ?? t("event.untitled")}`
        : raw;
    case "source_scored":
      return t(data.kept ? "event.scoredKept" : "event.scoredDropped", {
        id: data.source_id ?? "?",
      });
    case "claim":
      return data.claim?.text || raw || t("event.claim");
    case "citation_verified":
      return t(
        data.verified
          ? "event.linkOk"
          : data.dead_link
            ? "event.linkDead"
            : "event.linkUnknown",
        { id: data.source_id ?? "?" },
      );
    case "report":
      return t("event.reportReady");
    case "report_reset":
      return t("event.reportReset");
    case "run_paused":
      return tOr(
        t,
        `pause.title.${data.reason ?? "interrupted"}`,
        t("status.paused"),
      );
    case "llm_warning":
      return llmErrorTitle(data.kind as LLMWarningKind | undefined, t);
    case "run_finished":
      return data.status === "error"
        ? t("run.error")
        : data.status === "cancelled"
          ? t("status.cancelled")
          : t("event.runComplete");
    case "second_opinion_started":
      return t("event.opinionStarted", { n: data.total ?? "?" });
    case "claim_review":
      return t("event.opinionClaim", {
        id: data.claim_id ?? "?",
        verdict: t(`verify.${data.verdict ?? "unverifiable"}`),
      });
    case "second_opinion_finished":
      return data.error
        ? t("event.opinionFailed")
        : t("event.opinionDone", { n: data.checked ?? 0 });
    case "error":
      return raw || t("common.error");
    default:
      return raw;
  }
}
