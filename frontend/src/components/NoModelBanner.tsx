import { Link } from "react-router-dom";
import { useLang } from "../lib/i18n";
import { activeFor, cliLabel } from "../lib/models";
import { useModelReadiness } from "../lib/readiness";
import { useSettings } from "../lib/settings-store";
import { useAction } from "./settings/shared";
import { Button, buttonVariants } from "./ui/button";
import { Notice } from "./ui/notice";
import { Spinner } from "./ui/spinner";

/**
 * Says that no model can run, with the shortest way out: a CLI that is ready
 * but unused, else the settings. Goes away by itself once a model works.
 */
export function NoModelBanner({ className }: { className?: string }) {
  const { t } = useLang();
  const { save } = useSettings();
  const readiness = useModelReadiness();
  const { busy, error, run } = useAction();

  if (!readiness.known || readiness.usable) return null;
  const ready = readiness.readyClis[0];

  return (
    <Notice
      tone="warn"
      className={className}
      title={readiness.reason(t)}
      action={
        ready ? (
          <Button
            size="sm"
            disabled={busy}
            onClick={() =>
              run(() => save({ active_llm: activeFor("cli", ready.id) }))
            }
          >
            {busy && <Spinner size={13} className="text-current!" />}
            {t("banner.useCli", { name: cliLabel(ready.id) })}
          </Button>
        ) : (
          <Link
            to={
              readiness.brokenCli
                ? `/settings/providers?id=${readiness.brokenCli.id}`
                : "/settings/providers"
            }
            className={buttonVariants({ variant: "secondary", size: "sm" })}
          >
            {t("banner.openSettings")}
          </Link>
        )
      }
    >
      {error ??
        (ready
          ? t("banner.cliReady", { name: cliLabel(ready.id) })
          : t("banner.addModel"))}
    </Notice>
  );
}
