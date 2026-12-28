import { useLang } from "../../lib/i18n";
import { useDraft, useSettings } from "../../lib/settings-store";
import type { SettingsOut } from "../../lib/types";
import { DepthPicker, toDepth } from "../DepthPicker";
import { ScoreWeights } from "../ScoreWeights";
import { Button } from "../ui/button";
import { CheckboxRow, Field } from "../ui/field";
import { Slider } from "../ui/slider";
import {
  Group,
  InlineResult,
  SaveBar,
  SectionHeader,
  useAction,
} from "./shared";

export function ResearchSection({ settings }: { settings: SettingsOut }) {
  const { t } = useLang();
  const { save } = useSettings();
  const reset = useAction();
  const draft = useDraft("research", {
    depth: toDepth(settings.depth),
    require_approval: settings.require_approval,
    keep_threshold: settings.keep_threshold,
    weights: settings.weights,
  });
  const { depth, require_approval, keep_threshold, weights } = draft.value;

  const onSave = async () => {
    const sent = draft.changes;
    await save(sent);
    draft.clear(sent);
  };

  const onReset = () =>
    reset.run(async () => {
      await save({
        depth: null,
        require_approval: null,
        keep_threshold: null,
        weights: null,
      });
      draft.clear();
    });

  return (
    <div>
      <SectionHeader
        title={t("settings.section.research")}
        description={t("research.settingsIntro")}
      />
      <div className="space-y-4">
        <Group>
          <div className="space-y-5">
            <DepthPicker
              label={t("research.defaultDepth")}
              value={depth}
              onChange={(d) => draft.set({ depth: d })}
            />
            <div className="border-t border-[var(--color-border)] pt-4">
              <CheckboxRow
                label={t("settings.requireApproval")}
                hint={t("settings.requireApproval.desc")}
                checked={require_approval}
                onChange={(v) => draft.set({ require_approval: v })}
              />
            </div>
          </div>
        </Group>

        <Group
          title={t("settings.weights")}
          description={t("settings.weightsHint")}
        >
          <div className="space-y-5">
            <ScoreWeights
              value={weights}
              onChange={(w) => draft.set({ weights: w })}
            />
            <div className="border-t border-[var(--color-border)] pt-4">
              <Field
                label={
                  <span className="flex justify-between">
                    {t("settings.keepThreshold")}
                    <span className="tabular-nums text-[var(--color-muted)]">
                      {keep_threshold.toFixed(2)}
                    </span>
                  </span>
                }
                hint={t("settings.keepThreshold.desc")}
              >
                {(props) => (
                  <Slider
                    {...props}
                    min={0}
                    max={1}
                    step={0.01}
                    value={keep_threshold}
                    onChange={(e) =>
                      draft.set({ keep_threshold: parseFloat(e.target.value) })
                    }
                  />
                )}
              </Field>
            </div>
          </div>
        </Group>

        <SaveBar
          dirty={draft.dirty}
          onSave={onSave}
          onDiscard={draft.clear}
          extra={
            <Button
              size="sm"
              variant="ghost"
              onClick={onReset}
              disabled={reset.busy}
            >
              {t("settings.resetDefaults")}
            </Button>
          }
        />
        {reset.error && <InlineResult ok={false} text={reset.error} />}
      </div>
    </div>
  );
}
