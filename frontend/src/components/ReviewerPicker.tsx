import { useId } from "react";
import { Link } from "react-router-dom";
import { useLang } from "../lib/i18n";
import {
  cliLabel,
  modelGroups,
  modelVendor,
  parseCliModel,
  providerLabel,
  type ModelGroup,
} from "../lib/models";
import {
  isSameVendor,
  reviewerGroups,
  suggestReviewer,
  writerModels,
} from "../lib/secondOpinion";
import { useSettings } from "../lib/settings-store";
import type { CliProviderStatus, RunOut } from "../lib/types";
import type { T } from "../lib/i18n";
import { Notice } from "./ui/notice";
import { Select } from "./ui/select";

/** Models that could give a second opinion now, and the one to suggest. */
export function useReviewers(config?: RunOut["config"]) {
  const { t } = useLang();
  const { settings, clis } = useSettings();
  if (!settings) return { groups: [], writers: [], suggested: null };
  const groups = reviewerGroups(modelGroups(settings, clis, t), clis, settings);
  const writers = writerModels(settings, config);
  return { groups, writers, suggested: suggestReviewer(groups, writers, clis) };
}

/** Who will read the claims and whose limit or bill the check goes on. */
function destination(
  group: ModelGroup,
  model: string,
  clis: CliProviderStatus[] | null,
  t: T,
): string {
  switch (group.kind) {
    case "cli":
      return group.provider === "opencode"
        ? t("opinion.sends.opencode")
        : t("opinion.sends.cli", {
            name: cliLabel(group.provider),
            vendor: modelVendor(model, clis) ?? cliLabel(group.provider),
          });
    case "cloud":
      return t("opinion.sends.cloud", { name: providerLabel(group.provider) });
    default:
      return t(`opinion.sends.${group.kind}`);
  }
}

export function ReviewerPicker({
  value,
  onChange,
  config,
}: {
  value: string | null;
  onChange: (model: string) => void;
  config?: RunOut["config"];
}) {
  const { t } = useLang();
  const { clis } = useSettings();
  const id = useId();
  const { groups, writers } = useReviewers(config);
  const group = groups.find((g) => g.options.some((o) => o.value === value));

  if (groups.length === 0)
    return (
      <Notice tone="warn">
        {t("opinion.noModel")}{" "}
        <Link
          to="/settings/providers"
          className="font-medium text-[var(--color-accent-text)] underline underline-offset-2"
        >
          {t("opinion.openSettings")}
        </Link>
      </Notice>
    );

  return (
    <div className="space-y-2">
      <div className="max-w-sm">
        <label
          htmlFor={id}
          className="mb-1.5 block text-xs font-medium text-[var(--color-fg)]"
        >
          {t("opinion.model")}
        </label>
        <Select
          id={id}
          aria-describedby={`${id}-note`}
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value)}
          className="text-[13px]!"
        >
          {groups.map((g) => (
            <optgroup key={g.provider} label={g.label}>
              {g.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {/* The closed list shows the option alone. */}
                  {parseCliModel(o.value)?.model === null
                    ? `${g.label}: ${o.label}`
                    : o.label}
                </option>
              ))}
            </optgroup>
          ))}
        </Select>
      </div>
      <div
        id={`${id}-note`}
        className="space-y-1.5 text-xs leading-relaxed text-[var(--color-muted)]"
      >
        {value && isSameVendor(value, writers, clis) && (
          <p className="text-[var(--color-warn)]">{t("opinion.sameVendor")}</p>
        )}
        {group && value && <p>{destination(group, value, clis, t)}</p>}
        <p>{t("opinion.notProof")}</p>
      </div>
    </div>
  );
}
