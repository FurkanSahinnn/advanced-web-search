import { useEffect, useRef } from "react";
import { Navigate, NavLink, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { useLang } from "../lib/i18n";
import { useOptional } from "../lib/optional";
import { useSettings } from "../lib/settings-store";
import { McpSection } from "../components/settings/McpSection";
import { ProvidersSection } from "../components/settings/ProvidersSection";
import { ResearchSection } from "../components/settings/ResearchSection";
import { RolesSection } from "../components/settings/RolesSection";
import { SourcesSection } from "../components/settings/SourcesSection";
import { UsageSection } from "../components/settings/UsageSection";
import { Button } from "../components/ui/button";
import { Notice } from "../components/ui/notice";
import { Spinner } from "../components/ui/spinner";
import { cn } from "../lib/cn";

const SECTIONS = [
  "providers",
  "roles",
  "research",
  "sources",
  "mcp",
  "usage",
] as const;
type Section = (typeof SECTIONS)[number];

/** Which section an unsaved draft belongs to. */
function draftSection(key: string): Section {
  return key === "roles" || key === "research" ? key : "providers";
}

export function Settings() {
  const { t } = useLang();
  const { section } = useParams<{ section?: string }>();
  const { settings, loadError, reload, clis, drafts } = useSettings();
  const mcp = useOptional("mcp", api.mcp);

  // On a phone the tabs scroll sideways; keep the open one in sight.
  const tabs = useRef<HTMLElement>(null);
  const loaded = settings !== null;
  useEffect(() => {
    tabs.current
      ?.querySelector("[aria-current=page]")
      ?.scrollIntoView({ inline: "center", block: "nearest" });
  }, [section, loaded]);

  if (!settings) {
    return (
      <div className="mx-auto max-w-xl px-4 py-16">
        {loadError ? (
          <Notice
            tone="danger"
            title={t("settings.loadFailed")}
            action={
              <Button size="sm" variant="secondary" onClick={reload}>
                {t("common.retry")}
              </Button>
            }
          >
            {errorText(loadError, t)}
          </Notice>
        ) : (
          <div className="flex justify-center">
            <Spinner size={22} />
          </div>
        )}
      </div>
    );
  }

  const withLimits = (clis ?? []).filter((c) => c.limits.length > 0);
  const visible = SECTIONS.filter(
    (s) =>
      (s !== "usage" || withLimits.length > 0) && (s !== "mcp" || mcp !== null),
  );
  const current = SECTIONS.find((s) => s === section);
  if (!current) return <Navigate to="/settings/providers" replace />;

  const unsaved = new Set(Object.keys(drafts).map(draftSection));

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:py-8">
      <h1 className="mb-4 text-xl font-bold tracking-tight text-[var(--color-fg)] md:mb-6">
        {t("settings.title")}
      </h1>
      <div className="grid gap-6 md:grid-cols-[10.5rem_minmax(0,1fr)] md:gap-8">
        <nav
          ref={tabs}
          aria-label={t("settings.title")}
          className="scrollbar-thin -mx-4 overflow-x-auto border-b border-[var(--color-border)] px-4 md:sticky md:top-20 md:mx-0 md:self-start md:border-b-0 md:px-0"
        >
          <ul className="flex gap-1 md:flex-col md:gap-0.5">
            {visible.map((s) => (
              <li key={s} className="shrink-0">
                <NavLink
                  to={`/settings/${s}`}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2 whitespace-nowrap border-b-2 px-2.5 py-2.5 text-[13px] font-medium transition-colors md:rounded-[var(--radius)] md:border-b-0 md:px-3 md:py-2",
                      isActive
                        ? "border-[var(--color-accent-text)] text-[var(--color-fg)] md:bg-[var(--color-elevated)]"
                        : "border-transparent text-[var(--color-muted)] hover:text-[var(--color-fg)] md:hover:bg-[var(--color-surface-2)]",
                    )
                  }
                >
                  {t(`settings.section.${s}`)}
                  {unsaved.has(s) && (
                    <span
                      role="img"
                      aria-label={t("settings.unsaved")}
                      title={t("settings.unsaved")}
                      className="h-1.5 w-1.5 rounded-full bg-[var(--color-warn)] md:ml-auto"
                    />
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-w-0">
          {current === "providers" && <ProvidersSection settings={settings} />}
          {current === "roles" && <RolesSection settings={settings} />}
          {current === "research" && <ResearchSection settings={settings} />}
          {current === "sources" && <SourcesSection settings={settings} />}
          {current === "mcp" && mcp && <McpSection info={mcp} />}
          {current === "usage" && <UsageSection clis={withLimits} />}
        </div>
      </div>
    </div>
  );
}
