import { useLang } from "../../lib/i18n";
import type { ProviderStatus, SettingsOut } from "../../lib/types";
import { GithubTokenCard } from "../GithubTokenCard";
import { Notice } from "../ui/notice";
import { Group, SectionHeader } from "./shared";
import { StateDot } from "./StateDot";

const SOURCE_NAME: Record<string, string> = {
  arxiv: "arXiv",
  brave: "Brave Search",
  core: "CORE",
  crossref: "Crossref",
  doaj: "DOAJ",
  duckduckgo: "DuckDuckGo",
  europepmc: "Europe PMC",
  openalex: "OpenAlex",
  pubmed: "PubMed",
  searxng: "SearXNG",
  semanticscholar: "Semantic Scholar",
  tavily: "Tavily",
  unpaywall: "Unpaywall",
};

export function SourcesSection({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  return (
    <div>
      <SectionHeader
        title={t("settings.section.sources")}
        description={t("sources.intro")}
      />
      <div className="space-y-4">
        <GithubTokenCard settings={settings} />
        {(["academic", "web"] as const).map((kind) => (
          <Group key={kind} title={t(`sources.${kind}`)}>
            <ul className="grid gap-x-6 sm:grid-cols-2">
              {settings.providers
                .filter((p) => p.kind === kind)
                .map((p) => (
                  <SourceRow key={p.name} provider={p} />
                ))}
            </ul>
          </Group>
        ))}
        <Notice title={t("sources.reranker")}>{t("sources.rerankerText")}</Notice>
      </div>
    </div>
  );
}

function SourceRow({ provider: p }: { provider: ProviderStatus }) {
  const { t } = useLang();
  return (
    <li className="flex items-center gap-2.5 border-b border-[var(--color-border)] py-2.5">
      <StateDot tone={p.available ? "good" : "off"} />
      <span className="min-w-0 flex-1 truncate text-[13px] text-[var(--color-fg)]">
        {SOURCE_NAME[p.name] ?? p.name}
      </span>
      <span className="shrink-0 text-xs text-[var(--color-muted)]">
        {p.available
          ? t("sources.on")
          : p.requires_key
            ? t("sources.needsKey")
            : t("sources.off")}
      </span>
    </li>
  );
}
