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

import {
  analyse,
  API_ENABLED,
  type AnalysisChoices,
  type AnalysisRequest,
} from "@/lib/report/api";
import {
  SAMPLE_ID,
  loadSampleResult,
  sampleUrl,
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

/** What is needed to run the same data again with a different choice. Held in memory only. */
type Session = {
  base: { sample: string } | { csv: string; filename?: string };
  choices: AnalysisChoices;
};

/** The visitor's choices with the empty ones dropped, so "nothing changed" is easy to see. */
function tidy(choices: AnalysisChoices): AnalysisChoices {
  const kept: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(choices)) {
    if (value === undefined || value === false || value === "") continue;
    if (Array.isArray(value) && value.length === 0) continue;
    if (
      typeof value === "object" &&
      !Array.isArray(value) &&
      Object.keys(value).length === 0
    )
      continue;
    kept[key] = value;
  }
  return kept as AnalysisChoices;
}

type ReportContextValue = {
  state: ReportState;
  /** True when the same data can be run again with a different choice. */
  canChange: boolean;
  /** The choices applied now, as the engine's options. Empty means the automatic ones. */
  choices: AnalysisChoices;
  /** Whether a re-run is under way, and why the last one failed, if it did. */
  refresh: { busy: boolean; error: string | null };
  /** Re-runs the same data with a changed set of choices. The report stays on screen meanwhile. */
  changeChoices: (
    change: (current: AnalysisChoices) => AnalysisChoices,
  ) => Promise<void>;
  /** Loads an example by id, and can re-run it through the service when the choices change. */
  loadExample: (id: string) => Promise<void>;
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
  const [session, setSession] = useState<Session | null>(null);
  const [refresh, setRefresh] = useState<{
    busy: boolean;
    error: string | null;
  }>({ busy: false, error: null });

  const run = useCallback(
    async (load: () => Promise<LoadOutcome>, origin: Origin) => {
      const id = ++latest.current;
      setState({ status: "loading", origin });
      setRefresh({ busy: false, error: null });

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

  const loadExample = useCallback(
    (id: string) => {
      // An example can be re-run through the service, which holds the data.
      setSession(API_ENABLED ? { base: { sample: id }, choices: {} } : null);
      return run(() => loadSampleResult(sampleUrl(id)), "sample");
    },
    [run],
  );
  const loadSample = useCallback(
    (url?: string) => {
      if (url === undefined) return loadExample(SAMPLE_ID);
      // The other results are previews with no data behind them, so they cannot be re-run.
      setSession(null);
      return run(() => loadSampleResult(url), "sample");
    },
    [run, loadExample],
  );
  const runAnalysis = useCallback(
    (request: AnalysisRequest) => {
      const { options, ...base } = request;
      setSession({
        base: base as Session["base"],
        choices: tidy(options ?? {}),
      });
      return run(() => analyse(request), "upload");
    },
    [run],
  );

  const changeChoices = useCallback(
    async (change: (current: AnalysisChoices) => AnalysisChoices) => {
      if (!session) return;
      const choices = tidy(change(session.choices));
      const id = ++latest.current;
      setRefresh({ busy: true, error: null });

      // With nothing changed, the example is the precomputed result: instant, and no service needed.
      const automatic = Object.keys(choices).length === 0;
      const outcome =
        automatic && "sample" in session.base
          ? await loadSampleResult(sampleUrl(session.base.sample))
          : await analyse({
              ...session.base,
              options: choices,
            } as AnalysisRequest);
      if (id !== latest.current) return;

      if (outcome.ok) {
        setSession({ ...session, choices });
        setState({ status: "ready", result: outcome.result });
        setRefresh({ busy: false, error: null });
      } else {
        // The report on screen is still the last good one, so say what went wrong and leave it.
        setRefresh({ busy: false, error: outcome.error.message });
      }
    },
    [session],
  );

  const reset = useCallback(() => {
    latest.current += 1;
    setSession(null);
    setRefresh({ busy: false, error: null });
    setState({ status: "empty" });
  }, []);

  const value = useMemo(
    () => ({
      state,
      canChange: session !== null,
      choices: session?.choices ?? {},
      refresh,
      changeChoices,
      loadExample,
      loadSample,
      runAnalysis,
      reset,
    }),
    [
      state,
      session,
      refresh,
      changeChoices,
      loadExample,
      loadSample,
      runAnalysis,
      reset,
    ],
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
