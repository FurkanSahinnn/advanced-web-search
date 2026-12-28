import { AlertTriangle, ExternalLink } from "lucide-react";
import { flaggedSources, integrityCoverage, isPaper } from "../lib/integrity";
import { useLang } from "../lib/i18n";
import type { IntegrityStatus, SourceOut } from "../lib/types";
import { Badge } from "./ui/badge";
import { Notice } from "./ui/notice";
import { cn } from "../lib/cn";

const TONE: Record<IntegrityStatus, "danger" | "warn"> = {
  retracted: "danger",
  concern: "warn",
  corrected: "warn",
};

/** Shown only when there is a notice: no badge does not mean "checked and fine". */
export function IntegrityBadge({
  source,
  compact,
  className,
}: {
  source: SourceOut;
  /** Only the sign, for narrow rows. */
  compact?: boolean;
  className?: string;
}) {
  const { t } = useLang();
  const status = source.integrity?.status;
  if (!status) return null;
  if (compact)
    return (
      <AlertTriangle
        size={13}
        role="img"
        aria-label={t(`integrity.${status}`)}
        className={cn(
          "shrink-0",
          TONE[status] === "danger"
            ? "text-[var(--color-danger)]"
            : "text-[var(--color-warn)]",
          className,
        )}
      >
        <title>{t(`integrity.${status}`)}</title>
      </AlertTriangle>
    );
  return (
    <Badge variant={TONE[status]} className={cn("shrink-0", className)}>
      <AlertTriangle size={11} aria-hidden />
      {t(`integrity.${status}`)}
    </Badge>
  );
}

function NoticeLink({ source }: { source: SourceOut }) {
  const { t } = useLang();
  const url = source.integrity?.notice_url;
  if (!url) return null;
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer noopener"
      className="inline-flex items-center gap-1 whitespace-nowrap font-medium text-[var(--color-accent-text)] underline underline-offset-2"
    >
      {t("integrity.openNotice")}
      <ExternalLink size={11} aria-hidden />
    </a>
  );
}

/** The state of one paper in words, including that nobody looked. */
export function IntegrityLine({
  source,
  className,
}: {
  source: SourceOut;
  className?: string;
}) {
  const { t } = useLang();
  const { integrity } = source;
  if (integrity === undefined || (!isPaper(source) && !integrity?.status))
    return null;
  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-[var(--color-muted)]",
        className,
      )}
    >
      {integrity?.status ? (
        <>
          <IntegrityBadge source={source} />
          <NoticeLink source={source} />
        </>
      ) : (
        t(integrity?.checked ? "integrity.none" : "integrity.notChecked")
      )}
    </div>
  );
}

/** Warns above a report that leans on papers with a notice. */
export function IntegrityBanner({
  sources,
  citedIds,
  references,
  className,
}: {
  sources: SourceOut[];
  citedIds: ReadonlySet<number>;
  /** Source ids in [n] order. */
  references?: number[];
  className?: string;
}) {
  const { t } = useLang();
  const flagged = flaggedSources(sources, citedIds);
  if (flagged.length === 0) return null;
  const retracted = flagged.some((s) => s.integrity?.status === "retracted");
  return (
    <Notice
      tone={retracted ? "danger" : "warn"}
      title={t(retracted ? "integrity.banner" : "integrity.bannerMild")}
      className={className}
    >
      <p>{t(retracted ? "integrity.advice" : "integrity.adviceMild")}</p>
      <ul className="mt-1.5 space-y-1.5">
        {flagged.map((s) => {
          const n = (references?.indexOf(s.id) ?? -1) + 1;
          return (
            <li
              key={s.id}
              className="flex flex-wrap items-center gap-x-2 gap-y-1"
            >
              <IntegrityBadge source={s} />
              <span className="min-w-0 text-[var(--color-fg)]">
                {n > 0 && `[${n}] `}
                {s.title ?? s.canonical_id}
              </span>
              <NoticeLink source={s} />
            </li>
          );
        })}
      </ul>
    </Notice>
  );
}

/** Says how many papers nobody could look up. */
export function IntegrityCoverage({
  sources,
  className,
}: {
  sources: SourceOut[];
  className?: string;
}) {
  const { t } = useLang();
  const coverage = integrityCoverage(sources);
  if (!coverage || coverage.unchecked === 0) return null;
  return (
    <p className={cn("text-[11px] text-[var(--color-muted)]", className)}>
      {t("integrity.coverage", {
        n: coverage.unchecked,
        total: coverage.papers,
      })}
    </p>
  );
}
