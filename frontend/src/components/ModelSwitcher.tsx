import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown } from "lucide-react";
import { errorText } from "../lib/errors";
import { useLang } from "../lib/i18n";
import {
  activeCliStatus,
  activeFor,
  backendValue,
  cliLabel,
  describeModel,
  providerLabel,
  usableBackends,
} from "../lib/models";
import { useModelReadiness } from "../lib/readiness";
import { useSettings } from "../lib/settings-store";
import type { ActiveLLM } from "../lib/types";
import { cn } from "../lib/cn";
import { CliModelPicker } from "./settings/CliModelPicker";
import { StateDot } from "./settings/StateDot";

/** Shows the model research runs on and switches it in place. */
export function ModelSwitcher({ className }: { className?: string }) {
  const { t } = useLang();
  const { settings, clis, save } = useSettings();
  const readiness = useModelReadiness();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    // The button often sits near the bottom of the window.
    panel.current?.scrollIntoView({ block: "nearest" });
    const onPointer = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [open]);

  if (!settings) return null;

  const { active_llm, llm } = settings;
  const current = backendValue(active_llm);
  const options = [
    { value: "auto", label: t("providers.auto"), active: activeFor("auto") },
    ...usableBackends(settings, clis, t),
  ];
  if (!options.some((o) => o.value === current))
    // Picked, but not working at the moment.
    options.push({
      value: current,
      label:
        active_llm.kind === "cli"
          ? cliLabel(active_llm.provider ?? "")
          : active_llm.kind === "custom"
            ? t("providers.custom")
            : providerLabel(active_llm.provider ?? active_llm.kind),
      active: active_llm,
    });

  const cli = activeCliStatus(settings, clis);
  const name =
    llm.mode !== "none" && llm.default_model
      ? describeModel(llm.default_model, clis, t)
      : t("model.choose");

  const pick = async (active: ActiveLLM) => {
    setError(null);
    try {
      await save({ active_llm: active });
    } catch (e) {
      setError(errorText(e, t));
    }
  };

  return (
    // Only listens to what bubbles up from the button and the panel.
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions
    <div
      ref={root}
      className={cn("relative min-w-0", className)}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          e.stopPropagation();
          setOpen(false);
          trigger.current?.focus();
        }
      }}
      onBlur={(e) => {
        const to = e.relatedTarget as Node | null;
        if (to && !e.currentTarget.contains(to)) setOpen(false);
      }}
    >
      <button
        ref={trigger}
        type="button"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        aria-label={t("model.switchLabel", { model: name })}
        onClick={() => setOpen((o) => !o)}
        className="flex h-10 max-w-full items-center gap-2 rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface-2)] px-3 text-xs font-medium text-[var(--color-fg)] transition-colors hover:border-[var(--color-border-strong)]"
      >
        <StateDot tone={readiness.usable ? "good" : "warn"} />
        <span className="min-w-0 truncate">{name}</span>
        <ChevronDown
          size={14}
          className={cn(
            "shrink-0 text-[var(--color-muted)] transition-transform",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>

      {open && (
        <div
          ref={panel}
          id={panelId}
          role="dialog"
          aria-label={t("model.switchTitle")}
          className="animate-in absolute scroll-mb-4 left-0 top-full z-30 mt-1.5 w-[min(22rem,calc(100vw-3.5rem))] rounded-[var(--radius)] border border-[var(--color-border-strong)] bg-[var(--color-elevated)] p-2 shadow-2xl"
        >
          <fieldset>
            <legend className="px-2 pb-1.5 pt-1 text-xs text-[var(--color-muted)]">
              {t("model.switchTitle")}
            </legend>
            {options.map((o) => (
              <label
                key={o.value}
                className={cn(
                  "flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-2 text-[13px] text-[var(--color-fg)] hover:bg-[var(--color-surface-2)]",
                  o.value === current && "bg-[var(--color-surface-2)]",
                )}
              >
                <input
                  type="radio"
                  name={panelId}
                  // The panel opens on request; focus belongs on the choice.
                  // eslint-disable-next-line jsx-a11y/no-autofocus
                  autoFocus={o.value === current}
                  checked={o.value === current}
                  onChange={() => pick(o.active)}
                  className="h-4 w-4 shrink-0 accent-[var(--color-accent)]"
                />
                <span className="min-w-0 flex-1 truncate">{o.label}</span>
                {o.value === "auto" && (
                  <span className="shrink-0 text-[11px] text-[var(--color-muted)]">
                    {t("providers.autoShort")}
                  </span>
                )}
              </label>
            ))}
          </fieldset>
          {cli && cli.models.length > 0 && (
            <div className="mt-2 border-t border-[var(--color-border-strong)] px-2 pb-1 pt-3">
              <CliModelPicker
                stacked
                status={cli}
                value={active_llm}
                allowOther={false}
                onChange={(c) =>
                  pick(activeFor("cli", cli.id, c.model, c.effort))
                }
              />
            </div>
          )}
          {error && (
            <p
              role="alert"
              className="px-2 pt-2 text-xs text-[var(--color-danger)]"
            >
              {error}
            </p>
          )}
          <Link
            to="/settings/providers"
            className="mt-1 block rounded-md px-2 py-2 text-xs font-medium text-[var(--color-accent-text)] hover:bg-[var(--color-surface-2)]"
          >
            {t("model.allSettings")}
          </Link>
        </div>
      )}
    </div>
  );
}
