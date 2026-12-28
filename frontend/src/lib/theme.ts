import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
export type ThemePreference = Theme | "system";

// public/theme.js reads the same key before the first paint.
const LS_KEY = "aws.theme";
const systemLight = window.matchMedia("(prefers-color-scheme: light)");

function readPreference(): ThemePreference {
  try {
    const saved = localStorage.getItem(LS_KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  } catch {
    return "system";
  }
}

let preference = readPreference();
const listeners = new Set<() => void>();

function resolve(): Theme {
  if (preference !== "system") return preference;
  return systemLight.matches ? "light" : "dark";
}

function apply() {
  const theme = resolve();
  document.documentElement.dataset.theme = theme;
  document
    .querySelector<HTMLMetaElement>("meta[name=theme-color]")
    ?.setAttribute("content", theme === "light" ? "#ffffff" : "#0a0b0d");
  listeners.forEach((fn) => fn());
}

apply();
systemLight.addEventListener("change", apply);
window.addEventListener("storage", (e) => {
  if (e.key !== LS_KEY && e.key !== null) return;
  preference = readPreference();
  apply();
});

export function setThemePreference(next: ThemePreference) {
  preference = next;
  try {
    if (next === "system") localStorage.removeItem(LS_KEY);
    else localStorage.setItem(LS_KEY, next);
  } catch {
    /* applies to this visit only */
  }
  apply();
}

function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/** What is on screen now. */
export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, resolve);
}

/** What the user picked; "system" follows the computer. */
export function useThemePreference(): ThemePreference {
  return useSyncExternalStore(subscribe, () => preference);
}
