"use client";

import { useReport } from "@/components/report/ReportProvider";
import type { Hygiene } from "@/lib/report/types";

/** Switches between keeping unusual values and capping them at the fences, as the engine offers. */
export function OutlierChoice({
  policy,
}: {
  policy: Hygiene["outlierPolicy"];
}) {
  const { canChange, refresh, changeChoices } = useReport();
  if (!canChange || policy.switchTo === null) return null;

  const capping = policy.switchTo === "cap";
  return (
    <button
      type="button"
      disabled={refresh.busy}
      onClick={() =>
        void changeChoices((current) => ({ ...current, capOutliers: capping }))
      }
      className="btn btn-outline btn-sm mt-4"
    >
      {capping ? "Cap them at the fences instead" : "Keep them instead"}
    </button>
  );
}
