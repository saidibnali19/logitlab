"use client";

import { LoaderCircle, RotateCcw } from "lucide-react";

import { useReport } from "./ReportProvider";

/**
 * Says what a change of choice is doing: re-running, failed, or in force. Shown beside the controls
 * and in the banner, because a failure should appear where the visitor is looking.
 */
export function ChoiceStatus({
  changed = 0,
  showReset = false,
}: {
  /** How many choices differ from the automatic ones, as the engine counted them. */
  changed?: number;
  showReset?: boolean;
}) {
  const { canChange, refresh, changeChoices } = useReport();
  if (!canChange) return null;

  return (
    <div className="flex flex-col gap-2">
      <p
        role="status"
        className="text-ink-muted flex items-center gap-2 text-sm"
      >
        {refresh.busy ? (
          <>
            <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
            Running the analysis again with your change…
          </>
        ) : null}
      </p>

      {refresh.error ? (
        <p role="alert" className="verdict-card verdict-refuse text-sm">
          {refresh.error} The report below is unchanged.
        </p>
      ) : null}

      {showReset && changed > 0 ? (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span className="badge badge-warn">
            {changed} {changed === 1 ? "choice" : "choices"} changed
          </span>
          <span className="text-ink-muted">
            These numbers are not the automatic ones.
          </span>
          <button
            type="button"
            disabled={refresh.busy}
            onClick={() => void changeChoices(() => ({}))}
            className="btn btn-outline btn-sm"
          >
            <RotateCcw className="size-4" aria-hidden="true" />
            Back to the automatic choices
          </button>
        </div>
      ) : null}
    </div>
  );
}
