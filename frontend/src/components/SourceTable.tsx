import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ArrowDown, ArrowUp, ChevronDown, Search, Table2 } from "lucide-react";
import type { SourceCheck } from "../lib/evidence";
import type { SourceOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { sourceMeta, sourceTitle, sourceType } from "../lib/sourceText";
import { scrollBehavior } from "../lib/useMediaQuery";
import { SIGNALS, SourceCard, type SignalKey } from "./SourceCard";
import { IntegrityBadge } from "./SourceIntegrity";
import { SourceDiversity } from "./SourceDiversity";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Input } from "./ui/input";
import { ScoreChip } from "./ui/score";
import { Select } from "./ui/select";
import { LinkStateText, VerdictText } from "./verdict";
import { cn } from "../lib/cn";

type Show = "all" | "cited" | "kept" | "dropped" | "problems";
type ListSort = "score" | "citation" | "date" | "title";

interface SourceData {
  sources: SourceOut[];
  /** The numbers under which the report cites a source, by source id. */
  citations: ReadonlyMap<number, number[]>;
  checks: ReadonlyMap<number, SourceCheck>;
}

const score = (s: SourceOut) => s.score?.match_score ?? -1;

function hasProblem(check: SourceCheck | undefined): boolean {
  return check?.link === "dead" || check?.verdict === "unsupported";
}

/**
 * The sources of a run as a list: who says it and how good it is on two lines,
 * the reasons on opening a row, every number in a table on demand.
 */
export function SourceTable({
  sources,
  citations,
  checks,
  settled,
  focusId,
  onFocused,
  className,
}: SourceData & {
  /** The run will not add any more sources. */
  settled: boolean;
  /** Open this source and move there. */
  focusId?: number | null;
  onFocused?: () => void;
  className?: string;
}) {
  const { t, lang } = useLang();
  const [query, setQuery] = useState("");
  const [show, setShow] = useState<Show>("all");
  const [kind, setKind] = useState("all");
  const [sort, setSort] = useState<ListSort>("score");
  const [openIds, setOpenIds] = useState<ReadonlySet<number>>(new Set());
  const [table, setTable] = useState(false);
  const [marked, setMarked] = useState<number | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const needle = query.trim().toLocaleLowerCase(lang);

  const kinds = useMemo(
    () => [...new Set(sources.map((s) => s.kind).filter(Boolean))].sort(),
    [sources],
  );
  const counts: Record<Show, number> = {
    all: sources.length,
    cited: citations.size,
    kept: sources.filter((s) => s.score?.kept).length,
    dropped: sources.filter((s) => s.score && !s.score.kept).length,
    problems: sources.filter((s) => hasProblem(checks.get(s.id))).length,
  };

  const rows = useMemo(() => {
    const first = (s: SourceOut) => citations.get(s.id)?.[0] ?? Infinity;
    return sources
      .filter(
        (s) =>
          (kind === "all" || s.kind === kind) &&
          (show === "all" ||
            (show === "cited" && citations.has(s.id)) ||
            (show === "kept" && s.score?.kept) ||
            (show === "dropped" && s.score && !s.score.kept) ||
            (show === "problems" && hasProblem(checks.get(s.id)))) &&
          (!needle ||
            [sourceTitle(s), s.venue, s.url, ...(s.authors ?? [])]
              .join(" ")
              .toLocaleLowerCase(lang)
              .includes(needle)),
      )
      .sort((a, b) => {
        const order =
          sort === "title"
            ? sourceTitle(a).localeCompare(sourceTitle(b), lang)
            : sort === "date"
              ? (b.published_date ?? "").localeCompare(a.published_date ?? "")
              : sort === "citation" && first(a) !== first(b)
                ? first(a) - first(b)
                : 0;
        return order || score(b) - score(a) || a.id - b.id;
      });
  }, [sources, citations, checks, kind, show, needle, sort, lang]);

  const resetFilters = () => {
    setQuery("");
    setShow("all");
    setKind("all");
  };

  // Follow a citation from the report to its source.
  useEffect(() => {
    if (focusId == null) return;
    resetFilters();
    setOpenIds((prev) => new Set(prev).add(focusId));
    setMarked(focusId);
    onFocused?.();
  }, [focusId, onFocused]);
  useEffect(() => {
    if (marked === null) return;
    // The filters are cleared by now, or will be in the next render.
    const frame = requestAnimationFrame(() => {
      const row = list.current?.querySelector(`#source-${marked}`);
      row?.scrollIntoView({ behavior: scrollBehavior(), block: "nearest" });
      row
        ?.querySelector<HTMLButtonElement>("button")
        ?.focus({ preventScroll: true });
    });
    const timer = window.setTimeout(() => setMarked(null), 2000);
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(timer);
    };
  }, [marked]);

  if (sources.length === 0)
    return (
      <p
        className={cn(
          "px-6 py-12 text-center text-xs leading-relaxed text-[var(--color-muted)]",
          className,
        )}
      >
        {t(settled ? "source.noneFound" : "source.noSources")}
      </p>
    );

  const showOptions: Show[] = ["all", "cited", "kept", "dropped", "problems"];
  return (
    <div className={cn("flex h-full min-h-0 flex-col", className)}>
      <SourceDiversity sources={sources} />
      <div className="grid shrink-0 grid-cols-[1fr_1fr_auto] gap-2 border-b border-[var(--color-border)] px-3 pb-2.5">
        <div className="relative col-span-3">
          <Search
            size={14}
            aria-hidden
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--color-muted)]"
          />
          <Input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("source.search")}
            aria-label={t("source.search")}
            className="h-9! pl-8 text-[13px]"
          />
        </div>
        <Select
          value={show}
          onChange={(e) => setShow(e.target.value as Show)}
          aria-label={t("source.show")}
          className="h-8! text-xs!"
        >
          {showOptions
            .filter((s) => s === "all" || s === show || counts[s] > 0)
            .map((s) => (
              <option key={s} value={s}>
                {t(`source.show.${s}`)} ({counts[s]})
              </option>
            ))}
        </Select>
        <Select
          value={sort}
          onChange={(e) => setSort(e.target.value as ListSort)}
          aria-label={t("source.sort")}
          className="h-8! text-xs!"
        >
          {(["score", "citation", "date", "title"] as const)
            .filter((s) => s !== "citation" || citations.size > 0)
            .map((s) => (
              <option key={s} value={s}>
                {t(`source.sort.${s}`)}
              </option>
            ))}
        </Select>
        <Button
          variant="secondary"
          size="icon"
          onClick={() => setTable(true)}
          aria-label={t("source.table")}
          title={t("source.table")}
          className="h-8!"
        >
          <Table2 size={14} aria-hidden />
        </Button>
        {kinds.length > 1 && (
          <div
            role="group"
            aria-label={t("source.kind")}
            className="col-span-3 flex flex-wrap gap-1"
          >
            {["all", ...kinds].map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={kind === k}
                onClick={() => setKind(k)}
                className={cn(
                  "tap h-7 rounded-md px-2 text-xs transition-colors",
                  kind === k
                    ? "bg-[var(--color-elevated)] font-medium text-[var(--color-fg)]"
                    : "text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                )}
              >
                {k === "all" ? t("source.kind.all") : kindLabel(k, t)}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">
        {rows.length === 0 ? (
          <div className="px-6 py-10 text-center text-xs text-[var(--color-muted)]">
            <p>{t("source.noMatch")}</p>
            <Button
              variant="secondary"
              size="sm"
              onClick={resetFilters}
              className="mt-3"
            >
              {t("filter.clear")}
            </Button>
          </div>
        ) : (
          <ul ref={list}>
            {rows.map((s) => (
              <SourceRow
                key={s.id}
                source={s}
                numbers={citations.get(s.id)}
                check={checks.get(s.id)}
                open={openIds.has(s.id)}
                marked={marked === s.id}
                onToggle={() =>
                  setOpenIds((prev) => {
                    const next = new Set(prev);
                    if (!next.delete(s.id)) next.add(s.id);
                    return next;
                  })
                }
              />
            ))}
          </ul>
        )}
      </div>

      {table && (
        <Dialog
          title={t("research.sources")}
          onClose={() => setTable(false)}
          className="max-w-[86rem]"
        >
          <FullTable sources={rows} citations={citations} checks={checks} />
        </Dialog>
      )}
    </div>
  );
}

function kindLabel(kind: string, t: (k: string) => string): string {
  const label = t(`kind.${kind}`);
  return label === `kind.${kind}` ? kind : label;
}

function SourceRow({
  source: s,
  numbers,
  check,
  open,
  marked,
  onToggle,
}: {
  source: SourceOut;
  numbers?: number[];
  check?: SourceCheck;
  open: boolean;
  marked: boolean;
  onToggle: () => void;
}) {
  const { t, lang } = useLang();
  const panelId = `source-${s.id}-details`;
  return (
    <li
      id={`source-${s.id}`}
      className={cn(
        "border-b border-[var(--color-border)] transition-colors duration-500",
        marked &&
          "bg-[color-mix(in_srgb,var(--color-accent-text)_10%,transparent)]",
      )}
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={onToggle}
        className="flex w-full items-start gap-2.5 px-3 py-2.5 text-left hover:bg-[var(--color-surface-2)] focus-visible:-outline-offset-2"
      >
        <span className="min-w-0 flex-1">
          <span className="line-clamp-2 text-[13px] font-medium leading-snug text-[var(--color-fg)]">
            {numbers && (
              <span
                title={t("source.citedTip")}
                className="mr-1.5 text-xs font-semibold tabular-nums text-[var(--color-accent-text)]"
              >
                [{numbers.join(", ")}]
              </span>
            )}
            {sourceTitle(s)}
          </span>
          <span className="mt-0.5 block break-words text-xs text-[var(--color-muted)]">
            {sourceMeta(s, lang, t)}
          </span>
          <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] empty:hidden">
            {s.score && (
              <span
                className={
                  s.score.kept
                    ? "text-[var(--color-muted)]"
                    : "text-[var(--color-warn)]"
                }
              >
                {t(s.score.kept ? "source.kept" : "source.dropped")}
              </span>
            )}
            <IntegrityBadge source={s} />
            {check?.verdict && <VerdictText verdict={check.verdict} />}
            {check?.link && <LinkStateText state={check.link} />}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5">
          {s.score && (
            <ScoreChip value={s.score.match_score} label={t("source.score")} />
          )}
          <ChevronDown
            size={14}
            aria-hidden
            className={cn(
              "text-[var(--color-muted)] transition-transform",
              open && "rotate-180",
            )}
          />
        </span>
      </button>
      {open && (
        <div id={panelId} className="px-3 pb-3 pt-0.5">
          <SourceCard source={s} check={check} />
        </div>
      )}
    </li>
  );
}

// ----- every number, in a table -----

type Column = "title" | "date" | "type" | SignalKey | "score";

function valueOf(s: SourceOut, col: Column, type: string): string | number {
  switch (col) {
    case "title":
      return sourceTitle(s);
    case "date":
      return s.published_date ?? "";
    case "type":
      return type;
    case "score":
      return score(s);
    default:
      return s.score?.[col] ?? -1;
  }
}

function FullTable({ sources, citations, checks }: SourceData) {
  const { t, lang } = useLang();
  const [sort, setSort] = useState<{ col: Column; asc: boolean }>({
    col: "score",
    asc: false,
  });

  const rows = useMemo(
    () =>
      [...sources].sort((a, b) => {
        const x = valueOf(a, sort.col, sourceType(a, t));
        const y = valueOf(b, sort.col, sourceType(b, t));
        const order =
          typeof x === "string"
            ? x.localeCompare(String(y), lang)
            : x - Number(y);
        return sort.asc ? order : -order;
      }),
    [sources, sort, lang, t],
  );

  const header = (col: Column, label: string, num = false) => {
    const active = sort.col === col;
    const Arrow = sort.asc ? ArrowUp : ArrowDown;
    return (
      <th
        key={col}
        scope="col"
        aria-sort={
          active ? (sort.asc ? "ascending" : "descending") : undefined
        }
        className={cn("p-0 font-medium", num ? "text-right" : "text-left")}
      >
        <button
          type="button"
          onClick={() =>
            setSort({ col, asc: active ? !sort.asc : col === "title" })
          }
          className="inline-flex h-10 items-center gap-1 whitespace-nowrap px-2.5 text-[var(--color-muted)] hover:text-[var(--color-fg)] focus-visible:-outline-offset-2"
        >
          {label}
          <Arrow
            size={12}
            aria-hidden
            className={cn(!active && "invisible")}
          />
        </button>
      </th>
    );
  };
  const number = (v: number | undefined): ReactNode =>
    v === undefined ? "–" : Math.round(v * 100);

  return (
    <div
      role="region"
      aria-label={t("research.sources")}
      tabIndex={0}
      className="scrollbar-thin min-h-0 flex-1 overflow-auto"
    >
      <table className="w-full min-w-[60rem] border-collapse text-xs">
        <thead className="sticky top-0 z-10 bg-[var(--color-surface)] shadow-[0_1px_0_var(--color-border)]">
          <tr>
            {header("title", t("source.col.title"))}
            {header("date", t("source.col.date"))}
            {header("type", t("source.col.kind"))}
            {SIGNALS.map((c) => header(c.key, t(c.labelKey), true))}
            {header("score", t("source.score"), true)}
            <th
              scope="col"
              className="px-2.5 text-left font-medium text-[var(--color-muted)]"
            >
              {t("source.col.kept")}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((s) => {
            const numbers = citations.get(s.id);
            const check = checks.get(s.id);
            return (
              <tr
                key={s.id}
                className="border-b border-[var(--color-border)] align-top"
              >
                <th scope="row" className="w-[40%] px-2.5 py-2 text-left font-normal">
                  {numbers && (
                    <span className="mr-1 font-semibold text-[var(--color-accent-text)]">
                      [{numbers.join(", ")}]
                    </span>
                  )}
                  {s.url ? (
                    <a
                      href={s.url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="text-[var(--color-fg)] underline-offset-2 hover:underline"
                    >
                      {sourceTitle(s)}
                    </a>
                  ) : (
                    sourceTitle(s)
                  )}
                  <span className="block text-[var(--color-muted)]">
                    {s.venue || s.provider}
                  </span>
                </th>
                <td className="whitespace-nowrap px-2.5 py-2 tabular-nums text-[var(--color-muted)]">
                  {s.published_date || "–"}
                </td>
                <td className="px-2.5 py-2 text-[var(--color-muted)]">
                  {sourceType(s, t)}
                </td>
                {SIGNALS.map((c) => (
                  <td
                    key={c.key}
                    className="px-2.5 py-2 text-right tabular-nums text-[var(--color-muted)]"
                  >
                    {number(s.score?.[c.key])}
                  </td>
                ))}
                <td className="px-2.5 py-2 text-right font-semibold tabular-nums">
                  {s.score ? Math.round(s.score.match_score) : "–"}
                </td>
                <td className="space-y-0.5 whitespace-nowrap px-2.5 py-2">
                  {s.score && (
                    <span className="block">
                      {t(s.score.kept ? "source.kept" : "source.dropped")}
                    </span>
                  )}
                  {s.integrity?.status && (
                    <span className="block">
                      <IntegrityBadge source={s} />
                    </span>
                  )}
                  {check?.verdict && (
                    <span className="block">
                      <VerdictText verdict={check.verdict} />
                    </span>
                  )}
                  {check?.link && (
                    <span className="block">
                      <LinkStateText state={check.link} />
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
