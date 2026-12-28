import { formatNumber } from "./format";
import type { Lang, T } from "./i18n";
import { useSettings } from "./settings-store";
import type { ActiveLLM, RunOut } from "./types";

/**
 * Whether a run's model calls go through a CLI subscription, where a dollar
 * amount would be meaningless. A run that recorded its own model wins over the
 * current settings.
 */
export function useUsesPlan(config?: RunOut["config"]): boolean {
  const { settings } = useSettings();
  const own = config?.active_llm as ActiveLLM | null | undefined;
  const kind = own?.kind ?? settings?.active_llm.kind;
  return kind === "cli";
}

/** "12,480 tokens · included in your plan · 14 calls" */
export function usageText(
  usage: { total_tokens?: number; cost_usd?: number; calls?: number },
  usesPlan: boolean,
  lang: Lang,
  t: T,
): string {
  const { total_tokens = 0, cost_usd = 0, calls = 0 } = usage;
  return [
    `${formatNumber(total_tokens, lang)} ${t("trace.chip.token")}`,
    // Roles can mix providers, so a real cost is shown even with a plan.
    cost_usd > 0 && `$${cost_usd.toFixed(4)}`,
    usesPlan && cost_usd <= 0 && t("usage.inPlan"),
    calls > 0 && `${calls} ${t("trace.cost.calls")}`,
  ]
    .filter(Boolean)
    .join(" · ");
}
