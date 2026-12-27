import { DuplicateChoice } from "@/components/report/hygiene/DuplicateChoice";
import { formatInt } from "@/lib/format";
import type { Hygiene } from "@/lib/report/types";

/** Identical rows are counted and kept unless the visitor chooses otherwise. Hidden when there are none. */
export function DuplicateCard({
  policy,
}: {
  policy: Hygiene["duplicatePolicy"];
}) {
  if (policy.found === 0) return null;
  return (
    <div className="card">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-lg font-semibold">Duplicate rows</h3>
        <span className="badge badge-brand">
          {policy.action === "removed" ? "Removed" : "All kept"}
        </span>
      </div>
      <p className="text-ink-muted mt-1 text-sm">
        {formatInt(policy.found)} rows
        {policy.action === "removed" ? " repeated" : " repeat"} another row
        exactly.
      </p>
      <p className="mt-4 text-sm">{policy.reason}</p>
      {/* Present only when the analysis service is on and the engine offers the other choice. */}
      <DuplicateChoice policy={policy} />
    </div>
  );
}
