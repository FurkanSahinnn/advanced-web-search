import { useState } from "react";
import {
  CheckCircle2,
  CircleDashed,
  CircleHelp,
  ExternalLink,
  Scale,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { api } from "../lib/api";
import { useLang } from "../lib/i18n";
import { describeModel } from "../lib/models";
import {
  reviewedClaims,
  type Agreement,
  type OpinionState,
  type ReviewedClaim,
} from "../lib/secondOpinion";
import { useSettings } from "../lib/settings-store";
import { localMessage } from "../lib/events";
import { useOpinion } from "../lib/useOpinion";
import type {
  CitationVerdict,
  ProjectDetail,
  ResearchEvent,
  SourceOut,
} from "../lib/types";
import { ReviewerPicker, useReviewers } from "./ReviewerPicker";
import { useAction } from "./settings/shared";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Notice } from "./ui/notice";
import { Progress } from "./ui/progress";
import { Spinner } from "./ui/spinner";
import { cn } from "../lib/cn";

/**
 * A box above the report: asks another model to check the claims, follows it
 * and sums up the result.
 */
export function SecondOpinion({
  detail,
  runId,
  finished,
  events,
  refresh,
}: {
  detail: ProjectDetail;
  runId: number;
  finished: boolean;
  events: ResearchEvent[];
  refresh: () => Promise<unknown>;
}) {
  const { t } = useLang();
  const { clis } = useSettings();
  const report =
    detail.reports.find((r) => r.second_opinion) ??
    detail.reports[0] ??
    detail.report;
  const config = detail.latest_run?.config;
  const claims = detail.claims;
  const opinion = useOpinion({
    runId,
    finished,
    events,
    report,
    claims,
    refresh,
  });
  const [asking, setAsking] = useState(false);
  const [open, setOpen] = useState(false);

  // An older backend does not send the field at all.
  if (!opinion && (!finished || report?.second_opinion === undefined))
    return null;
  if (!opinion && claims.length === 0) return null;

  const running = opinion?.status === "running";
  const name = opinion && describeModel(opinion.model, clis, t);

  return (
    <>
      <section
        aria-label={t("opinion.title")}
        className="mb-4 rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5"
      >
        {!opinion ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <Scale
              size={15}
              className="shrink-0 text-[var(--color-muted)]"
              aria-hidden
            />
            <p className="min-w-0 flex-1 basis-48 text-xs text-[var(--color-muted)]">
              {t("opinion.offer")}
            </p>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setAsking(true)}
            >
              {t("opinion.get")}
            </Button>
          </div>
        ) : running ? (
          <Running opinion={opinion} name={name!} />
        ) : (
          <Result
            opinion={opinion}
            name={name!}
            onShow={
              claims.length > 0 && opinion.reviews.size > 0
                ? () => setOpen(true)
                : undefined
            }
            onAgain={finished ? () => setAsking(true) : undefined}
          />
        )}
      </section>
      {asking && (
        <AskDialog
          runId={runId}
          config={config}
          refresh={refresh}
          onClose={() => setAsking(false)}
        />
      )}
      {open && opinion && !running && (
        <ClaimList
          rows={reviewedClaims(claims, opinion)}
          name={name!}
          sources={detail.sources}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

function AskDialog({
  runId,
  config,
  refresh,
  onClose,
}: {
  runId: number;
  config: NonNullable<ProjectDetail["latest_run"]>["config"];
  refresh: () => Promise<unknown>;
  onClose: () => void;
}) {
  const { t } = useLang();
  const { suggested } = useReviewers(config);
  const [picked, setPicked] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const model = picked ?? suggested;
  const start = async () => {
    const started = await run(async () => {
      await api.secondOpinion(runId, model!);
      await refresh();
    });
    if (started) onClose();
  };
  return (
    <Dialog title={t("opinion.get")} onClose={onClose}>
      <div className="min-h-0 space-y-4 overflow-y-auto p-4">
        <ReviewerPicker value={model} onChange={setPicked} config={config} />
        {error && (
          <Notice tone="danger" title={t("opinion.startFailed")}>
            {localMessage(error, t)}
          </Notice>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>
            {t("opinion.cancel")}
          </Button>
          <Button size="sm" disabled={!model || busy} onClick={start}>
            {busy && <Spinner size={13} className="text-current" />}
            {t("opinion.start")}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Running({
  opinion: o,
  name,
}: {
  opinion: OpinionState;
  name: string;
}) {
  const { t } = useLang();
  return (
    <div>
      <div className="flex items-center gap-2 text-xs">
        <Spinner size={14} />
        <p role="status" className="min-w-0 flex-1 text-[var(--color-fg)]">
          {t("opinion.running", { name })}
        </p>
        {o.total !== null && (
          <span className="tabular-nums text-[var(--color-muted)]">
            {o.checked} / {o.total}
          </span>
        )}
      </div>
      {!!o.total && (
        <Progress value={o.checked} max={o.total} className="mt-2 h-1.5" />
      )}
    </div>
  );
}

function Result({
  opinion: o,
  name,
  onShow,
  onAgain,
}: {
  opinion: OpinionState;
  name: string;
  onShow?: () => void;
  onAgain?: () => void;
}) {
  const { t } = useLang();
  // Reviews that said "unverifiable" are not in `checked`.
  const undecided = Math.max(
    0,
    Math.max(o.checked, o.reviews.size) - o.agreed - o.disagreed,
  );
  const failed = o.status === "error";
  return (
    <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
      <Scale
        size={15}
        aria-hidden
        className={cn(
          "mt-0.5 shrink-0",
          failed || o.disagreed > 0
            ? "text-[var(--color-warn)]"
            : "text-[var(--color-muted)]",
        )}
      />
      <div className="min-w-0 flex-1 basis-64 text-xs leading-relaxed">
        <p className="text-[13px] font-medium text-[var(--color-fg)]">
          {failed
            ? t("opinion.failed")
            : o.disagreed > 0
              ? t("opinion.split", { n: o.disagreed, total: o.checked })
              : t("opinion.noSplit", { total: o.checked })}
        </p>
        {failed && o.error && (
          <p className="break-words text-[var(--color-muted)]">
            {localMessage(o.error, t)}
          </p>
        )}
        <p className="text-[var(--color-muted)]">
          {[
            name,
            t("opinion.nAgreed", { n: o.agreed }),
            t("opinion.nSplit", { n: o.disagreed }),
            undecided > 0 && t("opinion.nUndecided", { n: undecided }),
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {!failed && (
          <p className="text-[var(--color-muted)]">{t("opinion.notProof")}</p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {onShow && (
          <Button variant="secondary" size="sm" onClick={onShow}>
            {t("opinion.show")}
          </Button>
        )}
        {onAgain && (
          <Button variant="ghost" size="sm" onClick={onAgain}>
            {t(failed ? "common.retry" : "opinion.again")}
          </Button>
        )}
      </div>
    </div>
  );
}

const VERDICT: Record<CitationVerdict, { icon: LucideIcon; tone: string }> = {
  supported: { icon: CheckCircle2, tone: "text-[var(--color-good)]" },
  partial: { icon: CircleDashed, tone: "text-[var(--color-warn)]" },
  unsupported: { icon: XCircle, tone: "text-[var(--color-danger)]" },
  unverifiable: { icon: CircleHelp, tone: "text-[var(--color-muted)]" },
};

function Verdict({ verdict }: { verdict: CitationVerdict | null }) {
  const { t } = useLang();
  if (!verdict)
    return (
      <span className="text-[var(--color-muted)]">
        {t("opinion.noVerdict")}
      </span>
    );
  const { icon: Icon, tone } = VERDICT[verdict];
  return (
    <span className="inline-flex items-center gap-1 text-[var(--color-fg)]">
      <Icon size={13} className={cn("shrink-0", tone)} aria-hidden />
      {t(`verify.${verdict}`)}
    </span>
  );
}

const GROUPS: Agreement[] = ["split", "undecided", "agree", "unchecked"];

function ClaimList({
  rows,
  name,
  sources,
  onClose,
}: {
  rows: ReviewedClaim[];
  name: string;
  sources: SourceOut[];
  onClose: () => void;
}) {
  const { t } = useLang();
  return (
    <Dialog title={t("opinion.claims")} onClose={onClose} className="max-w-3xl!">
      <div className="scrollbar-thin min-h-0 space-y-6 overflow-y-auto px-4 py-4">
        {GROUPS.map((group) => {
          const own = rows.filter((r) => r.agreement === group);
          if (own.length === 0) return null;
          return (
            <section key={group}>
              <h3 className="mb-2 text-xs font-semibold text-[var(--color-fg)]">
                {t(`opinion.group.${group}`)}{" "}
                <span className="font-normal text-[var(--color-muted)]">
                  ({own.length})
                </span>
              </h3>
              <ul className="space-y-2">
                {own.map((row) => (
                  <ClaimRow
                    key={row.claim.id}
                    row={row}
                    name={name}
                    sources={sources}
                  />
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </Dialog>
  );
}

function ClaimRow({
  row: { claim, first, review, agreement },
  name,
  sources,
}: {
  row: ReviewedClaim;
  name: string;
  sources: SourceOut[];
}) {
  const { t } = useLang();
  const ids = new Set(claim.citations.map((c) => c.source_id));
  const cited = sources.filter((s) => ids.has(s.id));
  return (
    <li
      className={cn(
        "rounded-[var(--radius)] border bg-[var(--color-surface)] px-3 py-2.5",
        agreement === "split"
          ? "border-[color-mix(in_srgb,var(--color-warn)_45%,transparent)]"
          : "border-[var(--color-border)]",
      )}
    >
      <p className="text-[13px] leading-relaxed text-[var(--color-fg)]">
        {claim.text}
      </p>
      <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
        <dt className="text-[var(--color-muted)]">{t("opinion.first")}</dt>
        <dd>
          <Verdict verdict={first} />
        </dd>
        <dt
          className="max-w-40 truncate text-[var(--color-muted)]"
          title={name}
        >
          {name}
        </dt>
        <dd>
          <Verdict verdict={review?.verdict ?? null} />
        </dd>
      </dl>
      {review?.rationale && (
        <p className="mt-2 text-xs leading-relaxed text-[var(--color-muted)]">
          {review.rationale}
        </p>
      )}
      {agreement === "split" && cited.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs">
          {cited.map((s) => (
            <li key={s.id} className="min-w-0">
              {s.url ? (
                <a
                  href={s.url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex items-baseline gap-1 text-[var(--color-accent-text)] underline underline-offset-2"
                >
                  {s.title ?? s.canonical_id}
                  <ExternalLink size={11} className="shrink-0" aria-hidden />
                </a>
              ) : (
                (s.title ?? s.canonical_id)
              )}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
