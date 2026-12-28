import {
  createContext,
  useContext,
  useId,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { cn } from "../../lib/cn";

interface TabsCtx {
  value: string;
  setValue: (v: string) => void;
  id: string;
}
const Ctx = createContext<TabsCtx | null>(null);

export function Tabs({
  value: controlled,
  defaultValue,
  onValueChange,
  children,
  className,
}: {
  value?: string;
  defaultValue?: string;
  onValueChange?: (v: string) => void;
  children: ReactNode;
  className?: string;
}) {
  const id = useId();
  const [internal, setInternal] = useState(defaultValue ?? "");
  const value = controlled ?? internal;
  const setValue = (v: string) => {
    if (controlled === undefined) setInternal(v);
    onValueChange?.(v);
  };
  return (
    <Ctx.Provider value={{ value, setValue, id }}>
      <div className={className}>{children}</div>
    </Ctx.Provider>
  );
}

/** Arrow keys, Home and End move between the tabs and open them. */
function onTabKey(e: KeyboardEvent<HTMLDivElement>) {
  const tabs = [
    ...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=tab]"),
  ];
  const at = tabs.indexOf(e.target as HTMLButtonElement);
  if (at < 0) return;
  const next = {
    ArrowRight: (at + 1) % tabs.length,
    ArrowLeft: (at - 1 + tabs.length) % tabs.length,
    Home: 0,
    End: tabs.length - 1,
  }[e.key];
  if (next === undefined) return;
  e.preventDefault();
  tabs[next].focus();
  tabs[next].click();
}

export function TabsList({
  children,
  label,
  className,
}: {
  children: ReactNode;
  label: string;
  className?: string;
}) {
  return (
    // The focus is on the tabs themselves; their keys arrive here.
    // eslint-disable-next-line jsx-a11y/interactive-supports-focus
    <div
      role="tablist"
      aria-label={label}
      onKeyDown={onTabKey}
      className={cn("flex items-stretch gap-1", className)}
    >
      {children}
    </div>
  );
}

export function TabsTrigger({
  value,
  children,
  className,
}: {
  value: string;
  children: ReactNode;
  className?: string;
}) {
  const ctx = useContext(Ctx);
  const active = ctx?.value === value;
  return (
    <button
      type="button"
      role="tab"
      id={`${ctx?.id}-tab-${value}`}
      aria-selected={active}
      aria-controls={active ? `${ctx?.id}-panel-${value}` : undefined}
      tabIndex={active ? 0 : -1}
      onClick={() => ctx?.setValue(value)}
      className={cn(
        "tap -mb-px inline-flex items-center justify-center gap-1.5 whitespace-nowrap border-b-2 px-2.5 py-2.5 text-[13px] font-medium transition-colors focus-visible:-outline-offset-2",
        active
          ? "border-[var(--color-accent-text)] text-[var(--color-fg)]"
          : "border-transparent text-[var(--color-muted)] hover:text-[var(--color-fg)]",
        className,
      )}
    >
      {children}
    </button>
  );
}

export function TabsContent({
  value,
  children,
  keepMounted = false,
  className,
}: {
  value: string;
  children: ReactNode;
  /** Hide the panel instead of removing it, so it keeps its scroll position. */
  keepMounted?: boolean;
  className?: string;
}) {
  const ctx = useContext(Ctx);
  const active = ctx?.value === value;
  if (!active && !keepMounted) return null;
  return (
    <div
      role="tabpanel"
      id={`${ctx?.id}-panel-${value}`}
      aria-labelledby={`${ctx?.id}-tab-${value}`}
      hidden={!active}
      className={cn(active && className)}
    >
      {children}
    </div>
  );
}
