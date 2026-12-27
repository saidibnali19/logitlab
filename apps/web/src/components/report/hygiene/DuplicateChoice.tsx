"use client";

import { useReport } from "@/components/report/ReportProvider";
import type { Hygiene } from "@/lib/report/types";

/** Switches between keeping duplicate rows and removing them, as the engine offers. */
export function DuplicateChoice({
  policy,
}: {
  policy: Hygiene["duplicatePolicy"];
}) {
  const { canChange, refresh, changeChoices } = useReport();
  if (!canChange || policy.switchTo === null) return null;

  const removing = policy.switchTo === "remove";
  return (
    <button
      type="button"
      disabled={refresh.busy}
      onClick={() =>
        void changeChoices((current) => ({
          ...current,
          removeDuplicates: removing,
        }))
      }
      className="btn btn-outline btn-sm mt-4"
    >
      {removing ? "Remove them instead" : "Keep them instead"}
    </button>
  );
}
