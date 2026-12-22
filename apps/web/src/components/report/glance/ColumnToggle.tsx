"use client";

import { useReport } from "@/components/report/ReportProvider";
import type { DataColumn } from "@/lib/report/types";

/**
 * Leaves a predictor out of the model, or puts a set-aside column back. What is allowed comes from the
 * engine (`toggle`); a column it cannot use, such as an ID, has none and shows nothing.
 */
export function ColumnToggle({ column }: { column: DataColumn }) {
  const { canChange, refresh, changeChoices } = useReport();
  if (!canChange || column.toggle === null) return null;

  const leaving = column.toggle === "exclude";

  function apply() {
    void changeChoices((current) => {
      const exclude = new Set(current.exclude ?? []);
      const include = new Set(current.include ?? []);
      if (leaving) exclude.add(column.name);
      // The engine set this one aside by its own rule, so it is put back with `include`.
      // One the visitor left out comes back simply by no longer being excluded.
      else if (column.roleSource === "auto") include.add(column.name);
      else exclude.delete(column.name);
      return { ...current, exclude: [...exclude], include: [...include] };
    });
  }

  return (
    <button
      type="button"
      onClick={apply}
      disabled={refresh.busy}
      aria-label={`${leaving ? "Leave out" : "Put back"} ${column.label}`}
      className="btn btn-outline btn-sm"
    >
      {leaving ? "Leave out" : "Put back"}
    </button>
  );
}
