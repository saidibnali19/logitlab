"use client";

import { ArrowRight, Database, LoaderCircle, Users } from "lucide-react";
import { useState } from "react";

import { useReport } from "@/components/report/ReportProvider";
import { REFUSED_SAMPLE_URL, SAMPLE_ID, SURVEY_ID } from "@/lib/report/load";

/** The main action: open the prepared example, or the one the engine refuses. */
export function SampleDataButton() {
  const { state, loadExample, loadSample } = useReport();
  // Which example was asked for, so only its button shows the spinner.
  const [asked, setAsked] = useState<string | null>(null);
  const busy = state.status === "loading";
  const loadingSample = busy && state.origin === "sample";

  function open(id: string) {
    setAsked(id);
    void loadExample(id);
  }

  return (
    <div className="flex flex-col items-center gap-4">
      {/* The id is where keyboard focus returns after "Start over". */}
      <button
        id="try-sample"
        type="button"
        onClick={() => open(SAMPLE_ID)}
        disabled={busy}
        aria-busy={loadingSample && asked === SAMPLE_ID}
        className="btn btn-primary btn-lg w-full disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto sm:min-w-80"
      >
        {loadingSample && asked === SAMPLE_ID ? (
          <LoaderCircle className="size-5 animate-spin" aria-hidden="true" />
        ) : (
          <Database className="size-5" aria-hidden="true" />
        )}
        {loadingSample && asked === SAMPLE_ID
          ? "Loading the sample…"
          : "Try with Framingham data"}
        <ArrowRight className="size-5" aria-hidden="true" />
      </button>

      <p className="text-ink-muted text-center text-sm">
        A real, messy dataset: 10-year heart disease risk in Framingham
        participants.
      </p>

      {/* A second, different example: not health-only, and from Kenya. Secondary, so the main path stays one click. */}
      <button
        type="button"
        onClick={() => open(SURVEY_ID)}
        disabled={busy}
        aria-busy={loadingSample && asked === SURVEY_ID}
        className="btn btn-outline w-full disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto sm:min-w-80"
      >
        {loadingSample && asked === SURVEY_ID ? (
          <LoaderCircle className="size-5 animate-spin" aria-hidden="true" />
        ) : (
          <Users className="size-5" aria-hidden="true" />
        )}
        {loadingSample && asked === SURVEY_ID
          ? "Loading the survey…"
          : "Or try a Kenyan survey"}
      </button>
      <p className="text-ink-muted -mt-2 text-center text-sm">
        Who is using contraception? A phone survey of women in Kenya, with
        simpler data.
      </p>

      {/* A failed load must say so; the buttons above stay usable to try again. */}
      {state.status === "error" && state.origin === "sample" ? (
        <p role="alert" className="verdict-card verdict-refuse w-full text-sm">
          {state.error.message}
        </p>
      ) : null}

      {/* What makes it an opinionated tool: it says no. Shown with a real result, not described. */}
      <button
        type="button"
        onClick={() => void loadSample(REFUSED_SAMPLE_URL)}
        disabled={busy}
        className="text-ink-muted hover:text-ink focus-visible:outline-focus rounded-md text-sm underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-4 disabled:cursor-not-allowed disabled:opacity-60"
      >
        See what LogitLab refuses
      </button>
    </div>
  );
}
