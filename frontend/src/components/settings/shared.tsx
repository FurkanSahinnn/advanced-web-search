import { useState, type ReactNode } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { useLang } from "../../lib/i18n";
import { errorText, llmErrorTitle } from "../../lib/errors";
import { formatLatency } from "../../lib/format";
import type { ProbeResult } from "../../lib/types";
import { Button } from "../ui/button";
import { Notice } from "../ui/notice";
import { Spinner } from "../ui/spinner";
import { cn } from "../../lib/cn";

export function SectionHeader({
  title,
  description,
  aside,
}: {
  title: ReactNode;
  description?: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 max-w-2xl">
        <h2 className="text-lg font-semibold tracking-tight text-[var(--color-fg)]">
          {title}
        </h2>
        {description && (
          <p className="mt-1 text-[13px] leading-relaxed text-[var(--color-muted)]">
            {description}
          </p>
        )}
      </div>
      {aside}
    </header>
  );
}

/** A titled group of controls inside a section or a provider's page. */
export function Group({
  title,
  description,
  aside,
  children,
  className,
}: {
  title?: ReactNode;
  description?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cn(
        "rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4",
        className,
      )}
    >
      {(title || aside) && (
        <div className="mb-3 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-[var(--color-fg)]">
              {title}
            </h3>
            {description && (
              <p className="mt-0.5 text-xs leading-relaxed text-[var(--color-muted)]">
                {description}
              </p>
            )}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

/** Runs one action at a time and keeps its failure for display. */
export function useAction() {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (action: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (e) {
      setError(errorText(e, t));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

/** Save / discard for one section; the confirmation goes away on the next edit. */
export function SaveBar({
  dirty,
  onSave,
  onDiscard,
  extra,
}: {
  dirty: boolean;
  onSave: () => Promise<unknown>;
  onDiscard: () => void;
  extra?: ReactNode;
}) {
  const { t } = useLang();
  const { busy, error, setError, run } = useAction();
  const [saved, setSaved] = useState(false);

  return (
    <div className="space-y-3">
      {error && (
        <Notice tone="danger" title={t("settings.saveFailed")}>
          {error}
        </Notice>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          disabled={!dirty || busy}
          onClick={async () => setSaved(await run(onSave))}
        >
          {busy && <Spinner size={13} className="text-current!" />}
          {busy ? t("settings.saving") : t("settings.save")}
        </Button>
        {dirty && !busy && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setError(null);
              onDiscard();
            }}
          >
            {t("settings.discard")}
          </Button>
        )}
        <span
          role="status"
          className="inline-flex items-center gap-1.5 text-xs text-[var(--color-muted)]"
        >
          {dirty ? (
            t("settings.unsaved")
          ) : saved ? (
            <>
              <CheckCircle2
                size={13}
                className="text-[var(--color-good)]"
                aria-hidden
              />
              {t("settings.saved")}
            </>
          ) : null}
        </span>
        {extra && <div className="ml-auto">{extra}</div>}
      </div>
    </div>
  );
}

export function ProbeOutcome({ result }: { result: ProbeResult }) {
  const { t, lang } = useLang();
  return result.ok ? (
    <Notice
      tone="good"
      title={t("test.ok", { time: formatLatency(result.latency_ms, lang, t) })}
    >
      {result.sample && t("test.sample", { sample: result.sample })}
    </Notice>
  ) : (
    <Notice tone="danger" title={llmErrorTitle(result.kind, t)}>
      {result.error}
    </Notice>
  );
}

export function InlineResult({ ok, text }: { ok: boolean; text: string }) {
  const Icon = ok ? CheckCircle2 : XCircle;
  return (
    <p
      role={ok ? "status" : "alert"}
      className="flex items-start gap-1.5 text-xs text-[var(--color-fg)]"
    >
      <Icon
        size={13}
        aria-hidden
        className={cn(
          "mt-0.5 shrink-0",
          ok ? "text-[var(--color-good)]" : "text-[var(--color-danger)]",
        )}
      />
      <span className="min-w-0 break-words">{text}</span>
    </p>
  );
}
