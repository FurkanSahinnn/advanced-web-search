import { useId } from "react";
import { useLang } from "../lib/i18n";
import type { SearchDepth } from "../lib/types";
import { cn } from "../lib/cn";

const DEPTHS: SearchDepth[] = ["quick", "standard", "deep", "exhaustive"];

export function DepthPicker({
  label,
  value,
  onChange,
}: {
  label: string;
  value: SearchDepth;
  onChange: (depth: SearchDepth) => void;
}) {
  const { t } = useLang();
  const id = useId();
  return (
    <fieldset aria-describedby={`${id}-hint`}>
      <legend className="mb-1.5 text-xs font-medium text-[var(--color-fg)]">
        {label}
      </legend>
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        {DEPTHS.map((d) => (
          <label
            key={d}
            className={cn(
              "flex min-h-9 cursor-pointer items-center justify-center rounded-[var(--radius)] border px-2.5 py-1.5 text-center text-xs font-medium transition-colors has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-[var(--color-accent)]",
              value === d
                ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-fg)]"
                : "border-[var(--color-border)] bg-[var(--color-surface-2)] text-[var(--color-muted)] hover:border-[var(--color-border-strong)] hover:text-[var(--color-fg)]",
            )}
          >
            <input
              type="radio"
              name={id}
              value={d}
              checked={value === d}
              onChange={() => onChange(d)}
              className="sr-only"
            />
            {t(`depth.${d}`)}
          </label>
        ))}
      </div>
      <p
        id={`${id}-hint`}
        className="mt-1.5 text-xs leading-relaxed text-[var(--color-muted)]"
      >
        {t(`depth.${value}.desc`)}
      </p>
    </fieldset>
  );
}

export function toDepth(value: string | null | undefined): SearchDepth {
  return DEPTHS.find((d) => d === value) ?? "quick";
}
