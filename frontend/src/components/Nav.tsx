import { Link, NavLink } from "react-router-dom";
import {
  Settings as SettingsIcon,
  Languages,
  BookOpen,
  Github,
  Search,
  type LucideIcon,
} from "lucide-react";
import { useLang } from "../lib/i18n";
import { cn } from "../lib/cn";

const LINKS: { to: string; key: string; icon: LucideIcon; end?: boolean }[] = [
  { to: "/", key: "nav.home", icon: Search, end: true },
  { to: "/repos", key: "nav.repos", icon: Github },
  { to: "/settings", key: "nav.settings", icon: SettingsIcon },
  { to: "/about", key: "nav.about", icon: BookOpen },
];

export function Nav() {
  const { t, lang, setLang } = useLang();

  return (
    <header className="sticky top-0 z-40 border-b border-[var(--color-border)] bg-[color-mix(in_srgb,var(--color-bg)_85%,transparent)] backdrop-blur">
      <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-2 px-4 sm:gap-4">
        <Link
          to="/"
          aria-label={t("app.title")}
          className="flex shrink-0 items-center gap-2 rounded-md"
        >
          <img src="/logo.svg" alt="" className="h-8 w-8" />
          <span className="hidden leading-none lg:block">
            <span className="text-sm font-bold tracking-tight text-[var(--color-fg)]">
              {t("app.title")}
            </span>
            <span className="ml-1.5 text-[11px] text-[var(--color-muted)]">
              {t("app.tagline")}
            </span>
          </span>
        </Link>

        <nav
          aria-label={t("nav.main")}
          className="flex items-center gap-1 text-sm sm:ml-2"
        >
          {LINKS.map(({ to, key, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              title={t(key)}
              className={({ isActive }) =>
                cn(
                  "flex h-9 items-center gap-1.5 rounded-md px-2.5 transition-colors md:px-3",
                  isActive
                    ? "bg-[var(--color-surface-2)] text-[var(--color-fg)]"
                    : "text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                )
              }
            >
              <Icon size={15} className="shrink-0" aria-hidden />
              <span className="max-md:sr-only">{t(key)}</span>
            </NavLink>
          ))}
        </nav>

        <div
          role="group"
          aria-label={t("nav.language")}
          className="ml-auto flex shrink-0 items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-0.5 text-xs"
        >
          <Languages
            size={13}
            className="ml-1 text-[var(--color-muted)] max-sm:hidden"
            aria-hidden
          />
          {(["tr", "en"] as const).map((l) => (
            <button
              key={l}
              type="button"
              onClick={() => setLang(l)}
              aria-pressed={lang === l}
              aria-label={t(`lang.${l}`)}
              className={cn(
                "rounded px-2 py-1 font-medium transition-colors",
                lang === l
                  ? "bg-[var(--color-accent)] text-[var(--color-accent-fg)]"
                  : "text-[var(--color-muted)] hover:text-[var(--color-fg)]",
              )}
            >
              {l === "tr" ? "TR" : "EN"}
            </button>
          ))}
        </div>
      </div>
    </header>
  );
}
