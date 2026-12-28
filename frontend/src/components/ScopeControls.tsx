import { useId, useLayoutEffect, useState } from "react";
import { flushSync } from "react-dom";
import { ChevronRight, X } from "lucide-react";
import { useLang } from "../lib/i18n";
import {
  NO_SCOPE,
  parseDomain,
  runScope,
  scopeParts,
  scopeProblem,
} from "../lib/scope";
import type { ResearchScope, RunOut } from "../lib/types";
import { Button } from "./ui/button";
import { Field } from "./ui/field";
import { Input } from "./ui/input";
import { cn } from "../lib/cn";

const KINDS = ["both", "web", "academic"] as const;

/** Where and when to search; folded away because most questions need no limits. */
export function ScopeControls({
  value,
  onChange,
  onValidChange,
}: {
  value: ResearchScope;
  onChange: (scope: ResearchScope) => void;
  /** False while something is typed that is not part of the scope. */
  onValidChange: (valid: boolean) => void;
}) {
  const { t, lang } = useLang();
  const id = useId();
  const [expanded, setExpanded] = useState(false);
  // What was typed but is not in a list, usually because it is no domain.
  const [include, setInclude] = useState("");
  const [exclude, setExclude] = useState("");
  const set = (patch: Partial<ResearchScope>) =>
    onChange({ ...value, ...patch });
  const parts = scopeParts(value, lang, t);
  const problem = scopeProblem(value);
  const valid = !problem && !include && !exclude;
  // Before paint, so that a click right after leaving a field sees it.
  useLayoutEffect(() => onValidChange(valid), [valid, onValidChange]);
  // What is wrong must not be folded away.
  const open = expanded || !valid;
  const kind = value.kinds.length === 1 ? value.kinds[0] : "both";

  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setExpanded(!open)}
        className="flex min-h-9 w-full items-center gap-2 rounded-md text-left text-sm text-[var(--color-fg)]"
      >
        <ChevronRight
          size={14}
          aria-hidden
          className={cn(
            "shrink-0 text-[var(--color-muted)] transition-transform",
            open && "rotate-90",
          )}
        />
        <span className="shrink-0">{t("scope.title")}</span>
        <span className="min-w-0 flex-1 truncate text-right text-xs text-[var(--color-muted)]">
          {parts.join(" · ") || t("scope.everything")}
        </span>
      </button>

      {open && (
        <div id={id} className="space-y-4 pb-1 pl-[22px] pt-3">
          <fieldset>
            <legend className="mb-1.5 text-xs font-medium text-[var(--color-fg)]">
              {t("scope.kinds")}
            </legend>
            <div className="grid gap-1.5 sm:grid-cols-3">
              {KINDS.map((k) => (
                <label
                  key={k}
                  className={cn(
                    "flex min-h-9 cursor-pointer items-center justify-center rounded-[var(--radius)] border px-2.5 py-1.5 text-center text-xs font-medium transition-colors has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-[var(--color-accent)]",
                    kind === k
                      ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-fg)]"
                      : "border-[var(--color-border)] bg-[var(--color-surface-2)] text-[var(--color-muted)] hover:border-[var(--color-border-strong)] hover:text-[var(--color-fg)]",
                  )}
                >
                  <input
                    type="radio"
                    name={`${id}-kind`}
                    checked={kind === k}
                    onChange={() => set({ kinds: k === "both" ? [] : [k] })}
                    className="sr-only"
                  />
                  {t(`scope.kind.${k}`)}
                </label>
              ))}
            </div>
          </fieldset>

          <DomainList
            label={t("scope.include")}
            domains={value.include_domains}
            other={value.exclude_domains}
            text={include}
            onText={setInclude}
            onChange={(include_domains) => set({ include_domains })}
          />
          <DomainList
            label={t("scope.exclude")}
            domains={value.exclude_domains}
            other={value.include_domains}
            text={exclude}
            onText={setExclude}
            onChange={(exclude_domains) => set({ exclude_domains })}
          />

          <div className="grid grid-cols-2 gap-3">
            <Field label={t("scope.since")}>
              {(props) => (
                <Input
                  {...props}
                  type="date"
                  value={value.since ?? ""}
                  max={value.until ?? undefined}
                  onChange={(e) => set({ since: e.target.value || null })}
                  className="text-xs!"
                />
              )}
            </Field>
            <Field label={t("scope.until")}>
              {(props) => (
                <Input
                  {...props}
                  type="date"
                  value={value.until ?? ""}
                  min={value.since ?? undefined}
                  onChange={(e) => set({ until: e.target.value || null })}
                  className="text-xs!"
                />
              )}
            </Field>
          </div>

          <p className="text-xs leading-relaxed text-[var(--color-muted)]">
            {t("scope.undated")}
          </p>

          {problem && <Problem>{t(problem)}</Problem>}
          {parts.length > 0 && (
            <Button
              variant="ghost"
              size="sm"
              className="-ml-3"
              onClick={() => onChange(NO_SCOPE)}
            >
              {t("scope.clear")}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function Problem({ id, children }: { id?: string; children: string }) {
  return (
    <p id={id} role="alert" className="text-xs text-[var(--color-danger)]">
      {children}
    </p>
  );
}

/** Domains as chips; Enter, a comma, a space or leaving the field adds one. */
function DomainList({
  label,
  domains,
  other,
  text,
  onText,
  onChange,
}: {
  label: string;
  domains: string[];
  other: string[];
  text: string;
  onText: (text: string) => void;
  onChange: (domains: string[]) => void;
}) {
  const { t } = useLang();
  const id = useId();
  const [error, setError] = useState<string | null>(null);

  const add = (raw: string) => {
    const words = raw.split(/[\s,;]+/).filter(Boolean);
    const next = [...domains];
    const rejected: string[] = [];
    let problem: string | null = null;
    for (const word of words) {
      const domain = parseDomain(word);
      if (!domain) problem = t("scope.badDomain", { text: word });
      else if (other.includes(domain)) problem = t("scope.inOther", { domain });
      else {
        if (!next.includes(domain)) next.push(domain);
        continue;
      }
      rejected.push(word);
    }
    onText(rejected.join(" "));
    setError(problem);
    if (next.length > domains.length) onChange(next);
  };

  // Adding moves everything below, so a click that takes the focus away has to
  // reach its target first. It still has to find the new entry in the scope.
  const addOnLeaving = () => {
    if (!text.trim()) return;
    const commit = () => {
      window.clearTimeout(timer);
      window.removeEventListener("click", commit, true);
      flushSync(() => add(text));
    };
    const timer = window.setTimeout(commit, 1000);
    window.addEventListener("click", commit, true);
  };

  return (
    <div>
      <label
        htmlFor={id}
        className="mb-1.5 block text-xs font-medium text-[var(--color-fg)]"
      >
        {label}
      </label>
      {domains.length > 0 && (
        <ul className="mb-2 flex flex-wrap gap-1.5">
          {domains.map((d) => (
            <li
              key={d}
              className="flex max-w-full items-center rounded-[var(--radius)] border border-[var(--color-border-strong)] bg-[var(--color-surface-2)] pl-2.5 text-xs text-[var(--color-fg)]"
            >
              <span className="min-w-0 truncate">{d}</span>
              <button
                type="button"
                aria-label={t("scope.remove", { domain: d })}
                onClick={() => onChange(domains.filter((x) => x !== d))}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--color-muted)] hover:text-[var(--color-fg)]"
              >
                <X size={13} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <Input
        id={id}
        value={text}
        placeholder={t("scope.domainPlaceholder")}
        spellCheck={false}
        autoCapitalize="off"
        autoCorrect="off"
        inputMode="url"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => {
          setError(null);
          // A separator, typed or pasted, ends an entry.
          if (/[\s,;]/.test(e.target.value.trimStart())) add(e.target.value);
          else onText(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add(text);
          } else if (e.key === "Tab") add(text);
          else if (e.key === "Backspace" && !text && domains.length > 0)
            onChange(domains.slice(0, -1));
        }}
        onBlur={addOnLeaving}
        className="text-[13px]!"
      />
      {error && (
        <div className="mt-1.5">
          <Problem id={`${id}-error`}>{error}</Problem>
        </div>
      )}
    </div>
  );
}

/** The limits a run was started with; nothing when there are none. */
export function RunScope({
  config,
  className,
}: {
  config: RunOut["config"];
  className?: string;
}) {
  const { t, lang } = useLang();
  const parts = scopeParts(runScope(config), lang, t);
  if (parts.length === 0) return null;
  return (
    <p className={cn("text-xs text-[var(--color-muted)]", className)}>
      <span className="font-medium text-[var(--color-fg)]">
        {t("scope.title")}:
      </span>{" "}
      {parts.join(" · ")}
    </p>
  );
}
