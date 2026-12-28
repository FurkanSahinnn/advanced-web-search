// Where and when a run looks for sources. Pure functions.
import { formatDate } from "./format";
import type { Lang, T } from "./i18n";
import type { ResearchScope, RunOut } from "./types";

export const NO_SCOPE: ResearchScope = {
  kinds: [],
  include_domains: [],
  exclude_domains: [],
  since: null,
  until: null,
};

// The backend's rule (models/schemas.py).
const DOMAIN =
  /^(?=.{1,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$/;
// Whole endings that make sense on their own; "wikipedia" is a slip.
const ENDING = /^(?:edu|gov|mil|int|org|com|net|[a-z]{2})$/;

/** "https://www.Example.com/page" -> "example.com"; null when it is no domain. */
export function parseDomain(raw: string): string | null {
  let host = raw
    .trim()
    .toLowerCase()
    .replace(/^[a-z][a-z0-9+.-]*:\/\//, "")
    .replace(/[/?#].*$/, "")
    .replace(/:\d*$/, "")
    .replace(/^\*\./, "")
    .replace(/^www\./, "")
    .replace(/^\.+|\.+$/g, "");
  // Names such as "müze.com.tr" travel in their ASCII form.
  if (/[^\x20-\x7e]/.test(host)) {
    try {
      host = new URL(`http://${host}`).hostname;
    } catch {
      return null;
    }
  }
  return DOMAIN.test(host) || ENDING.test(host) ? host : null;
}

/** i18n key of what is wrong with the scope; null = fine. */
export function scopeProblem(scope: ResearchScope): string | null {
  const { since, until, include_domains, exclude_domains } = scope;
  if (since && until && since > until) return "scope.badRange";
  if (include_domains.some((d) => exclude_domains.includes(d)))
    return "scope.bothLists";
  return null;
}

/** The restrictions in words, one per entry; empty = none. */
export function scopeParts(scope: ResearchScope, lang: Lang, t: T): string[] {
  const { kinds, include_domains, exclude_domains, since, until } = scope;
  const [from, to] = [since, until].map((d) => d && formatDate(d, lang));
  return [
    kinds.length === 1 && t(`scope.only.${kinds[0]}`),
    include_domains.length > 0 &&
      t("scope.onlyOn", { list: include_domains.join(", ") }),
    exclude_domains.length > 0 &&
      t("scope.notOn", { list: exclude_domains.join(", ") }),
    from && to
      ? t("scope.between", { from, to })
      : from
        ? t("scope.sinceDate", { from })
        : to && t("scope.untilDate", { to }),
  ].filter((part): part is string => !!part);
}

/** The scope a run was started with; older runs have none. */
export function runScope(config: RunOut["config"]): ResearchScope {
  return { ...NO_SCOPE, ...(config?.scope as Partial<ResearchScope> | null) };
}
