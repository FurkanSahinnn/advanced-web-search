import { useState } from "react";
import { Check, Github, Save, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import type { SettingsOut } from "../lib/types";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Badge } from "./ui/badge";
import { Spinner } from "./ui/spinner";
import { Card, CardContent, CardHeader, CardTitle } from "./ui/card";

/**
 * GitHub token for repo discovery. Stored in the encrypted vault under the
 * non-cloud name "github" (validation skipped). Works keyless too — this only
 * raises GitHub's rate limits. Requires an unlocked vault to store.
 */
export function GithubTokenCard({
  settings,
  t,
  onChanged,
}: {
  settings: SettingsOut;
  t: (k: string) => string;
  onChanged: () => void;
}) {
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unlocked = settings.vault?.unlocked;

  const save = async () => {
    if (!token.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.setProviderKey("github", token.trim(), false);
      if (!r.ok) setError(r.error || t("common.error"));
      else {
        setToken("");
        onChanged();
      }
    } catch {
      setError(t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    await api.deleteProviderKey("github").catch(() => {});
    setBusy(false);
    onChanged();
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Github size={16} />
          {t("repo.tokenLabel")}
          {settings.github_key_set && (
            <Badge variant="good" className="gap-1">
              <Check size={11} />
            </Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-xs text-[var(--color-muted)]">{t("repo.tokenHint")}</p>
        <div className="flex items-center gap-1.5">
          <Input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && save()}
            placeholder="ghp_…"
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            disabled={!unlocked}
          />
          <Button
            size="icon"
            onClick={save}
            disabled={busy || !unlocked || !token.trim()}
            title="Save"
          >
            {busy ? <Spinner size={15} /> : <Save size={15} />}
          </Button>
          {settings.github_key_set && (
            <Button
              size="icon"
              variant="outline"
              onClick={remove}
              disabled={busy || !unlocked}
              title={t("repo.delete")}
            >
              <Trash2 size={15} />
            </Button>
          )}
        </div>
        {!unlocked && (
          <p className="text-xs text-[var(--color-warn)]">
            {t("settings.vaultLocked")}
          </p>
        )}
        {error && (
          <p className="text-xs text-[var(--color-danger)]">{error}</p>
        )}
      </CardContent>
    </Card>
  );
}
