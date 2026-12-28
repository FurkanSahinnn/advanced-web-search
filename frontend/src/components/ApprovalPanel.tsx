import { useMemo, useState, type ReactNode } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { ApprovalDecision, SubtopicEdit, SubtopicOut } from "../lib/types";
import { errorText } from "../lib/errors";
import { useLang } from "../lib/i18n";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Textarea } from "./ui/textarea";
import { Spinner } from "./ui/spinner";
import { cn } from "../lib/cn";

interface Row extends SubtopicEdit {
  depth: number;
}

function flatten(tree: SubtopicOut[]): Row[] {
  const out: Row[] = [];
  const walk = (nodes: SubtopicOut[]) => {
    for (const n of [...nodes].sort((a, b) => a.ord - b.ord)) {
      out.push({
        id: n.id,
        parent_id: n.parent_id,
        question: n.question,
        perspective: n.perspective ?? null,
        keep: true,
        depth: n.depth,
      });
      if (n.children?.length) walk(n.children);
    }
  };
  walk(tree);
  return out;
}

export function ApprovalPanel({
  tree,
  onApprove,
  estimate,
  className,
}: {
  tree: SubtopicOut[];
  onApprove: (decision: ApprovalDecision) => Promise<void> | void;
  /** What going on will probably use. */
  estimate?: ReactNode;
  className?: string;
}) {
  const { t } = useLang();
  const initial = useMemo(() => flatten(tree), [tree]);
  const [rows, setRows] = useState<Row[]>(initial);
  const [extra, setExtra] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nextId, setNextId] = useState(-1);

  const update = (id: number, patch: Partial<Row>) =>
    setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  const remove = (id: number) =>
    setRows((rs) => rs.filter((r) => r.id !== id && r.parent_id !== id));

  const addRow = () => {
    const id = nextId;
    setNextId((n) => n - 1);
    setRows((rs) => [
      ...rs,
      {
        id,
        parent_id: null,
        question: "",
        perspective: null,
        keep: true,
        depth: 0,
      },
    ]);
  };

  const submit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const approved_subtopics: SubtopicEdit[] = rows
        .filter((r) => r.question.trim().length > 0)
        .map(({ id, parent_id, question, perspective, keep }) => ({
          id,
          parent_id,
          question: question.trim(),
          perspective: perspective?.trim() ? perspective.trim() : null,
          keep,
        }));
      await onApprove({
        approved_subtopics,
        extra_instructions: extra.trim() || undefined,
      });
    } catch (e) {
      setError(errorText(e, t));
    } finally {
      setSubmitting(false);
    }
  };

  const keptCount = rows.filter((r) => r.keep && r.question.trim()).length;

  return (
    <div className={cn("flex h-full flex-col", className)}>
      <div className="border-b border-[var(--color-border)] px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--color-fg)]">
          {t("approval.title")}
        </h2>
        <p className="mt-0.5 text-xs text-[var(--color-muted)]">
          {t("approval.hint")}
        </p>
      </div>

      <div className="mx-auto min-h-0 w-full max-w-3xl flex-1 space-y-2 overflow-y-auto px-4 py-3 scrollbar-thin">
        {rows.map((r, i) => {
          const name = t("approval.questionN", { n: i + 1 });
          return (
            <fieldset
              key={r.id}
              aria-label={name}
              className={cn(
                "flex items-start gap-2.5 rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5",
                r.depth > 0 && "ml-4 sm:ml-6",
              )}
            >
              <label className="tap flex h-10 shrink-0 cursor-pointer items-center justify-center">
                <input
                  type="checkbox"
                  checked={r.keep}
                  onChange={(e) => update(r.id, { keep: e.target.checked })}
                  className="h-4.5 w-4.5 accent-[var(--color-accent)]"
                />
                <span className="sr-only">
                  {t("approval.keep")}: {name}
                </span>
              </label>
              <div
                className={cn(
                  "min-w-0 flex-1 space-y-1.5",
                  !r.keep && "opacity-60",
                )}
              >
                <Textarea
                  // Questions are often longer than a line.
                  rows={r.question.length > 70 ? 2 : 1}
                  value={r.question}
                  placeholder={t("approval.question")}
                  aria-label={t("approval.question")}
                  onChange={(e) => update(r.id, { question: e.target.value })}
                  className="min-h-0! resize-none field-sizing-content"
                />
                <Input
                  value={r.perspective ?? ""}
                  placeholder={t("approval.perspectivePlaceholder")}
                  aria-label={t("approval.perspective")}
                  onChange={(e) =>
                    update(r.id, { perspective: e.target.value })
                  }
                  className="h-8! text-xs"
                />
              </div>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => remove(r.id)}
                aria-label={`${t("common.delete")}: ${name}`}
                className="h-10! w-8! shrink-0 text-[var(--color-muted)]"
              >
                <Trash2 size={15} aria-hidden />
              </Button>
            </fieldset>
          );
        })}

        <Button variant="secondary" size="sm" onClick={addRow} className="mt-1">
          <Plus size={15} /> {t("approval.add")}
        </Button>

        <div className="pt-2">
          <label
            htmlFor="approval-extra"
            className="mb-1 block text-xs font-medium text-[var(--color-muted)]"
          >
            {t("approval.extra")}
          </label>
          <Textarea
            id="approval-extra"
            rows={3}
            value={extra}
            placeholder={t("approval.extraPlaceholder")}
            onChange={(e) => setExtra(e.target.value)}
          />
        </div>
      </div>

      <div className="border-t border-[var(--color-border)] px-4 py-3">
        {estimate && <div className="mb-3 empty:hidden">{estimate}</div>}
        <div className="flex items-center justify-between gap-3">
          {error ? (
            <span
              role="alert"
              className="min-w-0 break-words text-xs text-[var(--color-danger)]"
            >
              {error}
            </span>
          ) : (
            <span className="text-xs text-[var(--color-muted)]">
              {t("approval.count", { n: keptCount, total: rows.length })}
            </span>
          )}
          <Button onClick={submit} disabled={submitting || keptCount === 0}>
            {submitting && <Spinner size={15} className="text-current!" />}
            {submitting ? t("approval.submitting") : t("approval.submit")}
          </Button>
        </div>
      </div>
    </div>
  );
}
