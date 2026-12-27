"use client";

import { useId } from "react";

import { useReport } from "@/components/report/ReportProvider";
import type { AnalysisChoices } from "@/lib/report/api";
import type { DataGlance } from "@/lib/report/types";

/** Drops every choice that names a column, so none is left pointing at the new outcome. */
function withoutColumn(
  current: AnalysisChoices,
  name: string,
): AnalysisChoices {
  const keys = (record?: Record<string, string>) =>
    Object.fromEntries(
      Object.entries(record ?? {}).filter(([k]) => k !== name),
    );
  const names = (list?: string[]) => (list ?? []).filter((n) => n !== name);
  return {
    ...current,
    fill: keys(current.fill),
    reference: keys(current.reference),
    exclude: names(current.exclude),
    include: names(current.include),
    spline: names(current.spline),
  };
}

const SELECT =
  "border-line bg-surface text-ink rounded-md border px-2 py-1 text-sm";

/** Picks the outcome column and which of its two values counts as the event. Both lists come from the engine. */
export function OutcomeChoice({ target }: { target: DataGlance["target"] }) {
  const { canChange, refresh, changeChoices } = useReport();
  const columnId = useId();
  const eventId = useId();
  if (!canChange) return null;

  const event = target.events.find((e) => e.isEvent);
  return (
    <div className="mt-4 flex flex-wrap items-end gap-x-6 gap-y-3 text-sm">
      {target.candidates.length > 1 ? (
        <div className="flex flex-col gap-1">
          <label htmlFor={columnId} className="text-ink-muted text-xs">
            Outcome column
          </label>
          <select
            id={columnId}
            value={target.name}
            disabled={refresh.busy}
            onChange={(e) => {
              const name = e.target.value;
              // A new outcome has its own two values, so the old event choice no longer means anything.
              void changeChoices((current) => ({
                ...withoutColumn(current, name),
                target: name,
                event: undefined,
              }));
            }}
            className={SELECT}
          >
            {target.candidates.map((c) => (
              <option key={c.name} value={c.name}>
                {c.label}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      <div className="flex flex-col gap-1">
        <label htmlFor={eventId} className="text-ink-muted text-xs">
          Count as the event
        </label>
        <select
          id={eventId}
          value={event?.level}
          disabled={refresh.busy}
          onChange={(e) => {
            const level = e.target.value;
            void changeChoices((current) => ({ ...current, event: level }));
          }}
          className={SELECT}
        >
          {target.events.map((e) => (
            <option key={e.level} value={e.level}>
              {e.label}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
