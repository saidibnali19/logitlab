"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { analyse, type AnalysisRequest } from "@/lib/report/api";
import {
  loadSampleResult,
  type LoadError,
  type LoadOutcome,
} from "@/lib/report/load";
import {
  isComplete,
  type AnalysisResult,
  type CompleteResult,
} from "@/lib/report/types";

/** A short pause so the loading state is seen, not a flash. */
const MIN_LOADING_MS = 600;

export type ReportError = LoadError;

/** Where a load came from, so the card the visitor used is the one that shows its progress or failure. */
export type Origin = "sample" | "upload";

export type ReportState =
  | { status: "empty" }
  | { status: "loading"; origin: Origin }
  | { status: "ready"; result: AnalysisResult }
  | { status: "error"; error: ReportError; origin: Origin };

type ReportContextValue = {
  state: ReportState;
  /** Loads a pre-computed result: the Framingham sample unless another URL is given. */
  loadSample: (url?: string) => Promise<void>;
  /** Runs the analysis service on an example or an uploaded file (version 2). */
  runAnalysis: (request: AnalysisRequest) => Promise<void>;
  reset: () => void;
};

const ReportContext = createContext<ReportContextValue | null>(null);

export function ReportProvider({ children }: { children: ReactNode }) {
  // Held in memory only: nothing is written to the browser's storage.
  const [state, setState] = useState<ReportState>({ status: "empty" });
  // Each request gets a number, so a slow one can never overwrite a newer choice.
  const latest = useRef(0);

  const run = useCallback(
    async (load: () => Promise<LoadOutcome>, origin: Origin) => {
      const id = ++latest.current;
      setState({ status: "loading", origin });

      const started = performance.now();
      const outcome = await load();
      const remaining = MIN_LOADING_MS - (performance.now() - started);
      if (remaining > 0)
        await new Promise((resolve) => setTimeout(resolve, remaining));

      if (id !== latest.current) return;
      setState(
        outcome.ok
          ? { status: "ready", result: outcome.result }
          : { status: "error", error: outcome.error, origin },
      );
    },
    [],
  );

  const loadSample = useCallback(
    (url?: string) => run(() => loadSampleResult(url), "sample"),
    [run],
  );
  const runAnalysis = useCallback(
    (request: AnalysisRequest) => run(() => analyse(request), "upload"),
    [run],
  );

  const reset = useCallback(() => {
    latest.current += 1;
    setState({ status: "empty" });
  }, []);

  const value = useMemo(
    () => ({ state, loadSample, runAnalysis, reset }),
    [state, loadSample, runAnalysis, reset],
  );

  return (
    <ReportContext.Provider value={value}>{children}</ReportContext.Provider>
  );
}

export function useReport(): ReportContextValue {
  const context = useContext(ReportContext);
  if (context === null) {
    throw new Error("useReport must be used inside <ReportProvider>.");
  }
  return context;
}

/** The result, but only when it is ready and nothing was refused. Otherwise null. */
export function useCompleteResult(): CompleteResult | null {
  const { state } = useReport();
  return state.status === "ready" && isComplete(state.result)
    ? state.result
    : null;
}
