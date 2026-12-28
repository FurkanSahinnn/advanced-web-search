import { cn } from "../../lib/cn";
import { useState } from "react";
import { effortLabel, findCliModel } from "../../lib/models";
import { useLang } from "../../lib/i18n";
import type { CliModelInfo, CliProviderStatus } from "../../lib/types";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";

const OTHER = "__other__";

export interface CliChoice {
  model: string | null;
  effort: string | null;
}

/** Models as <option>s, grouped by upstream provider when the ids name one. */
export function CliModelOptions({ models }: { models: CliModelInfo[] }) {
  const groups = new Map<string, CliModelInfo[]>();
  for (const m of models) {
    const slash = m.id.indexOf("/");
    const name = slash > 0 ? m.id.slice(0, slash) : "";
    groups.set(name, [...(groups.get(name) ?? []), m]);
  }
  return [...groups].map(([name, items]) => {
    const options = items.map((m) => (
      <option key={m.id} value={m.id}>
        {m.label || m.id}
      </option>
    ));
    return name ? (
      <optgroup key={name} label={name}>
        {options}
      </optgroup>
    ) : (
      options
    );
  });
}

/** Model and, when the model reports any, effort of one CLI. */
export function CliModelPicker({
  stacked = false,
  status,
  value,
  onChange,
  allowOther = true,
}: {
  /** One column, for narrow panels. */
  stacked?: boolean;
  status: CliProviderStatus;
  value: CliChoice;
  onChange: (next: CliChoice) => void;
  /** Offer typing a model name; off where every change is saved at once. */
  allowOther?: boolean;
}) {
  const { t } = useLang();
  const known = findCliModel(status, value.model);
  const [typing, setTyping] = useState(false);
  const unknown = value.model !== null && !known;
  const other = allowOther && (typing || unknown);
  const fallback = findCliModel(status, null);
  const efforts = other ? [] : (known?.efforts ?? []);

  const pick = (model: string | null) => {
    const next = findCliModel(status, model);
    onChange({
      model,
      // Levels differ between models; keep the choice only where it exists.
      effort:
        value.effort && next?.efforts.includes(value.effort)
          ? value.effort
          : null,
    });
  };

  return (
    <div className={cn("grid gap-3", !stacked && "sm:grid-cols-2")}>
      <div className="space-y-2">
        <Field label={t("model.label")}>
          {(props) => (
            <Select
              {...props}
              value={other ? OTHER : (value.model ?? "")}
              onChange={(e) => {
                const v = e.target.value;
                setTyping(v === OTHER);
                if (v !== OTHER) pick(v || null);
              }}
            >
              <option value="">
                {fallback
                  ? t("model.defaultNamed", {
                      model: fallback.label || fallback.id,
                    })
                  : t("model.cliChooses")}
              </option>
              <CliModelOptions models={status.models} />
              {allowOther ? (
                <option value={OTHER}>{t("model.other")}</option>
              ) : (
                unknown && (
                  <option value={value.model ?? ""}>{value.model}</option>
                )
              )}
            </Select>
          )}
        </Field>
        {other && (
          <Input
            aria-label={t("model.otherLabel")}
            placeholder={t("model.otherPlaceholder")}
            value={value.model ?? ""}
            autoFocus={typing}
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            className="font-mono text-xs!"
            onChange={(e) =>
              onChange({ model: e.target.value.trim() || null, effort: null })
            }
          />
        )}
      </div>
      {efforts.length > 0 && (
        <Field label={t("model.effort")}>
          {(props) => (
            <Select
              {...props}
              value={value.effort ?? ""}
              onChange={(e) =>
                onChange({ ...value, effort: e.target.value || null })
              }
            >
              <option value="">
                {known?.default_effort
                  ? t("model.defaultNamed", {
                      model: effortLabel(known.default_effort, t),
                    })
                  : t("model.effortDefault")}
              </option>
              {efforts.map((e) => (
                <option key={e} value={e}>
                  {effortLabel(e, t)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
    </div>
  );
}
