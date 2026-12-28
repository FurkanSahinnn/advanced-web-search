import { useLang } from "../lib/i18n";
import { cliLabel } from "../lib/models";
import type { CliProviderStatus } from "../lib/types";
import { CopyCommand } from "./ui/copy-command";

/** What to do about a CLI that cannot be used yet. Null when nothing is wrong. */
export function CliStateHelp({ cli }: { cli: CliProviderStatus }) {
  const { t } = useLang();
  const name = cliLabel(cli.id);
  const text = "text-xs leading-relaxed text-[var(--color-muted)]";
  switch (cli.state) {
    case "not_installed":
      return (
        <div className="space-y-2">
          <p className={text}>{t("cli.help.install", { name })}</p>
          {cli.install_command && <CopyCommand command={cli.install_command} />}
        </div>
      );
    case "signed_out":
      return (
        <div className="space-y-2">
          <p className={text}>{t("cli.help.signIn", { name })}</p>
          {cli.login_command && <CopyCommand command={cli.login_command} />}
          <p className={text}>{t("cli.help.signInNote")}</p>
        </div>
      );
    case "unreachable":
      return <p className={text}>{t("cli.help.unreachable")}</p>;
    case "limit_reached":
      return <p className={text}>{t("cli.help.limit")}</p>;
    case "error":
      return (
        <p className={text}>
          {t("cli.help.error", { name })}
          {cli.error && (
            <span className="mt-1.5 block break-words font-mono text-[11px] text-[var(--color-fg)]">
              {cli.error}
            </span>
          )}
        </p>
      );
    default:
      return null;
  }
}
