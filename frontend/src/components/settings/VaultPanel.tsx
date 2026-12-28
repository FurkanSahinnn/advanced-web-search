import { useState, type FormEvent, type ReactNode } from "react";
import { api } from "../../lib/api";
import { useLang } from "../../lib/i18n";
import { useSettings } from "../../lib/settings-store";
import type { VaultResult, VaultStatus } from "../../lib/types";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Notice } from "../ui/notice";
import { Spinner } from "../ui/spinner";
import { Group, useAction } from "./shared";
import { StateDot } from "./StateDot";

const MIN_PASSWORD = 8;

function PasswordField({
  label,
  hint,
  value,
  onChange,
  isNew,
}: {
  label: string;
  hint?: ReactNode;
  value: string;
  onChange: (v: string) => void;
  isNew?: boolean;
}) {
  return (
    <Field label={label} hint={hint}>
      {(props) => (
        <Input
          {...props}
          type="password"
          required
          value={value}
          onChange={(e) => onChange(e.target.value)}
          autoComplete={isNew ? "new-password" : "current-password"}
        />
      )}
    </Field>
  );
}

/** Create, unlock or manage the encrypted store of API keys. */
export function VaultPanel({ vault }: { vault: VaultStatus }) {
  const { t } = useLang();
  const { reload } = useSettings();
  const { busy, error, setError, run } = useAction();
  const [corrupt, setCorrupt] = useState<string[]>([]);
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [changing, setChanging] = useState(false);

  const act = async (
    call: () => Promise<VaultResult>,
    describe?: (error: string) => string,
  ) => {
    const ok = await run(async () => {
      const r = await call();
      setCorrupt(r.corrupt_entries ?? []);
      if (!r.ok) {
        const why = r.error || t("common.error");
        throw new Error(describe?.(why) ?? why);
      }
      await reload();
    });
    if (ok) {
      setPassword("");
      setRepeat("");
      setChanging(false);
    }
  };

  const onlyWrongPassword = (why: string) =>
    why === "wrong password" ? t("vault.wrongPassword") : why;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (vault.configured && !vault.unlocked)
      return act(() => api.vaultUnlock(password), onlyWrongPassword);
    if (changing) {
      if (repeat.length < MIN_PASSWORD)
        return setError(t("vault.tooShort", { n: MIN_PASSWORD }));
      return act(
        () => api.vaultChangePassword(password, repeat),
        onlyWrongPassword,
      );
    }
    if (password.length < MIN_PASSWORD)
      return setError(t("vault.tooShort", { n: MIN_PASSWORD }));
    if (password !== repeat) return setError(t("vault.mismatch"));
    return act(() => api.vaultSetup(password));
  };

  const reset = () => {
    if (window.confirm(t("vault.resetConfirm"))) void act(api.vaultReset);
  };

  const status = !vault.configured
    ? "new"
    : vault.unlocked
      ? "unlocked"
      : "locked";

  return (
    <Group>
      <div className="flex items-start gap-3">
        <StateDot
          tone={
            status === "unlocked"
              ? "good"
              : status === "locked"
                ? "warn"
                : "off"
          }
          className="mt-1.5"
        />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-[var(--color-fg)]">
            {t(`vault.${status}`)}
          </p>
          <p className="mt-0.5 text-xs leading-relaxed text-[var(--color-muted)]">
            {t(`vault.${status}Hint`)}
          </p>
        </div>
      </div>

      {(status !== "unlocked" || changing) && (
        <form onSubmit={submit} className="mt-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <PasswordField
              label={changing ? t("vault.oldPassword") : t("vault.password")}
              value={password}
              onChange={setPassword}
              isNew={status === "new"}
            />
            {status !== "locked" && (
              <PasswordField
                label={changing ? t("vault.newPassword") : t("vault.repeat")}
                value={repeat}
                onChange={setRepeat}
                isNew
              />
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" type="submit" disabled={busy}>
              {busy && <Spinner size={13} className="text-current!" />}
              {changing
                ? t("vault.change")
                : status === "new"
                  ? t("vault.create")
                  : t("vault.unlock")}
            </Button>
            {changing && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setChanging(false);
                  setError(null);
                }}
              >
                {t("settings.discard")}
              </Button>
            )}
            {status === "locked" && (
              <Button size="sm" variant="ghost" onClick={reset} disabled={busy}>
                {t("vault.reset")}
              </Button>
            )}
          </div>
        </form>
      )}

      {status === "unlocked" && !changing && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => act(api.vaultLock)}
          >
            {t("vault.lock")}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setChanging(true)}>
            {t("vault.change")}
          </Button>
          <Button size="sm" variant="ghost" onClick={reset} disabled={busy}>
            {t("vault.reset")}
          </Button>
        </div>
      )}

      {error && (
        <Notice tone="danger" className="mt-3">
          {error}
        </Notice>
      )}
      {corrupt.length > 0 && (
        <Notice tone="warn" className="mt-3">
          {t("vault.corrupt", { names: corrupt.join(", ") })}
        </Notice>
      )}
    </Group>
  );
}
