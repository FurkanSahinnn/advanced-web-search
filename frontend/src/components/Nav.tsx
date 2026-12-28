import { Link, NavLink } from "react-router-dom";
import {
  Settings as SettingsIcon,
  CircleHelp,
  Github,
  Monitor,
  Moon,
  Search,
  Sun,
  type LucideIcon,
} from "lucide-react";
import { useLang } from "../lib/i18n";
import {
  setThemePreference,
  useThemePreference,
  type ThemePreference,
} from "../lib/theme";
import { cn } from "../lib/cn";

const LINKS: { to: string; key: string; icon: LucideIcon; end?: boolean }[] = [
  { to: "/", key: "nav.home", icon: Search, end: true },
  { to: "/repos", key: "nav.repos", icon: Github },
  { to: "/settings", key: "nav.settings", icon: SettingsIcon },
  { to: "/about", key: "nav.about", icon: CircleHelp },
];

export function Nav() {
  const { t, lang, setLang } = useLang();

  return (
    <header className="sticky top-0 z-40 h-[var(--nav-h)] border-b border-[var(--color-border)] bg-[color-mix(in_srgb,var(--color-bg)_85%,transparent)] backdrop-blur">
      <div className="mx-auto flex h-full max-w-[1600px] items-center gap-2 px-4 sm:gap-4">
        <Link
          to="/"
          aria-label={t("app.title")}
          className="tap flex shrink-0 items-center gap-2 rounded-md"
        >
          <img src="/logo.svg" alt="" className="h-8 w-8" />
          <span className="text-sm font-bold tracking-tight text-[var(--color-fg)] md:max-lg:hidden">
            {t("app.title")}
          </span>
        </Link>

        <nav
          aria-label={t("nav.main")}
          className="ml-2 flex items-center gap-1 text-sm max-md:hidden"
        >
          {LINKS.map(({ to, key, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "tap flex h-9 items-center gap-1.5 rounded-md px-3 transition-colors",
                  isActive
                    ? "bg-[var(--color-elevated)] text-[var(--color-fg)]"
                    : "text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                )
              }
            >
              <Icon size={15} className="shrink-0" aria-hidden />
              {t(key)}
            </NavLink>
          ))}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          <ThemeToggle />
          <div
            role="group"
            aria-label={t("nav.language")}
            className="flex items-center rounded-md border border-[var(--color-border)] text-xs"
          >
            {(["tr", "en"] as const).map((l) => (
              <button
                key={l}
                type="button"
                onClick={() => setLang(l)}
                aria-pressed={lang === l}
                aria-label={t(`lang.${l}`)}
                className={cn(
                  "tap h-8 min-w-9 rounded-[5px] px-2 font-medium transition-colors",
                  lang === l
                    ? "bg-[var(--color-elevated)] text-[var(--color-fg)]"
                    : "text-[var(--color-muted)] hover:text-[var(--color-fg)]",
                )}
              >
                {l.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
      </div>
    </header>
  );
}

const THEMES: { value: ThemePreference; icon: LucideIcon }[] = [
  { value: "system", icon: Monitor },
  { value: "light", icon: Sun },
  { value: "dark", icon: Moon },
];

/** Steps through system, light and dark. */
function ThemeToggle() {
  const { t } = useLang();
  const pref = useThemePreference();
  const at = THEMES.findIndex((x) => x.value === pref);
  const next = THEMES[(at + 1) % THEMES.length].value;
  const Icon = THEMES[at].icon;
  const label = t("theme.toggle", {
    current: t(`theme.${pref}`),
    next: t(`theme.${next}`),
  });
  return (
    <button
      type="button"
      onClick={() => setThemePreference(next)}
      aria-label={label}
      title={label}
      className="tap inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--color-muted)] transition-colors hover:bg-[var(--color-surface-2)] hover:text-[var(--color-fg)]"
    >
      <Icon size={16} aria-hidden />
    </button>
  );
}

/** The same links at the bottom of a phone, within reach of a thumb. */
export function TabBar() {
  const { t } = useLang();
  return (
    <nav
      aria-label={t("nav.main")}
      className="fixed inset-x-0 bottom-0 z-40 border-t border-[var(--color-border)] bg-[var(--color-surface)] pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      <ul className="grid h-[calc(3.5rem-1px)] grid-cols-4">
        {LINKS.map(({ to, key, icon: Icon, end }) => (
          <li key={to} className="min-w-0">
            <NavLink
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "flex h-full flex-col items-center justify-center gap-1 text-[11px] font-medium focus-visible:-outline-offset-2",
                  isActive
                    ? "text-[var(--color-accent-text)]"
                    : "text-[var(--color-muted)]",
                )
              }
            >
              <Icon size={18} aria-hidden />
              <span className="max-w-full truncate px-1">{t(key)}</span>
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
