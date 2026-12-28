import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { MermaidDiagram } from "../components/MermaidDiagram";
import { VersionCard } from "../components/VersionCard";
import { VerdictText } from "../components/verdict";
import { buttonVariants } from "../components/ui/button";
import { VERDICTS } from "../lib/evidence";
import { useLang, type T } from "../lib/i18n";

const STEPS = [
  { key: "plan", node: "planner" },
  { key: "search", node: "researcher" },
  { key: "rank", node: "ranker" },
  { key: "gap", node: "gap_analyzer" },
  { key: "write", node: "synthesizer" },
  { key: "verify", node: "verifier" },
];

function pipeline(t: T): string {
  const nodes = STEPS.map((s) => `${s.key}["${t(`node.${s.node}`)}"]`);
  return `flowchart LR
  ${nodes.join(" --> ")} --> done(["${t("about.diagram.done")}"])
  gap -. "${t("about.diagram.more")}" .-> search
  verify -. "${t("about.diagram.rewrite")}" .-> write`;
}

export function About() {
  const { t } = useLang();
  return (
    <div className="mx-auto max-w-3xl px-4 py-7 text-sm leading-relaxed sm:py-10">
      <h1 className="text-xl font-bold tracking-tight">{t("about.title")}</h1>
      <p className="mt-2 text-[var(--color-muted)]">{t("about.intro")}</p>
      <VersionCard className="mt-5" />

      <Section title={t("about.steps")}>
        {/* On a phone the diagram would be too small to read; the list says it all. */}
        <div className="mb-5 max-sm:hidden">
          <MermaidDiagram chart={pipeline(t)} label={t("about.diagram")} />
        </div>
        <ol className="space-y-3">
          {STEPS.map((s, i) => (
            <li key={s.key} className="flex gap-3">
              <span
                aria-hidden
                className="mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--color-elevated)] text-xs font-semibold tabular-nums"
              >
                {i + 1}
              </span>
              <div>
                <h3 className="font-semibold">{t(`node.${s.node}`)}</h3>
                <p className="text-[var(--color-muted)]">
                  {t(`about.step.${s.key}`)}
                </p>
              </div>
            </li>
          ))}
        </ol>
      </Section>

      <Section title={t("about.read")}>
        <p className="text-[var(--color-muted)]">{t("about.read.verdicts")}</p>
        <dl className="my-3 space-y-2">
          {VERDICTS.map((v) => (
            <div key={v} className="gap-3 sm:flex">
              <dt className="shrink-0 font-medium sm:w-44">
                <VerdictText verdict={v} />
              </dt>
              <dd className="text-[var(--color-muted)]">
                {t(`about.verdict.${v}`)}
              </dd>
            </div>
          ))}
        </dl>
        <p className="text-[var(--color-muted)]">{t("about.read.score")}</p>
        <p className="mt-3 text-[var(--color-muted)]">
          {t("about.read.limits")}
        </p>
      </Section>

      <Section title={t("about.data")}>
        <p className="text-[var(--color-muted)]">{t("about.data.local")}</p>
        <p className="mt-3 text-[var(--color-muted)]">{t("about.data.out")}</p>
      </Section>

      <div className="mt-9 flex flex-wrap gap-2">
        <Link
          to="/settings"
          className={buttonVariants({ variant: "secondary", size: "sm" })}
        >
          {t("about.settings")}
        </Link>
        <a
          href="https://github.com/FurkanSahinnn/advanced-web-search"
          target="_blank"
          rel="noreferrer noopener"
          className={buttonVariants({ variant: "ghost", size: "sm" })}
        >
          {t("about.source")}
        </a>
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-9">
      <h2 className="mb-3 text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}
