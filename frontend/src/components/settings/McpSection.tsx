import { useLang } from "../../lib/i18n";
import type { McpClient, McpInfo } from "../../lib/types";
import { CopyCommand } from "../ui/copy-command";
import { Notice } from "../ui/notice";
import { Group, SectionHeader } from "./shared";

/** How to use this app's research tools from inside a coding agent. */
export function McpSection({ info }: { info: McpInfo }) {
  const { t } = useLang();
  return (
    <div>
      <SectionHeader title={t("mcp.title")} description={t("mcp.intro")} />
      <div className="space-y-4">
        {info.reason ? (
          <Notice
            tone={info.available ? "info" : "warn"}
            title={t(info.available ? "mcp.prerequisite" : "mcp.unavailable")}
          >
            {info.reason}
          </Notice>
        ) : (
          !info.available && <Notice tone="warn">{t("mcp.unavailable")}</Notice>
        )}

        {info.clients.length > 0 && (
          <Group title={t("mcp.connect")} description={t("mcp.connectHint")}>
            <ul className="divide-y divide-[var(--color-border)]">
              {info.clients.map((c) => (
                <li key={c.id} className="py-4 first:pt-0 last:pb-0">
                  <h4 className="mb-2 text-[13px] font-medium text-[var(--color-fg)]">
                    {c.label}
                  </h4>
                  <ClientSetup client={c} />
                </li>
              ))}
            </ul>
          </Group>
        )}

        {info.tools.length > 0 && (
          <Group title={t("mcp.tools")} description={t("mcp.toolsHint")}>
            <dl className="divide-y divide-[var(--color-border)]">
              {info.tools.map((tool) => (
                <div
                  key={tool.name}
                  className="gap-4 py-2.5 first:pt-0 last:pb-0 sm:grid sm:grid-cols-[11rem_minmax(0,1fr)]"
                >
                  <dt className="break-words font-mono text-xs text-[var(--color-fg)]">
                    {tool.name}
                  </dt>
                  <dd className="mt-0.5 text-xs leading-relaxed text-[var(--color-muted)] sm:mt-0">
                    {tool.description}
                  </dd>
                </div>
              ))}
            </dl>
          </Group>
        )}
      </div>
    </div>
  );
}

function ClientSetup({ client: c }: { client: McpClient }) {
  const { t } = useLang();
  return (
    <div className="space-y-3">
      {c.command && (
        <div>
          <p className="mb-1.5 text-xs text-[var(--color-muted)]">
            {t("mcp.runCommand")}
          </p>
          <CopyCommand command={c.command} />
        </div>
      )}
      {c.config_snippet && (
        <div>
          <p className="mb-1.5 text-xs text-[var(--color-muted)]">
            {t(c.command ? "mcp.orConfig" : "mcp.config")}
            {c.config_path_hint && (
              <>
                {" "}
                <code className="break-words font-mono text-[var(--color-fg)]">
                  {c.config_path_hint}
                </code>
              </>
            )}
          </p>
          <CopyCommand
            command={c.config_snippet}
            label={t("mcp.copyConfig", { name: c.label })}
          />
        </div>
      )}
      {!c.command && !c.config_snippet && (
        <p className="text-xs text-[var(--color-muted)]">{t("mcp.noSetup")}</p>
      )}
    </div>
  );
}
