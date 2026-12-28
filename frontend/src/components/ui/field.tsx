import { useId, type ReactNode } from "react";
import { cn } from "../../lib/cn";

/** Label + control + hint, with the ids wired up for the control. */
export function Field({
  label,
  hint,
  className,
  children,
}: {
  label: ReactNode;
  hint?: ReactNode;
  className?: string;
  children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className={cn("min-w-0", className)}>
      <label
        htmlFor={id}
        className="mb-1.5 block text-xs font-medium text-[var(--color-fg)]"
      >
        {label}
      </label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && (
        <p
          id={`${id}-hint`}
          className="mt-1.5 text-xs leading-relaxed text-[var(--color-muted)]"
        >
          {hint}
        </p>
      )}
    </div>
  );
}

/** Label and hint on the left, a checkbox on the right; the row is the target. */
export function CheckboxRow({
  label,
  hint,
  checked,
  onChange,
  disabled,
}: {
  label: ReactNode;
  hint?: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <label className="flex cursor-pointer items-start justify-between gap-4">
      <span className="min-w-0">
        <span className="block text-sm text-[var(--color-fg)]">{label}</span>
        {hint && (
          <span
            id={id}
            className="mt-0.5 block text-xs leading-relaxed text-[var(--color-muted)]"
          >
            {hint}
          </span>
        )}
      </span>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        aria-describedby={hint ? id : undefined}
        className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--color-accent)]"
      />
    </label>
  );
}
