import { formatAgo } from "../../lib/format";
import { useLang } from "../../lib/i18n";
import { cliLabel } from "../../lib/models";
import { useCliAutoRefresh } from "../../lib/settings-store";
import { useNow } from "../../lib/useNow";
import type { CliProviderStatus } from "../../lib/types";
import { LimitMeter } from "../LimitMeter";
import { Group, SectionHeader } from "./shared";

/** Limits of every CLI that reports them, side by side. */
export function UsageSection({ clis }: { clis: CliProviderStatus[] }) {
  const { t } = useLang();
  const now = useNow();
  useCliAutoRefresh();
  return (
    <div>
      <SectionHeader
        title={t("settings.section.usage")}
        description={t("usage.intro")}
      />
      <div className="grid gap-4 md:grid-cols-2">
        {clis.map((c) => (
          <Group
            key={c.id}
            title={cliLabel(c.id)}
            description={[
              c.plan && t("cli.plan", { plan: c.plan }),
              c.checked_at &&
                t("usage.checked", { ago: formatAgo(c.checked_at, now, t) }),
            ]
              .filter(Boolean)
              .join(" · ")}
          >
            <div className="space-y-4">
              {c.limits.map((l) => (
                <LimitMeter key={l.id} limit={l} />
              ))}
            </div>
          </Group>
        ))}
      </div>
    </div>
  );
}
