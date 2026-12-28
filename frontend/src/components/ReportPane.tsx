import type { ComponentProps } from "react";
import type { SourceCheck } from "../lib/evidence";
import type { AskAnswer, SourceOut } from "../lib/types";
import { AskReport } from "./AskReport";
import { ReportView } from "./ReportView";
import { CitationCards, CitationScope } from "./report/citations";

/** The report with its citations and follow-up questions; loaded on demand. */
export function ReportPane({
  sources,
  checks,
  sourceOf,
  onOpenSource,
  ask,
  ...view
}: {
  sources: ReadonlyMap<number, SourceOut>;
  checks: ReadonlyMap<number, SourceCheck>;
  /** Resolves [n] in the report. */
  sourceOf: (n: number) => number | undefined;
  onOpenSource: (sourceId: number) => void;
  /** Null while questions cannot be asked yet. */
  ask: { runId: number; initial?: AskAnswer[]; language?: string } | null;
} & Omit<ComponentProps<typeof ReportView>, "className">) {
  return (
    <CitationCards
      sources={sources}
      checks={checks}
      onOpenSource={onOpenSource}
    >
      <div className="flex h-full min-h-0 flex-col">
        <CitationScope value={sourceOf}>
          <ReportView {...view} className="min-h-0 flex-1" />
        </CitationScope>
        {ask && <AskReport {...ask} />}
      </div>
    </CitationCards>
  );
}
