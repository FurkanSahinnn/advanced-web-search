import { useMemo } from "react";
import { Search } from "lucide-react";
import type { RunQueryOut, SourceOut, SubtopicOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { sourceTitle } from "../lib/sourceText";
import { cn } from "../lib/cn";

function flatten(nodes: SubtopicOut[], out: SubtopicOut[] = []): SubtopicOut[] {
  for (const n of nodes) {
    out.push(n);
    if (n.children?.length) flatten(n.children, out);
  }
  return out;
}

interface Group {
  key: number | null;
  label: string;
  perspective: string | null;
  queries: RunQueryOut[];
  sources: SourceOut[];
}

/**
 * Research trail: the actual search process behind a report — which queries
 * were issued per sub-question (and round), how many hits each returned, and
 * which sources were kept / dropped / cited. Reconstructed from persisted
 * queries+sources, so it works for reopened runs; updates live during a run.
 */
export function ResearchTrail({
  queries,
  subtopics,
  sources,
  citedSourceIds,
  className,
}: {
  queries: RunQueryOut[];
  subtopics: SubtopicOut[];
  sources: SourceOut[];
  citedSourceIds: ReadonlySet<number>;
  className?: string;
}) {
  const { t } = useLang();

  const groups = useMemo<Group[]>(() => {
    const flat = flatten(subtopics);
    const byId = new Map<number, SubtopicOut>();
    for (const s of flat) byId.set(s.id, s);

    const qBy = new Map<number | null, RunQueryOut[]>();
    for (const q of queries) {
      const k = q.subtopic_id ?? null;
      (qBy.get(k) ?? qBy.set(k, []).get(k)!).push(q);
    }
    const sBy = new Map<number | null, SourceOut[]>();
    for (const s of sources) {
      const k = s.subtopic_id ?? null;
      (sBy.get(k) ?? sBy.set(k, []).get(k)!).push(s);
    }

    const keys = new Set<number | null>();
    queries.forEach((q) => keys.add(q.subtopic_id ?? null));
    sources.forEach((s) => keys.add(s.subtopic_id ?? null));

    const make = (k: number | null): Group => ({
      key: k,
      label:
        k == null
          ? t("trail.other")
          : byId.get(k)?.question ?? `#${k}`,
      perspective: k == null ? null : byId.get(k)?.perspective ?? null,
      queries: qBy.get(k) ?? [],
      sources: sBy.get(k) ?? [],
    });

    const out: Group[] = [];
    const used = new Set<number | null>();
    for (const s of flat) {
      if (!keys.has(s.id)) continue;
      used.add(s.id);
      out.push(make(s.id));
    }
    for (const k of keys) {
      if (used.has(k)) continue;
      out.push(make(k));
    }
    return out;
  }, [queries, subtopics, sources, t]);

  if (groups.length === 0)
    return (
      <p
        className={cn(
          "px-4 py-12 text-center text-xs text-[var(--color-muted)]",
          className,
        )}
      >
        {t("trail.empty")}
      </p>
    );

  return (
    <div className={cn("px-4 py-4", className)}>
      <ul className="mx-auto w-full max-w-3xl divide-y divide-[var(--color-border)]">
        {groups.map((g) => {
          const kept = g.sources.filter((s) => s.score?.kept).length;
          const cited = g.sources.filter((s) => citedSourceIds.has(s.id));
          const dropped = g.sources.filter((s) => s.score && !s.score.kept);
          return (
            <li key={g.key ?? "other"} className="py-4 first:pt-0">
              <p className="text-sm font-medium leading-snug">{g.label}</p>
              {g.perspective && (
                <p className="text-xs text-[var(--color-muted)]">
                  {g.perspective}
                </p>
              )}
              {g.queries.length > 0 && (
                <ul className="mt-2 space-y-1 text-xs">
                  {g.queries.map((q) => (
                    <li key={q.id} className="flex items-start gap-2">
                      <Search
                        size={12}
                        className="mt-0.5 shrink-0 text-[var(--color-muted)]"
                        aria-hidden
                      />
                      <span className="min-w-0 flex-1 break-words">
                        {q.query}
                      </span>
                      <span className="shrink-0 tabular-nums text-[var(--color-muted)]">
                        {q.round > 1 && `${t("trace.pass.round", { n: q.round })} · `}
                        {t(q.hits === 1 ? "trail.hit" : "trail.hits", {
                          n: q.hits,
                        })}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {g.sources.length > 0 && (
                <p className="mt-2 text-xs text-[var(--color-muted)]">
                  {t("trail.summary", {
                    found: g.sources.length,
                    kept,
                    cited: cited.length,
                  })}
                </p>
              )}
              {dropped.length > 0 && (
                <details className="mt-1 text-xs text-[var(--color-muted)]">
                  <summary className="w-fit cursor-pointer py-1 hover:text-[var(--color-fg)]">
                    {t("trail.dropped", { n: dropped.length })}
                  </summary>
                  <ul className="mt-1 space-y-1 pl-4">
                    {dropped.map((s) => (
                      <li key={s.id}>
                        {sourceTitle(s)}
                        {s.score && ` (${Math.round(s.score.match_score)})`}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
