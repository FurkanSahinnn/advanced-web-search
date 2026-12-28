import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { ArrowUpRight, ListTree, Quote } from "lucide-react";
import type { SourceCheck } from "../../lib/evidence";
import { useLang } from "../../lib/i18n";
import { sourceMeta, sourceTitle } from "../../lib/sourceText";
import type { CitationVerdict, SourceOut } from "../../lib/types";
import { cn } from "../../lib/cn";
import { LinkStateText, VerdictText } from "../verdict";

type Resolve = (n: number) => number | undefined;

interface Shown {
  anchor: HTMLElement;
  n: number;
  source: SourceOut;
}

interface Cards {
  sources: ReadonlyMap<number, SourceOut>;
  checks: ReadonlyMap<number, SourceCheck>;
  cardId: string;
  show: (next: Shown, delayMs?: number) => void;
  hide: (delayMs?: number) => void;
  open: (sourceId: number) => void;
}

const CardCtx = createContext<Cards | null>(null);
const ScopeCtx = createContext<Resolve>(() => undefined);

/** Which source [n] stands for in the text below. */
export const CitationScope = ScopeCtx.Provider;

/**
 * Citation markers inside this get a card with the source behind them. There is
 * one card at a time, so a long report does not carry hundreds.
 */
export function CitationCards({
  sources,
  checks,
  onOpenSource,
  children,
}: {
  sources: ReadonlyMap<number, SourceOut>;
  checks: ReadonlyMap<number, SourceCheck>;
  /** Show the source in the source list. */
  onOpenSource: (sourceId: number) => void;
  children: ReactNode;
}) {
  const cardId = useId();
  const [shown, setShown] = useState<Shown | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const later = useCallback((next: Shown | null, delayMs = 0) => {
    window.clearTimeout(timer.current);
    if (delayMs === 0) setShown(next);
    else timer.current = window.setTimeout(() => setShown(next), delayMs);
  }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const value = useMemo<Cards>(
    () => ({
      sources,
      checks,
      cardId,
      show: later,
      hide: (delayMs) => later(null, delayMs),
      open: (sourceId) => {
        later(null);
        onOpenSource(sourceId);
      },
    }),
    [sources, checks, cardId, later, onOpenSource],
  );

  return (
    <CardCtx.Provider value={value}>
      {children}
      {shown && <Card key={shown.source.id} shown={shown} cards={value} />}
    </CardCtx.Provider>
  );
}

const CHIP: Record<CitationVerdict | "none", string> = {
  none: "bg-[var(--color-accent-soft)] text-[var(--color-accent-text)]",
  supported:
    "bg-[color-mix(in_srgb,var(--color-good)_14%,transparent)] text-[var(--color-good)]",
  partial:
    "bg-[color-mix(in_srgb,var(--color-warn)_14%,transparent)] text-[var(--color-warn)] outline-1 outline-dashed -outline-offset-1",
  unsupported:
    "bg-[color-mix(in_srgb,var(--color-danger)_14%,transparent)] text-[var(--color-danger)] outline-1 -outline-offset-1",
  unverifiable: "bg-[var(--color-elevated)] text-[var(--color-muted)]",
};

const CHIP_BASE =
  "mx-px inline-flex min-w-[1.35em] items-center justify-center rounded px-[0.3em] align-[0.2em] text-[0.7em] font-semibold leading-[1.45] tabular-nums";

/** The marker of one or more citations; rendered for <cite-ref numbers="1,2">. */
export function CiteRef({ numbers }: { numbers?: string }) {
  return (numbers ?? "")
    .split(",")
    .filter(Boolean)
    .map((n) => <Cite key={n} n={Number(n)} />);
}

function Cite({ n }: { n: number }) {
  const { t } = useLang();
  const cards = useContext(CardCtx);
  const resolve = useContext(ScopeCtx);
  const pointer = useRef<string>("");
  const [open, setOpen] = useState(false);

  const source = cards?.sources.get(resolve(n) ?? NaN);
  // While the report is still being written, nobody knows yet which source it is.
  if (!cards || !source)
    return <span className={cn(CHIP_BASE, CHIP.unverifiable)}>{n}</span>;

  const verdict = cards.checks.get(source.id)?.verdict ?? null;
  const show = (el: HTMLElement, delayMs?: number) => {
    setOpen(true);
    cards.show({ anchor: el, n, source }, delayMs);
  };
  const hide = (delayMs?: number) => {
    setOpen(false);
    cards.hide(delayMs);
  };
  return (
    <button
      type="button"
      aria-label={[
        t("cite.label", { n, title: sourceTitle(source) }),
        verdict && t(`verify.${verdict}`),
      ]
        .filter(Boolean)
        .join(". ")}
      aria-describedby={open ? cards.cardId : undefined}
      onPointerDown={(e) => {
        pointer.current = e.pointerType;
      }}
      onPointerEnter={(e) => {
        if (e.pointerType === "mouse") show(e.currentTarget, 120);
      }}
      onPointerLeave={(e) => {
        if (e.pointerType === "mouse") hide(200);
      }}
      onFocus={(e) => {
        if (!e.currentTarget.matches(":focus-visible")) return;
        pointer.current = "";
        show(e.currentTarget);
      }}
      onBlur={() => {
        // After a click or tap the card closes on the next one outside of it.
        if (!pointer.current) hide(200);
      }}
      onKeyDown={(e) => {
        pointer.current = "";
        if (e.key === "Escape") hide();
      }}
      onClick={(e) => {
        // There is no hover on a touch screen: the first tap shows the card.
        if (pointer.current === "touch") show(e.currentTarget);
        else cards.open(source.id);
      }}
      className={cn(
        CHIP_BASE,
        "relative cursor-pointer transition-[filter] hover:brightness-125",
        // A finger needs more than the marker itself.
        "pointer-coarse:after:absolute pointer-coarse:after:-inset-x-0.5 pointer-coarse:after:-inset-y-3",
        CHIP[verdict ?? "none"],
      )}
    >
      {n}
      {verdict === "unsupported" && <span aria-hidden>!</span>}
    </button>
  );
}

const MARGIN = 8;

function Card({ shown, cards }: { shown: Shown; cards: Cards }) {
  const { t, lang } = useLang();
  const { anchor, n, source } = shown;
  const ref = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<{ left: number; top: number } | null>(null);
  const check = cards.checks.get(source.id);
  const quote = check?.quote || source.score?.supporting_quote;
  const { hide } = cards;

  useLayoutEffect(() => {
    const card = ref.current?.getBoundingClientRect();
    const mark = anchor.getBoundingClientRect();
    if (!card) return;
    const below = mark.bottom + 6;
    const fits = below + card.height + MARGIN <= window.innerHeight;
    setAt({
      left: Math.max(
        MARGIN,
        Math.min(
          mark.left + mark.width / 2 - card.width / 2,
          window.innerWidth - card.width - MARGIN,
        ),
      ),
      top: fits ? below : Math.max(MARGIN, mark.top - card.height - 6),
    });
  }, [anchor]);

  useEffect(() => {
    const onScroll = () => hide();
    const onPointer = (e: PointerEvent) => {
      const to = e.target as Node;
      if (!ref.current?.contains(to) && !anchor.contains(to)) hide();
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && hide();
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [anchor, hide]);

  return createPortal(
    <div
      ref={ref}
      id={cards.cardId}
      onPointerEnter={() => cards.show(shown)}
      onPointerLeave={(e) => e.pointerType === "mouse" && hide(200)}
      style={at ?? { visibility: "hidden", left: 0, top: 0 }}
      className="fixed z-50 w-80 max-w-[calc(100vw-1rem)] rounded-[var(--radius)] border border-[var(--color-border-strong)] bg-[var(--color-elevated)] p-3 text-[13px] leading-snug text-[var(--color-fg)] shadow-xl"
    >
      <p className="line-clamp-3 font-medium">
        <span className="text-[var(--color-muted)]">[{n}]</span>{" "}
        {sourceTitle(source)}
      </p>
      <p className="mt-1 text-xs text-[var(--color-muted)]">
        {sourceMeta(source, lang, t)}
      </p>
      {(check?.verdict || check?.link === "dead") && (
        <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs font-medium">
          {check.verdict && <VerdictText verdict={check.verdict} />}
          {check.checked > 1 && (
            <span className="font-normal text-[var(--color-muted)]">
              {t("cite.checks", {
                n: check.counts.supported + check.counts.partial,
                total: check.checked,
              })}
            </span>
          )}
          {check.link === "dead" && <LinkStateText state="dead" />}
        </p>
      )}
      {quote && (
        <blockquote className="mt-2 flex gap-1.5 text-xs text-[var(--color-muted)]">
          <Quote size={12} className="mt-0.5 shrink-0" aria-hidden />
          <span className="line-clamp-5">{quote}</span>
        </blockquote>
      )}
      <div className="-mx-1.5 -mb-1.5 mt-2 flex border-t border-[var(--color-border)] pt-1.5 text-xs font-medium">
        <button
          type="button"
          onClick={() => cards.open(source.id)}
          className="tap inline-flex h-8 items-center gap-1.5 rounded-md px-1.5 text-[var(--color-accent-text)] hover:bg-[var(--color-surface-2)]"
        >
          <ListTree size={13} aria-hidden />
          {t("cite.showInSources")}
        </button>
        {source.url && (
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer noopener"
            className="tap ml-auto inline-flex h-8 items-center gap-1 rounded-md px-1.5 text-[var(--color-accent-text)] hover:bg-[var(--color-surface-2)]"
          >
            {t("cite.openPage")}
            <ArrowUpRight size={13} aria-hidden />
          </a>
        )}
      </div>
    </div>,
    document.body,
  );
}
