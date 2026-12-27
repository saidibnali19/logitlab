"use client";

import { useReport } from "@/components/report/ReportProvider";
import type { AnalysisChoices } from "@/lib/report/api";
import type { RemedyColumn, RemedyOption } from "@/lib/report/types";

/** Adds a column to a list of choices, or takes it out, as the engine says. */
function setIn(current: AnalysisChoices, entry: RemedyColumn): AnalysisChoices {
  const others = (current[entry.option] ?? []).filter(
    (c) => c !== entry.column,
  );
  return {
    ...current,
    [entry.option]: entry.set ? [...others, entry.column] : others,
  };
}

/** One control per column the engine says a remedy can be switched for. Advice-only remedies show nothing. */
export function RemedyChoice({ remedy }: { remedy: RemedyOption }) {
  const { canChange, refresh, changeChoices } = useReport();
  if (!canChange || remedy.columns.length === 0) return null;

  return (
    <ul className="mt-2 flex flex-wrap gap-2">
      {remedy.columns.map((entry) => (
        <li key={`${entry.option}:${entry.column}:${entry.set}`}>
          {entry.applied ? (
            <span className="badge badge-pass">{entry.action}</span>
          ) : (
            <button
              type="button"
              disabled={refresh.busy}
              onClick={() =>
                void changeChoices((current) => setIn(current, entry))
              }
              className="btn btn-outline btn-sm"
            >
              {entry.action}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
