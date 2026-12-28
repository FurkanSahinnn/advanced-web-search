import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { api } from "../lib/api";
import { useLang } from "../lib/i18n";
import { loadVersion, useOptional } from "../lib/optional";
import type { VersionCheck } from "../lib/types";
import { useAction } from "./settings/shared";
import { Button } from "./ui/button";
import { Notice } from "./ui/notice";
import { Spinner } from "./ui/spinner";
import { cn } from "../lib/cn";

/** The running version; asks for a newer one only when the button is pressed. */
export function VersionCard({ className }: { className?: string }) {
  const { t } = useLang();
  const version = useOptional("version", loadVersion);
  const { busy, error, run } = useAction();
  const [result, setResult] = useState<VersionCheck | null>(null);
  if (!version) return null;
  const failure = error ?? result?.error;

  return (
    <div className={cn("space-y-2", className)}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5">
        <div className="min-w-0 flex-1">
          <p className="text-[13px] font-medium text-[var(--color-fg)]">
            {t("version.current", { version: version.current })}
          </p>
          <p className="text-xs text-[var(--color-muted)]">
            {t("version.note")}
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          disabled={busy}
          onClick={() => {
            setResult(null);
            void run(async () => setResult(await api.checkVersion()));
          }}
        >
          {busy && <Spinner size={13} className="text-current!" />}
          {t(busy ? "version.checking" : "version.check")}
        </Button>
      </div>
      {failure ? (
        <Notice tone="warn" title={t("version.failed")}>
          {failure}
        </Notice>
      ) : result?.update_available ? (
        <Notice
          title={t("version.available", { version: result.latest ?? "" })}
          action={
            result.url && (
              <a
                href={result.url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 font-medium text-[var(--color-accent-text)] underline underline-offset-2"
              >
                {t("version.open")}
                <ExternalLink size={12} aria-hidden />
              </a>
            )
          }
        />
      ) : (
        result && <Notice tone="good">{t("version.latest")}</Notice>
      )}
    </div>
  );
}
