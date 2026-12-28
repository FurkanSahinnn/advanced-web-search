import type { Lang, T } from "./i18n";

const LOCALE: Record<Lang, string> = { tr: "tr-TR", en: "en-US" };

export function formatNumber(n: number, lang: Lang): string {
  return n.toLocaleString(LOCALE[lang]);
}

export function formatPercent(n: number, lang: Lang): string {
  return new Intl.NumberFormat(LOCALE[lang], { style: "percent" }).format(
    n / 100,
  );
}

export function formatLatency(ms: number, lang: Lang, t: T): string {
  return ms < 1000
    ? `${Math.round(ms)} ms`
    : t("time.seconds", {
        n: (ms / 1000).toLocaleString(LOCALE[lang], {
          maximumFractionDigits: 1,
        }),
      });
}

/** "2 sa 10 dk", "42 dk", "5 g 11 sa"; null when it is not in the future. */
export function formatDuration(ms: number, t: T): string | null {
  if (!Number.isFinite(ms) || ms <= 0) return null;
  const total = Math.max(1, Math.round(ms / 60_000));
  const d = Math.floor(total / 1440);
  const h = Math.floor((total % 1440) / 60);
  const m = total % 60;
  if (d > 0) return `${d} ${t("time.d")}${h ? ` ${h} ${t("time.h")}` : ""}`;
  if (h > 0) return `${h} ${t("time.h")}${m ? ` ${m} ${t("time.m")}` : ""}`;
  return `${m} ${t("time.m")}`;
}

/** Local clock time, with the day when it is not today. */
export function formatMoment(iso: string, lang: Lang): string {
  const at = new Date(iso);
  const sameDay = at.toDateString() === new Date().toDateString();
  return at.toLocaleString(LOCALE[lang], {
    ...(sameDay ? {} : { weekday: "short", day: "numeric", month: "short" }),
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** "resets in 2 h 10 min (14:30)", or null when the time is unknown or past. */
export function formatReset(
  iso: string | null | undefined,
  now: number,
  lang: Lang,
  t: T,
): string | null {
  if (!iso) return null;
  const duration = formatDuration(new Date(iso).getTime() - now, t);
  return duration
    ? t("limits.resetsIn", { duration, time: formatMoment(iso, lang) })
    : null;
}

export function formatAgo(iso: string, now: number, t: T): string {
  const duration = formatDuration(now - new Date(iso).getTime() - 30_000, t);
  return duration ? t("time.ago", { duration }) : t("time.justNow");
}

export function percentLeft(usedPercent: number): number {
  return Math.min(100, Math.max(0, Math.round(100 - usedPercent)));
}

/** A calendar day such as "2024-05-01"; it has no time zone to convert. */
export function formatDate(day: string, lang: Lang): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(LOCALE[lang], {
    dateStyle: "medium",
    timeZone: "UTC",
  });
}

/** "90 bin–160 bin", "90K–160K" */
export function formatRange(min: number, max: number, lang: Lang): string {
  const format = new Intl.NumberFormat(LOCALE[lang], {
    notation: "compact",
    // "90 B" would leave open whether thousands or billions are meant.
    compactDisplay: lang === "tr" ? "long" : "short",
    maximumFractionDigits: 1,
  });
  return min === max
    ? format.format(min)
    : `${format.format(min)}–${format.format(max)}`;
}
