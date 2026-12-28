import type { ReactNode } from "react";
import { CheckCircle2 } from "lucide-react";
import { useLang } from "../../lib/i18n";
import { useSettings } from "../../lib/settings-store";
import type { ActiveLLM } from "../../lib/types";
import { Button } from "../ui/button";
import { Notice } from "../ui/notice";
import { Spinner } from "../ui/spinner";
import { useAction } from "./shared";

/** "Use for research" for a backend without unsaved model choices. */
export function UseBackend({
  active,
  target,
  disabledReason,
  children,
}: {
  active: boolean;
  target: ActiveLLM;
  disabledReason?: string | null;
  children?: ReactNode;
}) {
  const { t } = useLang();
  const { save } = useSettings();
  const { busy, error, run } = useAction();
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {active ? (
          <span className="inline-flex h-8 items-center gap-1.5 pr-1 text-xs font-medium text-[var(--color-fg)]">
            <CheckCircle2
              size={14}
              className="text-[var(--color-good)]"
              aria-hidden
            />
            {t("providers.inUseLong")}
          </span>
        ) : (
          <Button
            size="sm"
            disabled={busy || !!disabledReason}
            onClick={() => run(() => save({ active_llm: target }))}
          >
            {busy && <Spinner size={13} className="text-current!" />}
            {t("providers.use")}
          </Button>
        )}
        {children}
        {!active && disabledReason && (
          <span className="text-xs text-[var(--color-muted)]">
            {disabledReason}
          </span>
        )}
      </div>
      {error && (
        <Notice tone="danger" title={t("settings.saveFailed")}>
          {error}
        </Notice>
      )}
    </div>
  );
}
