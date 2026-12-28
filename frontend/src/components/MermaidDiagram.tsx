import { useEffect, useId, useRef, useState } from "react";
import { useLang } from "../lib/i18n";
import { useTheme } from "../lib/theme";

/** The page's own colours in the names mermaid gives them. */
function themeVariables() {
  const css = getComputedStyle(document.documentElement);
  const color = (name: string) =>
    css.getPropertyValue(`--color-${name}`).trim();
  return {
    background: color("surface"),
    primaryColor: color("elevated"),
    primaryBorderColor: color("border-strong"),
    primaryTextColor: color("fg"),
    secondaryColor: color("accent-soft"),
    tertiaryColor: color("surface-2"),
    lineColor: color("faint"),
    textColor: color("fg"),
    clusterBkg: color("surface-2"),
    clusterBorder: color("border"),
    edgeLabelBackground: color("surface"),
    fontSize: "14px",
  };
}

type Props = {
  /** Mermaid diagram source. */
  chart: string;
  /** What the diagram shows, for those who do not see it. */
  label: string;
  /** Optional stable id prefix (defaults to a generated one). */
  id?: string;
};

/**
 * Renders a Mermaid diagram. `mermaid` is imported DYNAMICALLY so it ships as
 * its own lazy chunk and never bloats the main app bundle. The library is
 * heavy (~hundreds of KB) and only needed on the About page.
 *
 * On render failure we degrade gracefully and show the raw chart source in a
 * <pre> so the page never breaks.
 */
export function MermaidDiagram({ chart, id, label }: Props) {
  const reactId = useId().replace(/[^a-zA-Z0-9]/g, "");
  const renderId = `mermaid-${id ?? reactId}`;
  const containerRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const { t } = useLang();
  const theme = useTheme();

  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        const mermaid = (await import("mermaid")).default;

        mermaid.initialize({
          startOnLoad: false,
          theme: "base",
          // Charts can come from LLM output: no raw HTML, no click handlers.
          securityLevel: "strict",
          fontFamily: "inherit",
          themeVariables: themeVariables(),
          flowchart: {
            curve: "basis",
            htmlLabels: true,
            // Cap each SVG at its own natural width so it never upscales.
            useMaxWidth: true,
            padding: 10,
            nodeSpacing: 30,
            rankSpacing: 40,
          },
        });

        // Unique id per render avoids mermaid's internal cache collisions.
        const { svg } = await mermaid.render(
          `${renderId}-${Math.random().toString(36).slice(2, 8)}`,
          chart,
        );
        if (cancelled) return;
        setError(null);
        if (containerRef.current) {
          containerRef.current.innerHTML = svg;
          const svgEl = containerRef.current.querySelector("svg");
          if (svgEl) {
            // Pin the SVG to its OWN natural width as the upper bound. Mermaid
            // sizes nodes/text for this width; letting it grow past it (e.g.
            // stretching a sparse vertical flowchart to the full card) balloons
            // every node. Below that ceiling it stays fluid so it shrinks to
            // fit narrow screens, with height following the aspect ratio.
            const vb = svgEl.viewBox?.baseVal;
            const naturalWidth =
              vb && vb.width > 0
                ? vb.width
                : parseFloat(svgEl.getAttribute("width") || "0");
            svgEl.removeAttribute("width");
            svgEl.removeAttribute("height");
            svgEl.style.width = "100%";
            svgEl.style.height = "auto";
            if (naturalWidth > 0) {
              svgEl.style.maxWidth = `${Math.ceil(naturalWidth)}px`;
            }
          }
        }
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
      }
    })();

    return () => {
      cancelled = true;
    };
    // Mermaid bakes the colours into the SVG.
  }, [chart, renderId, theme]);

  if (error) {
    return (
      <div className="overflow-x-auto rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface-2)] p-3">
        <p className="mb-2 text-xs text-[var(--color-danger)]">
          {t("diagram.failed")} {error}
        </p>
        <pre className="whitespace-pre text-[11px] leading-snug text-[var(--color-muted)]">
          {chart}
        </pre>
      </div>
    );
  }

  return (
    <div
      role="img"
      aria-label={label}
      className="overflow-x-auto rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
    >
      <div ref={containerRef} className="flex justify-center" />
    </div>
  );
}
