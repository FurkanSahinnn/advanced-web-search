import { useCallback, useEffect, useState } from "react";
import { about } from "./about";
import { common } from "./common";
import { features } from "./features";
import { home } from "./home";
import { type Dict } from "./messages";
import { providers } from "./providers";
import { report } from "./report";
import { repos } from "./repos";
import { research } from "./research";
import { settings } from "./settings";

export type Lang = "tr" | "en";

const LS_KEY = "aws.lang";

const areas = [
  common,
  home,
  research,
  report,
  features,
  repos,
  settings,
  providers,
  about,
];

// Exported for scripts and tests; components use `useLang`.
export const dicts: Record<Lang, Dict> = {
  tr: Object.assign({}, ...areas.map((a) => a.tr)),
  en: Object.assign({}, ...areas.map((a) => a.en)),
};

export type TParams = Record<string, string | number>;
export type T = (key: string, params?: TParams) => string;

export function t(key: string, lang: Lang, params?: TParams): string {
  const text = dicts[lang]?.[key] ?? dicts.tr[key] ?? key;
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (m, name) => String(params[name] ?? m));
}

/** For keys built from a value of the backend, which may be newer than us. */
export function tOr(t: T, key: string, fallback: string): string {
  const text = t(key);
  return text === key ? fallback : text;
}

const listeners = new Set<(l: Lang) => void>();

function readLang(): Lang {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(LS_KEY);
  } catch {
    /* storage can be blocked */
  }
  if (saved === "tr" || saved === "en") return saved;
  const preferred = typeof navigator === "undefined" ? "" : navigator.language;
  return preferred.toLowerCase().startsWith("tr") ? "tr" : "en";
}

function applyToDocument(l: Lang) {
  if (typeof document === "undefined") return;
  document.documentElement.lang = l;
  document.title = `${t("app.title", l)} — ${t("app.tagline", l)}`;
}

// index.html ships with one fixed language; correct it before the first render.
applyToDocument(readLang());

export function useLang(): {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: T;
} {
  const [lang, setLangState] = useState<Lang>(readLang);

  useEffect(() => {
    const handler = (l: Lang) => setLangState(l);
    listeners.add(handler);
    return () => {
      listeners.delete(handler);
    };
  }, []);

  const setLang = useCallback((l: Lang) => {
    try {
      localStorage.setItem(LS_KEY, l);
    } catch {
      /* ignore */
    }
    applyToDocument(l);
    setLangState(l);
    listeners.forEach((fn) => fn(l));
  }, []);

  const translate = useCallback<T>(
    (key, params) => t(key, lang, params),
    [lang],
  );

  return { lang, setLang, t: translate };
}
