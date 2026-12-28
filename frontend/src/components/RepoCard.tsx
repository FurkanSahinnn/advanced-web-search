import { useEffect, useState } from "react";
import {
  Check,
  ChevronDown,
  Copy,
  ExternalLink,
  FolderPlus,
  GitFork,
  MessageCircleQuestion,
  Star,
  TrendingUp,
} from "lucide-react";
import type { AskAnswer, RepoCardOut } from "../lib/types";
import { api, ApiError } from "../lib/api";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Spinner } from "./ui/spinner";

function ScoreRing({ value }: { value: number }) {
  const pct = Math.max(0, Math.min(100, value));
  const color =
    pct >= 75
      ? "var(--color-good)"
      : pct >= 50
        ? "var(--color-accent)"
        : pct >= 30
          ? "var(--color-warn)"
          : "var(--color-danger)";
  return (
    <div
      className="relative flex h-12 w-12 shrink-0 items-center justify-center rounded-full"
      style={{
        background: `conic-gradient(${color} ${pct * 3.6}deg, var(--color-border-strong) 0deg)`,
      }}
    >
      <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--color-surface)] text-xs font-semibold text-[var(--color-fg)]">
        {Math.round(pct)}
      </div>
    </div>
  );
}

function MiniBar({ label, value }: { label: string; value: number }) {
  const pct = Math.max(0, Math.min(100, value * 100));
  return (
    <div className="flex items-center gap-2">
      <span className="w-20 shrink-0 text-[10px] text-[var(--color-muted)]">
        {label}
      </span>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--color-border-strong)]">
        <div
          className="h-full rounded-full bg-[var(--color-accent)]"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="w-7 shrink-0 text-right text-[10px] tabular-nums text-[var(--color-faint)]">
        {Math.round(pct)}
      </span>
    </div>
  );
}

const SIGNAL_KEYS = [
  "relevance",
  "popularity",
  "momentum",
  "activity",
  "health",
] as const;

function fmtStars(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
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
  const { t } = useLang();
  const [copied, setCopied] = useState(false);
  const [askOpen, setAskOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askHistory, setAskHistory] = useState<AskAnswer[]>([]);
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
      /* clipboard unavailable */
    }
  };

  const ask = async () => {
    const q = question.trim();
    if (q.length < 2 || asking) return;
    setAsking(true);
    try {
      const a = await api.askRepo(searchId, q, { full_name: card.full_name });
      setAskHistory((h) => [...h, a]);
      setQuestion("");
    } catch (e) {
      setAskHistory((h) => [
        ...h,
        {
          id: 0,
          question: q,
          answer: e instanceof ApiError ? e.message : t("common.error"),
          references: [],
          grounded: false,
        },
      ]);
    } finally {
      setAsking(false);
    }
  };

  return (
    <div
      id={`repo-${card.id || card.full_name}`}
      className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
    >
      <div className="flex items-start gap-3">
        <ScoreRing value={final * 100} />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <a
              href={card.url}
              target="_blank"
              rel="noreferrer noopener"
              className="line-clamp-1 text-sm font-semibold text-[var(--color-fg)] hover:text-[var(--color-accent)]"
            >
              {card.full_name}
              <ExternalLink size={12} className="mb-0.5 ml-1 inline" />
            </a>
          </div>

          {/* badges */}
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge variant="outline" className="gap-1">
              <Star size={11} /> {fmtStars(card.stars)}
            </Badge>
            <Badge variant="default" className="gap-1">
              <GitFork size={11} /> {fmtStars(card.forks)}
            </Badge>
            {card.language && <Badge variant="accent">{card.language}</Badge>}
            {card.license && <Badge variant="default">{card.license}</Badge>}
            {card.momentum != null && card.momentum > 0 && (
              <Badge variant="good" className="gap-1">
                <TrendingUp size={11} />
                {card.momentum.toFixed(1)} {t("repo.momentumUnit")}
              </Badge>
            )}
          </div>

          {card.description && (
            <p className="mt-1.5 line-clamp-2 text-xs text-[var(--color-muted)]">
              {card.description}
            </p>
          )}
        </div>
      </div>

      {/* AI card body */}
      <div className="mt-3 space-y-1.5 text-xs">
        {card.ai_summary && (
          <p className="text-[var(--color-fg)]">{card.ai_summary}</p>
        )}
        <CardLine label={t("repo.problem")} value={card.ai_problem} />
        <CardLine label={t("repo.how")} value={card.ai_how} />
        <CardLine label={t("repo.when")} value={card.ai_when} />
        <CardLine label={t("repo.maturity")} value={card.ai_maturity} />
        {card.why_relevant && (
          <div className="mt-1.5 rounded-md border border-[color-mix(in_srgb,var(--color-accent)_35%,transparent)] bg-[var(--color-accent-soft)] px-2 py-1.5">
            <span className="font-medium text-[var(--color-accent)]">
              {t("repo.whyRelevant")}:{" "}
            </span>
            <span className="text-[var(--color-fg)]">{card.why_relevant}</span>
          </div>
        )}
      </div>

      {/* actions */}
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <Button size="sm" variant="ghost" onClick={copyClone}>
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? t("repo.copied") : t("repo.copyClone")}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => setAskOpen((o) => !o)}
        >
          <MessageCircleQuestion size={13} />
          {t("repo.ask")}
        </Button>
        {onSave && (
          <Button size="sm" variant="ghost" onClick={() => onSave(card)}>
            <FolderPlus size={13} />
            {t("repo.saveToCollection")}
          </Button>
        )}
        {Object.keys(card.score ?? {}).length > 0 && (
          <button
            onClick={() => setShowSignals((s) => !s)}
            className="ml-auto flex items-center gap-0.5 text-[10px] text-[var(--color-faint)] hover:text-[var(--color-muted)]"
          >
            {t("repo.momentum")}
            <ChevronDown
              size={12}
              className={cn("transition-transform", showSignals && "rotate-180")}
            />
          </button>
        )}
      </div>

      {showSignals && (
        <div className="mt-2 space-y-1 border-t border-[var(--color-border)] pt-2">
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
        <div className="mt-2 border-t border-[var(--color-border)] pt-2">
          {askHistory.length > 0 && (
            <div className="mb-2 space-y-2">
              {askHistory.map((a, i) => (
                <div key={a.id || `live-${i}`} className="text-xs">
                  <p className="font-medium text-[var(--color-fg)]">
                    {a.question}
                  </p>
                  <p
                    className={cn(
                      "mt-0.5 whitespace-pre-wrap",
                      a.grounded
                        ? "text-[var(--color-muted)]"
                        : "italic text-[var(--color-faint)]",
                    )}
                  >
                    {a.grounded ? a.answer : t("repo.askUngrounded")}
                  </p>
                </div>
              ))}
            </div>
          )}
          <div className="flex items-center gap-1.5">
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && ask()}
              placeholder={t("repo.askPlaceholder")}
              className="h-8 text-xs"
            />
            <Button size="sm" onClick={ask} disabled={asking}>
              {asking ? <Spinner size={13} /> : t("repo.askSend")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function CardLine({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;
  return (
    <p className="text-[var(--color-muted)]">
      <span className="font-medium text-[var(--color-fg)]">{label}: </span>
      {value}
    </p>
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
