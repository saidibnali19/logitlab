"use client";

import { useId } from "react";

import { useReport } from "@/components/report/ReportProvider";
import type { DataColumn } from "@/lib/report/types";

/** Picks which level the other levels are compared with. The levels on offer come from the engine. */
export function ReferenceChoice({ column }: { column: DataColumn }) {
  const { canChange, refresh, changeChoices } = useReport();
  const id = useId();
  const choices = column.referenceChoices;
  if (!canChange || !choices || !column.levels) return null;

  return (
    <label
      htmlFor={id}
      className="text-ink-muted mt-1.5 flex flex-wrap items-center gap-2 text-xs"
    >
      Compare with
      <select
        id={id}
        value={column.levels[0]}
        disabled={refresh.busy}
        onChange={(event) => {
          const level = event.target.value;
          void changeChoices((current) => ({
            ...current,
            reference: { ...current.reference, [column.name]: level },
          }));
        }}
        className="border-line bg-surface text-ink rounded-md border px-2 py-1 text-xs"
      >
        {choices.map((level) => (
          <option key={level} value={level}>
            {level}
          </option>
        ))}
      </select>
    </label>
  );
}
