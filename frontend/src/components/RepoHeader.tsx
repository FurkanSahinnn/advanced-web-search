import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";

const LINKS = [
  { to: "/repos", key: "repo.nav.search" },
  { to: "/repos/trending", key: "trending.title" },
  { to: "/repos/collections", key: "repo.collections" },
];

/** Title of a repository page and the way to the other ones. */
export function RepoHeader({
  title,
  description,
}: {
  title: ReactNode;
  description?: ReactNode;
}) {
  const { t } = useLang();
  return (
    <header className="mb-6">
      <h1 className="text-xl font-bold tracking-tight">{title}</h1>
      {description && (
        <p className="mt-1 text-sm text-[var(--color-muted)]">{description}</p>
      )}
      <nav
        aria-label={t("repo.nav")}
        className="mt-4 flex gap-1 border-b border-[var(--color-border)]"
      >
        {LINKS.map(({ to, key }) => (
          <NavLink
            key={to}
            to={to}
            end
            className={({ isActive }) =>
              cn(
                "tap -mb-px inline-flex items-center border-b-2 px-2.5 py-2.5 text-[13px] font-medium",
                isActive
                  ? "border-[var(--color-accent-text)] text-[var(--color-fg)]"
                  : "border-transparent text-[var(--color-muted)] hover:text-[var(--color-fg)]",
              )
            }
          >
            {t(key)}
          </NavLink>
        ))}
      </nav>
    </header>
  );
}

/** A filter field with its label above it. */
export function FilterField({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <label className="min-w-0 text-xs text-[var(--color-muted)]">
      <span className="mb-1 block">{label}</span>
      {children}
    </label>
  );
}
