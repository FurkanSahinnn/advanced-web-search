import { useEffect, useId, useRef } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, RefreshCw } from "lucide-react";
import { useLang } from "../lib/i18n";
import { activeFor, cliLabel } from "../lib/models";
import { useModelReadiness } from "../lib/readiness";
import { useCliAutoRefresh, useSettings } from "../lib/settings-store";
import type { CliProviderStatus } from "../lib/types";
import { cn } from "../lib/cn";
import { CliStateHelp } from "./CliStateHelp";
import { CLI_TONE } from "./settings/CliProviderDetail";
import { useAction } from "./settings/shared";
import { StateDot } from "./settings/StateDot";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Notice } from "./ui/notice";
import { Spinner } from "./ui/spinner";

const link =
  "font-medium text-[var(--color-accent-text)] underline underline-offset-2";

/**
 * First run: what is already on this computer, and the shortest way to a
 * working model. Sits next to the question box, so nothing typed gets lost.
 */
export function SetupCard({ attention }: { attention: number }) {
  const { t } = useLang();
  const { settings, clis, clisError } = useSettings();
  const readiness = useModelReadiness();
  const titleId = useId();
  const ref = useRef<HTMLDivElement>(null);
  useCliAutoRefresh();

  // Someone pressed "Research" without a model: bring them here.
  useEffect(() => {
    if (attention > 0) ref.current?.focus();
  }, [attention]);

  const found = (clis ?? [])
    .filter((c) => c.state !== "not_installed" && c.state !== "unreachable")
    .sort((a, b) => Number(b.state === "ready") - Number(a.state === "ready"));
  const loading = clis === null && !clisError;
  const unreachable =
    !!clis?.length && clis.every((c) => c.state === "unreachable");
  const vaultLocked = settings?.llm.note === "vault_locked";

  return (
    <Card
      ref={ref}
      tabIndex={-1}
      role="region"
      aria-labelledby={titleId}
      className="mb-4 border-[var(--color-border-strong)] p-4"
    >
      <h2
        id={titleId}
        className="text-[15px] font-semibold text-[var(--color-fg)]"
      >
        {t("setup.title")}
      </h2>
      <p className="mt-1 text-[13px] leading-relaxed text-[var(--color-muted)]">
        {readiness.reason(t)}
        {vaultLocked && (
          <>
            {" "}
            <Link to="/settings/providers?id=vault" className={link}>
              {t("vault.open")}
            </Link>
          </>
        )}
      </p>

      {loading ? (
        <p className="mt-4 flex items-center gap-2 text-[13px] text-[var(--color-muted)]">
          <Spinner size={14} /> {t("setup.looking")}
        </p>
      ) : found.length > 0 ? (
        <>
          <ul className="mt-3 divide-y divide-[var(--color-border)] border-y border-[var(--color-border)]">
            {found.map((c, i) => (
              <DetectedCli key={c.id} cli={c} primary={i === 0} />
            ))}
          </ul>
          <p className="mt-3 text-xs leading-relaxed text-[var(--color-muted)]">
            {t("setup.planNote")}
          </p>
          <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-[var(--color-muted)]">
            {t("setup.otherWays")}
            <Link to="/settings/providers?id=ollama" className={link}>
              Ollama
            </Link>
            <Link to="/settings/providers?id=custom" className={link}>
              {t("providers.custom")}
            </Link>
            <Link to="/settings/providers?id=anthropic" className={link}>
              {t("setup.apiKey")}
            </Link>
          </p>
        </>
      ) : (
        <>
          {unreachable && (
            <Notice className="mt-3">{t("cli.help.unreachable")}</Notice>
          )}
          <ul className="mt-3 grid gap-2 sm:grid-cols-3">
            {!unreachable && (
              <Choice
                to="/settings/providers?id=claude"
                title={t("setup.choice.cli")}
                text={t("setup.choice.cliHint")}
              />
            )}
            <Choice
              to="/settings/providers?id=ollama"
              title={t("setup.choice.ollama")}
              text={t("setup.choice.ollamaHint")}
            />
            <Choice
              to="/settings/providers?id=anthropic"
              title={t("setup.apiKey")}
              text={t("setup.choice.keyHint")}
            />
          </ul>
        </>
      )}
    </Card>
  );
}

function DetectedCli({
  cli,
  primary,
}: {
  cli: CliProviderStatus;
  primary: boolean;
}) {
  const { t } = useLang();
  const { save, checking, refreshCli } = useSettings();
  const { busy, error, run } = useAction();
  const name = cliLabel(cli.id);
  const rechecking = checking.has(cli.id) || cli.state === "checking";
  return (
    <li className="space-y-2.5 py-3">
      <div className="flex items-center gap-3">
        <StateDot tone={CLI_TONE[cli.state]} />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-[var(--color-fg)]">{name}</p>
          <p className="truncate text-xs text-[var(--color-muted)]">
            {[t(`cli.state.${cli.state}`), cli.plan]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        {cli.state === "ready" ? (
          <Button
            size="sm"
            variant={primary ? "primary" : "secondary"}
            disabled={busy}
            aria-label={`${name}: ${t("setup.useIt")}`}
            onClick={() =>
              run(() => save({ active_llm: activeFor("cli", cli.id) }))
            }
          >
            {busy && <Spinner size={13} className="text-current!" />}
            {t("setup.useIt")}
          </Button>
        ) : (
          <Button
            size="sm"
            variant="secondary"
            disabled={rechecking}
            onClick={() => run(() => refreshCli(cli.id))}
          >
            <RefreshCw
              size={13}
              className={cn(rechecking && "animate-spin")}
              aria-hidden
            />
            {rechecking ? t("cli.checking") : t("cli.checkAgain")}
          </Button>
        )}
      </div>
      <CliStateHelp cli={cli} />
      {error && <Notice tone="danger">{error}</Notice>}
    </li>
  );
}

function Choice({
  to,
  title,
  text,
}: {
  to: string;
  title: string;
  text: string;
}) {
  return (
    <li>
      <Link
        to={to}
        className="group flex h-full flex-col rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface-2)] p-3 transition-colors hover:border-[var(--color-border-strong)]"
      >
        <span className="flex items-center justify-between gap-2 text-[13px] font-medium text-[var(--color-fg)]">
          {title}
          <ArrowRight
            size={14}
            className="shrink-0 text-[var(--color-muted)] group-hover:text-[var(--color-fg)]"
            aria-hidden
          />
        </span>
        <span className="mt-1 text-xs leading-relaxed text-[var(--color-muted)]">
          {text}
        </span>
      </Link>
    </li>
  );
}
