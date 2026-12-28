import { useCallback, useId, useState, type FormEvent } from "react";
import { ChevronDown, CornerDownLeft } from "lucide-react";
import type { AskAnswer } from "../lib/types";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { useLang } from "../lib/i18n";
import { CitationScope } from "./report/citations";
import { Markdown } from "./report/Markdown";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Notice } from "./ui/notice";
import { Spinner } from "./ui/spinner";
import { cn } from "../lib/cn";

const NONE: AskAnswer[] = [];

/**
 * Ask-the-Report: follow-up questions below the report, answered only from the
 * sources of this run and cited like the report. An answer the sources do not
 * support is marked as such.
 */
export function AskReport({
  runId,
  initial = NONE,
  language,
}: {
  runId: number;
  initial?: AskAnswer[];
  language?: string;
}) {
  const { t } = useLang();
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [asked, setAsked] = useState<AskAnswer[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const listId = useId();

  // A reload of the project also returns what was asked here.
  const known = new Set(initial.map((a) => a.id));
  const items = [...initial, ...asked.filter((a) => !known.has(a.id))];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const q = question.trim();
    if (!q || loading) return;
    setLoading(true);
    setError(null);
    try {
      const answer = await api.askReport(runId, q, language);
      setAsked((prev) => [...prev, answer]);
      setQuestion("");
      setOpen(true);
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setLoading(false);
    }
  };

  // The newest answer is the last one.
  const showLast = useCallback((el: HTMLDivElement | null) => {
    (el?.lastElementChild as HTMLElement | null)?.scrollIntoView({
      block: "nearest",
    });
  }, []);

  return (
    <section
      aria-label={t("ask.title")}
      className="shrink-0 border-t border-[var(--color-border)] bg-[var(--color-surface)]"
    >
      <div className="mx-auto w-full max-w-[44rem] px-4 sm:px-6">
        {items.length > 0 && (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={open ? listId : undefined}
            onClick={() => setOpen((o) => !o)}
            className="flex w-full items-center gap-1.5 pt-2.5 text-left text-xs font-medium text-[var(--color-muted)] hover:text-[var(--color-fg)] max-md:min-h-11"
          >
            <ChevronDown
              size={14}
              className={cn("transition-transform", !open && "-rotate-90")}
              aria-hidden
            />
            {t(items.length === 1 ? "ask.answer" : "ask.answers", {
              n: items.length,
            })}
          </button>
        )}
        {open && (
          <div
            key={items.length}
            ref={showLast}
            id={listId}
            tabIndex={0}
            role="region"
            aria-label={t("ask.title")}
            className="scrollbar-thin mt-2 max-h-[38vh] space-y-4 overflow-y-auto"
          >
            {items.map((a) => (
              <Answer key={a.id} answer={a} />
            ))}
          </div>
        )}
        {error && (
          <Notice tone="danger" title={t("ask.error")} className="mt-2.5">
            {error}
          </Notice>
        )}
        <form onSubmit={submit} className="flex items-center gap-2 py-2.5">
          <Input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            aria-label={t("ask.title")}
            placeholder={t("ask.placeholder")}
            disabled={loading}
            className="min-w-0 flex-1"
          />
          <Button type="submit" disabled={loading || !question.trim()}>
            {loading ? (
              <Spinner size={15} className="text-current!" />
            ) : (
              <CornerDownLeft size={15} aria-hidden />
            )}
            {t("ask.send")}
          </Button>
        </form>
      </div>
    </section>
  );
}

function Answer({ answer: a }: { answer: AskAnswer }) {
  const { t } = useLang();
  // [n] counts in the answer's own list, not in the report's.
  const resolve = useCallback(
    (n: number) => a.references?.[n - 1],
    [a.references],
  );
  return (
    <div>
      <p className="text-[13px] font-semibold text-[var(--color-fg)]">
        {a.question}
      </p>
      {a.answer ? (
        <CitationScope value={resolve}>
          <Markdown
            text={a.answer}
            className="mt-1 text-sm! leading-relaxed!"
          />
        </CitationScope>
      ) : (
        <p className="mt-1 text-sm text-[var(--color-muted)]">
          {t("ask.notFound")}
        </p>
      )}
      {!a.grounded && a.answer && (
        <p className="mt-1 text-xs text-[var(--color-warn)]">
          {t("ask.ungrounded")}
        </p>
      )}
    </div>
  );
}
