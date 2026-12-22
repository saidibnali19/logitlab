"use client";

import { API_URL } from "@/lib/report/api";
import { REFUSED_SAMPLE_URL } from "@/lib/report/load";

import { useReport } from "./ReportProvider";

/** A second example with age drawn as a curve, for checking the curve display. Development only. */
const CURVE_PREVIEW_URL = "/samples/contraceptives-curve.result.json";

/** Set when the analysis service runs locally (NEXT_PUBLIC_API_URL=http://localhost:8000). */
const HAS_API = API_URL !== "";

/** A development-only readout of the report state. Renders nothing in production. */
export function StateDebugStrip() {
  const { state, loadSample, runAnalysis, reset } = useReport();

  if (process.env.NODE_ENV !== "development") return null;

  let detail = "";
  if (state.status === "loading") detail = "loading the sample";
  if (state.status === "ready") {
    const { meta } = state.result;
    detail = `${meta.datasetName}, ${meta.rows} rows, ${meta.status}`;
  }
  if (state.status === "error")
    detail = `${state.error.kind}: ${state.error.message}`;

  return (
    <div className="border-line bg-surface text-ink fixed bottom-3 left-3 z-50 max-w-xs rounded-lg border p-3 text-xs shadow-lg print:hidden">
      <p className="font-mono">
        state: <strong>{state.status}</strong>
      </p>
      {detail ? <p className="text-ink/70 mt-1">{detail}</p> : null}
      <div className="mt-2 flex gap-2">
        <button
          type="button"
          onClick={() => void loadSample()}
          className="border-line hover:bg-canvas rounded border px-2 py-1"
        >
          Load sample
        </button>
        <button
          type="button"
          onClick={() => void loadSample(REFUSED_SAMPLE_URL)}
          className="border-line hover:bg-canvas rounded border px-2 py-1"
        >
          Load refusal
        </button>
        <button
          type="button"
          onClick={() => void loadSample(CURVE_PREVIEW_URL)}
          className="border-line hover:bg-canvas rounded border px-2 py-1"
        >
          Load curve
        </button>
        {HAS_API ? (
          <button
            type="button"
            onClick={() =>
              void runAnalysis({
                sample: "contraceptives",
                options: { spline: ["age"] },
              })
            }
            className="border-line hover:bg-canvas rounded border px-2 py-1"
          >
            API: curve
          </button>
        ) : null}
        <button
          type="button"
          onClick={reset}
          className="border-line hover:bg-canvas rounded border px-2 py-1"
        >
          Reset
        </button>
      </div>
    </div>
  );
}
