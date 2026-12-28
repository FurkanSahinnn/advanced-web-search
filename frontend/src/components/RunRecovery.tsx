import { useState } from "react";
import { Link } from "react-router-dom";
import { knownMessage } from "../lib/events";
import { formatReset } from "../lib/format";
import { useLang } from "../lib/i18n";
import {
  backendValue,
  cliFromProvider,
  providerLabel,
  usableBackends,
} from "../lib/models";
import type { RunPause } from "../lib/sse";
import { useCliAutoRefresh, useSettings } from "../lib/settings-store";
import { useNow } from "../lib/useNow";
import type { ActiveLLM, ResumeRequest } from "../lib/types";
import { CliStateHelp } from "./CliStateHelp";
import { useAction } from "./settings/shared";
import { Button } from "./ui/button";
import { Notice } from "./ui/notice";
import { Select } from "./ui/select";
import { Spinner } from "./ui/spinner";

/**
 * Why a run stopped and how to go on: resume, or resume with another provider.
 * Used for paused runs and, without `pause`, for failed ones.
 */
export function RunRecovery({
  onResume,
  pause,
  error,
  onResumed,
}: {
  onResume: (body: ResumeRequest) => Promise<unknown>;
  pause: RunPause | null;
  error: string | null;
  onResumed: () => void;
}) {
  const { t, lang } = useLang();
  const { settings, clis } = useSettings();
  const now = useNow();
  const { busy, error: resumeError, run } = useAction();
  const [target, setTarget] = useState("");

  const cliId = cliFromProvider(pause?.provider);
  const cli = clis?.find((c) => c.id === cliId);
  useCliAutoRefresh(!!cliId);

  const reason = pause?.reason ?? null;
  const raw = pause ? pause.message : error;
  const known = raw ? knownMessage(raw, t) : null;
  const name = pause?.provider ? providerLabel(pause.provider) : null;
  const reset =
    reason === "rate_limit"
      ? formatReset(pause?.resume_at, now, lang, t)
      : null;
  const fixed =
    cli?.state === "ready" && (reason === "auth" || reason === "not_installed");

  const stoppedOn = cliId
    ? `cli:${cliId}`
    : (pause?.provider ??
      (settings ? backendValue(settings.active_llm) : null));
  const others = settings
    ? usableBackends(settings, clis, t).filter(
        (o) => o.value !== stoppedOn && o.value !== `cloud:${stoppedOn}`,
      )
    : [];
  const choice = others.find((o) => o.value === target) ?? others[0];

  const resume = (active_llm?: ActiveLLM) =>
    run(async () => {
      await onResume(active_llm ? { active_llm } : {});
      onResumed();
    });

  return (
    <section
      aria-label={t(pause ? "pause.label" : "run.error")}
      className="shrink-0 border-b border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-4"
    >
      <div className="mx-auto max-w-3xl space-y-3">
        <Notice
          tone={pause ? "warn" : "danger"}
          title={
            reason
              ? [name, t(`pause.title.${reason}`)].filter(Boolean).join(": ")
              : t("run.error")
          }
        >
          {reason ? t(`pause.body.${reason}`) : null}
          {reset && (
            <span className="mt-1 block font-medium text-[var(--color-fg)]">
              {reset}
            </span>
          )}
          {/* The title and text above already say what a stock message says. */}
          {raw && !(pause && known) && (
            <span className="mt-1 block break-words">{known ?? raw}</span>
          )}
          {!pause && !error && t("common.error")}
        </Notice>

        {fixed ? (
          <Notice tone="good">{t("pause.fixed", { name: name ?? "" })}</Notice>
        ) : (
          (reason === "auth" || reason === "not_installed") &&
          (cli ? (
            // The CLI may still look fine to the last check; the run knows better.
            <CliStateHelp
              cli={{
                ...cli,
                state: reason === "auth" ? "signed_out" : "not_installed",
              }}
            />
          ) : (
            <Link
              to="/settings/providers"
              className="text-xs font-medium text-[var(--color-accent-text)] underline underline-offset-2"
            >
              {t("banner.openSettings")}
            </Link>
          ))
        )}

        {resumeError && (
          <Notice tone="danger" title={t("pause.resumeFailed")}>
            {resumeError}
          </Notice>
        )}

        <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
          <Button size="sm" disabled={busy} onClick={() => resume()}>
            {busy && <Spinner size={13} className="text-current!" />}
            {pause ? t("pause.resume") : t("common.retry")}
          </Button>
          {choice && (
            <div className="flex min-w-0 items-center gap-2">
              <div className="w-44 min-w-0">
                <Select
                  aria-label={t("pause.switchLabel")}
                  value={choice.value}
                  onChange={(e) => setTarget(e.target.value)}
                  className="h-8! text-xs!"
                >
                  {others.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </Select>
              </div>
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => resume(choice.active)}
              >
                {t("pause.switch")}
              </Button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
