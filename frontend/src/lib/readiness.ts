import type { T } from "./i18n";
import { activeCliStatus, cliLabel } from "./models";
import { useSettings } from "./settings-store";
import type { CliProviderStatus } from "./types";

export interface ModelReadiness {
  /** Settings have arrived; until then nothing should be claimed. */
  known: boolean;
  usable: boolean;
  /** The chosen CLI, when that is what stands in the way. */
  brokenCli: CliProviderStatus | null;
  /** CLIs that work right now. */
  readyClis: CliProviderStatus[];
  /** One sentence on why no model can run. */
  reason: (t: T) => string;
}

/** Whether research could run a model right now, and if not, why. */
export function useModelReadiness(): ModelReadiness {
  const { settings, clis } = useSettings();
  const active = activeCliStatus(settings, clis);
  const brokenCli =
    active &&
    ["not_installed", "signed_out", "error", "unreachable"].includes(
      active.state,
    )
      ? active
      : null;
  const mode = settings?.llm.mode;
  const note = settings?.llm.note;
  return {
    known: settings !== null,
    usable: settings !== null && mode !== "none" && !brokenCli,
    brokenCli,
    readyClis: (clis ?? []).filter((c) => c.state === "ready"),
    reason: (t) =>
      brokenCli
        ? t("setup.reason.cli", {
            name: cliLabel(brokenCli.id),
            state: t(`cli.state.${brokenCli.state}`),
          })
        : note
          ? t(`setup.reason.${note}`)
          : t("setup.reason.none"),
  };
}
