"use client";

import { useReport } from "@/components/report/ReportProvider";
import type { Imputation } from "@/lib/report/types";

/** Switches how one column's gaps are filled, to the other method the engine offers for it. */
export function FillChoice({ imputation }: { imputation: Imputation }) {
  const { canChange, refresh, changeChoices } = useReport();
  if (!canChange) return null;

  return (
    <button
      type="button"
      disabled={refresh.busy}
      aria-label={`Fill gaps in ${imputation.label} with the ${imputation.switchTo} instead`}
      onClick={() =>
        void changeChoices((current) => ({
          ...current,
          fill: { ...current.fill, [imputation.column]: imputation.switchTo },
        }))
      }
      className="btn btn-outline btn-sm"
    >
      Switch to {imputation.switchTo}
    </button>
  );
}
