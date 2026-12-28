import { useEffect, useState, type FormEvent } from "react";
import {
  Check,
  ChevronDown,
  Copy,
  ExternalLink,
  FolderPlus,
  MessageCircleQuestion,
  Star,
} from "lucide-react";
import type { AskAnswer, RepoCardOut } from "../lib/types";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { LOCALE } from "../lib/format";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Notice } from "./ui/notice";
import { MiniBar, ScoreChip } from "./ui/score";
import { Spinner } from "./ui/spinner";
import { toast } from "./ui/toast";

const ACTION = "px-2! text-xs! text-[var(--color-muted)]";

const SIGNAL_KEYS = [
  "relevance",
  "popularity",
  "momentum",
  "activity",
  "health",
] as const;

/** Known to say the same in both languages: "12.3k". */
function shortNumber(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

export function RepoCard({
  card,
  searchId,
  onSave,
}: {
  card: RepoCardOut;
  searchId: number;
  onSave?: (card: RepoCardOut) => void;
}) {
  const { t, lang } = useLang();
  const [copied, setCopied] = useState(false);
  const [askOpen, setAskOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askHistory, setAskHistory] = useState<AskAnswer[]>([]);
  const [askError, setAskError] = useState<string | null>(null);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [showSignals, setShowSignals] = useState(false);

  // Load this repo's persisted Q&A history the first time the panel opens.
  useEffect(() => {
    if (!askOpen || historyLoaded) return;
    setHistoryLoaded(true);
    api
      .getRepoAsks(searchId, card.full_name)
      .then(setAskHistory)
      .catch(() => {});
  }, [askOpen, historyLoaded, searchId, card.full_name]);

  const final = Number(card.score?.final ?? card.score?.final_score ?? 0);

  const copyClone = async () => {
    try {
      await navigator.clipboard.writeText(`${card.url}.git`);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast({ tone: "danger", text: t("common.copyFailed") });
    }
  };

  const ask = async (e: FormEvent) => {
    e.preventDefault();
    const q = question.trim();
    if (q.length < 2 || asking) return;
    setAsking(true);
    setAskError(null);
    try {
      const a = await api.askRepo(searchId, q, { full_name: card.full_name });
      setAskHistory((h) => [...h, a]);
      setQuestion("");
    } catch (err) {
      setAskError(errorText(err, t));
    } finally {
      setAsking(false);
    }
  };

  const facts = [
    card.language,
    card.license,
    card.forks > 0 && t("repo.forksN", { n: shortNumber(card.forks) }),
    card.momentum != null &&
      card.momentum > 0 &&
      t("repo.momentumN", {
        n: card.momentum.toLocaleString(LOCALE[lang], {
          maximumFractionDigits: 1,
        }),
      }),
  ].filter(Boolean);
  const hasSignals = Object.keys(card.score ?? {}).length > 0;

  return (
    <article
      id={`repo-${card.id || card.full_name}`}
      className="flex flex-col rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className="min-w-0 text-sm font-semibold">
          <a
            href={card.url}
            target="_blank"
            rel="noreferrer noopener"
            className="break-words underline-offset-2 hover:underline"
          >
            {card.full_name}
            <ExternalLink
              size={12}
              className="mb-0.5 ml-1 inline text-[var(--color-muted)]"
              aria-hidden
            />
          </a>
        </h3>
        {hasSignals && (
          <ScoreChip value={final * 100} label={t("source.score")} />
        )}
      </div>
      <p className="mt-1 flex flex-wrap items-center gap-x-1.5 text-xs text-[var(--color-muted)]">
        <span className="inline-flex items-center gap-1">
          <Star size={12} aria-hidden />
          <span className="sr-only">{t("repo.stars")}:</span>
          {shortNumber(card.stars)}
        </span>
        {facts.map((f, i) => (
          <span key={i}>· {f}</span>
        ))}
      </p>

      {/* The model's own summary says more than the tagline, once it is there. */}
      {(card.ai_summary || card.description) && (
        <p className="mt-2.5 text-[13px] leading-relaxed">
          {card.ai_summary || card.description}
        </p>
      )}
      <dl className="mt-2.5 space-y-1.5 text-xs leading-relaxed empty:hidden">
        <CardLine label={t("repo.whyRelevant")} value={card.why_relevant} />
        <CardLine label={t("repo.problem")} value={card.ai_problem} />
        <CardLine label={t("repo.how")} value={card.ai_how} />
        <CardLine label={t("repo.when")} value={card.ai_when} />
        <CardLine label={t("repo.maturity")} value={card.ai_maturity} />
      </dl>

      <div className="-mx-2 mt-auto flex flex-wrap items-center pt-3">
        <Button size="sm" variant="ghost" className={ACTION} onClick={copyClone}>
          {copied ? (
            <Check size={13} aria-hidden />
          ) : (
            <Copy size={13} aria-hidden />
          )}
          {copied ? t("repo.copied") : t("repo.copyClone")}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          className={ACTION}
          aria-expanded={askOpen}
          onClick={() => setAskOpen((o) => !o)}
        >
          <MessageCircleQuestion size={13} aria-hidden />
          {t("repo.ask")}
        </Button>
        {onSave && (
          <Button
            size="sm"
            variant="ghost"
            className={ACTION}
            onClick={() => onSave(card)}
          >
            <FolderPlus size={13} aria-hidden />
            {t("repo.saveToCollection")}
          </Button>
        )}
        {hasSignals && (
          <Button
            size="sm"
            variant="ghost"
            className={ACTION}
            aria-expanded={showSignals}
            onClick={() => setShowSignals((s) => !s)}
          >
            <ChevronDown
              size={13}
              className={cn("transition-transform", showSignals && "rotate-180")}
              aria-hidden
            />
            {t("repo.scoreDetails")}
          </Button>
        )}
      </div>

      {showSignals && (
        <div className="mt-2 max-w-sm space-y-1 border-t border-[var(--color-border)] pt-3">
          {SIGNAL_KEYS.map((k) => (
            <MiniBar
              key={k}
              label={t(`repo.signal.${k}`)}
              value={Number(card.score?.[k] ?? 0)}
            />
          ))}
        </div>
      )}

      {askOpen && (
        <div className="mt-2 border-t border-[var(--color-border)] pt-3 text-xs leading-relaxed">
          {askHistory.length > 0 && (
            <ul className="mb-3 space-y-2.5">
              {askHistory.map((a) => (
                <li key={a.id}>
                  <p className="font-medium">{a.question}</p>
                  <p className="mt-0.5 whitespace-pre-wrap text-[var(--color-muted)]">
                    {a.grounded ? a.answer : t("repo.askUngrounded")}
                  </p>
                </li>
              ))}
            </ul>
          )}
          {askError && (
            <Notice tone="danger" className="mb-2" title={t("ask.error")}>
              {askError}
            </Notice>
          )}
          <form onSubmit={ask} className="flex items-center gap-1.5">
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder={t("repo.askPlaceholder")}
              aria-label={`${t("repo.ask")}: ${card.full_name}`}
              className="h-8! min-w-0 text-xs"
            />
            <Button
              type="submit"
              size="sm"
              disabled={asking || question.trim().length < 2}
            >
              {asking ? (
                <Spinner size={13} className="text-current!" />
              ) : (
                t("repo.askSend")
              )}
            </Button>
          </form>
        </div>
      )}
    </article>
  );
}

function CardLine({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;
  return (
    <div>
      <dt className="inline font-medium text-[var(--color-fg)]">{label}: </dt>
      <dd className="inline text-[var(--color-muted)]">{value}</dd>
    </div>
  );
}

export function RepoGrid({
  cards,
  searchId,
  onSave,
}: {
  cards: RepoCardOut[];
  searchId: number;
  onSave?: (card: RepoCardOut) => void;
}) {
  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2 2xl:grid-cols-3">
      {cards.map((c) => (
        <RepoCard
          key={c.id || c.full_name}
          card={c}
          searchId={searchId}
          onSave={onSave}
        />
      ))}
    </div>
  );
}
