import type { ReactNode } from "react";
import { useLang } from "../../lib/i18n";
import { Badge } from "../ui/badge";

export function ProviderHeader({
  name,
  description,
  active,
}: {
  name: string;
  description: ReactNode;
  active?: boolean;
}) {
  const { t } = useLang();
  return (
    <header>
      <h3 className="flex flex-wrap items-center gap-2 text-base font-semibold text-[var(--color-fg)]">
        {name}
        {active && <Badge variant="good">{t("providers.inUse")}</Badge>}
      </h3>
      <p className="mt-1 text-[13px] leading-relaxed text-[var(--color-muted)]">
        {description}
      </p>
    </header>
  );
}
