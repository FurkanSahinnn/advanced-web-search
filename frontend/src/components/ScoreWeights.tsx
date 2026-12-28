import type { ScoreWeights as Weights } from "../lib/types";
import { useLang } from "../lib/i18n";
import { formatPercent } from "../lib/format";
import { Field } from "./ui/field";
import { Slider } from "./ui/slider";
import { cn } from "../lib/cn";

const KEYS: (keyof Weights)[] = [
  "relevance",
  "authority",
  "recency",
  "citation_impact",
  "evidence",
];

export function ScoreWeights({
  value,
  onChange,
  className,
}: {
  value: Weights;
  onChange: (w: Weights) => void;
  className?: string;
}) {
  const { t, lang } = useLang();
  const total = KEYS.reduce((sum, k) => sum + value[k], 0) || 1;

  return (
    <div className={cn("space-y-4", className)}>
      {KEYS.map((k) => {
        const share = formatPercent(Math.round((value[k] / total) * 100), lang);
        return (
          <Field
            key={k}
            label={
              <span className="flex justify-between">
                {t(`weights.${k}`)}
                <span className="tabular-nums text-[var(--color-muted)]">
                  {share}
                </span>
              </span>
            }
            hint={t(`weights.${k}.desc`)}
          >
            {(props) => (
              <Slider
                {...props}
                min={0}
                max={1}
                step={0.01}
                value={value[k]}
                aria-valuetext={share}
                onChange={(e) =>
                  onChange({ ...value, [k]: parseFloat(e.target.value) })
                }
              />
            )}
          </Field>
        );
      })}
    </div>
  );
}
