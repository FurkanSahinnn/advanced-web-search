import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useLang } from "../lib/i18n";
import { useSettings } from "../lib/settings-store";
import type { SettingsOut } from "../lib/types";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Field } from "./ui/field";
import { Input } from "./ui/input";
import { Spinner } from "./ui/spinner";
import { Group, InlineResult, useAction } from "./settings/shared";

/**
 * GitHub token for repo discovery. Stored in the encrypted vault under the
 * non-cloud name "github" (validation skipped). Works keyless too — this only
 * raises GitHub's rate limits. Requires an unlocked vault to store.
 */
export function GithubTokenCard({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  const { reload } = useSettings();
  const [token, setToken] = useState("");
  const { busy, error, run } = useAction();
  const { unlocked, configured } = settings.vault;

  const save = (event: FormEvent) => {
    event.preventDefault();
    return run(async () => {
      const r = await api.setProviderKey("github", token.trim(), false);
      if (!r.ok) throw new Error(r.error || t("common.error"));
      setToken("");
      await reload();
    });
  };

  const remove = () =>
    run(async () => {
      const r = await api.deleteProviderKey("github");
      if (!r.ok) throw new Error(r.error || t("common.error"));
      await reload();
    });

  return (
    <Group
      title={t("repo.tokenLabel")}
      description={t("repo.tokenHint")}
      aside={
        settings.github_key_set && (
          <Badge variant="good">{t("settings.stored")}</Badge>
        )
      }
    >
      <form onSubmit={save} className="space-y-3">
        <Field
          label={t("repo.token")}
          hint={
            unlocked ? undefined : (
              <>
                {t(configured ? "vault.neededLocked" : "vault.neededForKey")}{" "}
                <Link
                  to="/settings/providers?id=vault"
                  className="font-medium text-[var(--color-accent-text)] underline underline-offset-2"
                >
                  {t("vault.open")}
                </Link>
              </>
            )
          }
        >
          {(props) => (
            <Input
              {...props}
              type="password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="ghp_…"
              autoComplete="off"
              spellCheck={false}
              disabled={!unlocked}
            />
          )}
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            type="submit"
            disabled={busy || !unlocked || !token.trim()}
          >
            {busy && <Spinner size={13} className="text-current!" />}
            {t("settings.save")}
          </Button>
          {settings.github_key_set && unlocked && (
            <Button size="sm" variant="ghost" onClick={remove} disabled={busy}>
              {t("repo.tokenRemove")}
            </Button>
          )}
        </div>
        {error && <InlineResult ok={false} text={error} />}
      </form>
    </Group>
  );
}
