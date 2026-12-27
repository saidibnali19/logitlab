"use client";

import { CloudUpload, LoaderCircle, RotateCw } from "lucide-react";
import { useCallback, useEffect, useId, useState, type DragEvent } from "react";

import { useReport } from "@/components/report/ReportProvider";
import { fetchServiceOptions, type ServiceOptions } from "@/lib/report/api";
import { readFileText } from "@/lib/read-file";

type Service =
  | { status: "waking" }
  | { status: "ready"; limits: ServiceOptions["limits"] }
  | { status: "unavailable" };

/** Whole megabytes read better than bytes, and the number still comes from the service. */
function megabytes(bytes: number): string {
  return `${bytes / 1_000_000} MB`;
}

/**
 * Lets a visitor analyse their own CSV. The analysis service sleeps when idle, so the card asks it
 * to wake as soon as the page opens and says so while it waits. Every limit shown comes from the service.
 */
export function UploadCard() {
  const { state, runAnalysis } = useReport();
  const [service, setService] = useState<Service>({ status: "waking" });
  const [problem, setProblem] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputId = useId();
  const noteId = useId();

  const apply = useCallback((options: ServiceOptions | null) => {
    setService(
      options
        ? { status: "ready", limits: options.limits }
        : { status: "unavailable" },
    );
  }, []);

  // The first request starts as the page opens, while the state already says "waking".
  useEffect(() => {
    let current = true;
    void fetchServiceOptions().then((options) => {
      if (current) apply(options);
    });
    return () => {
      current = false;
    };
  }, [apply]);

  async function retry() {
    setService({ status: "waking" });
    apply(await fetchServiceOptions());
  }

  const uploading = state.status === "loading" && state.origin === "upload";
  const busy = state.status === "loading";
  const unavailable = service.status === "unavailable";

  async function choose(file: File | undefined) {
    if (!file) return;
    setProblem(null);
    if (service.status === "ready" && file.size > service.limits.maxBytes) {
      setProblem(
        `This file is over the ${megabytes(service.limits.maxBytes)} limit. Remove columns you do not need, or upload a sample of the rows.`,
      );
      return;
    }
    if (file.size === 0) {
      setProblem("This file is empty.");
      return;
    }
    let csv: string;
    try {
      csv = await readFileText(file);
    } catch {
      setProblem("This file could not be read. Try saving it as CSV again.");
      return;
    }
    await runAnalysis({ csv, filename: file.name });
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!busy && !unavailable) void choose(event.dataTransfer.files[0]);
  }

  const serviceError =
    state.status === "error" && state.origin === "upload"
      ? state.error.message
      : null;
  const message = problem ?? serviceError;

  return (
    <aside
      aria-label="Analyse your own file"
      onDragOver={(event) => {
        event.preventDefault();
        if (!busy && !unavailable) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={`rounded-card flex items-start gap-4 border border-dashed p-5 transition-colors ${
        dragging
          ? "border-brand bg-brand-soft"
          : "border-line-strong bg-surface-sunken"
      }`}
    >
      <CloudUpload
        className="text-ink-faint mt-0.5 size-6 shrink-0"
        aria-hidden="true"
      />
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div>
          <p className="font-medium">Or analyse your own CSV</p>
          <p id={noteId} className="text-ink-muted mt-1 text-sm">
            Any file with a yes/no outcome column. LogitLab picks the outcome,
            says what it chose and why, and refuses what would mislead.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <input
            id={inputId}
            type="file"
            accept=".csv,.tsv,.txt,text/csv,text/plain"
            disabled={busy || unavailable}
            aria-describedby={noteId}
            className="peer sr-only"
            onChange={(event) => {
              void choose(event.target.files?.[0]);
              // So choosing the same file again still fires a change.
              event.target.value = "";
            }}
          />
          <label
            htmlFor={inputId}
            className={`btn btn-outline peer-focus-visible:outline-focus peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 ${
              busy || unavailable ? "pointer-events-none opacity-50" : ""
            }`}
          >
            {uploading ? (
              <LoaderCircle
                className="size-4 animate-spin"
                aria-hidden="true"
              />
            ) : (
              <CloudUpload className="size-4" aria-hidden="true" />
            )}
            {uploading ? "Analysing your file…" : "Choose a CSV file"}
          </label>
          <span className="text-ink-muted text-sm">or drop it here</span>
        </div>

        <p role="status" className="text-ink-muted text-sm">
          {service.status === "waking"
            ? "Waking the analysis service. It sleeps when idle, so the first visit can take up to a minute."
            : null}
          {service.status === "ready"
            ? `Up to ${megabytes(service.limits.maxBytes)}, ${service.limits.maxRows.toLocaleString("en-US")} rows and ${service.limits.maxColumns} columns. Your file is analysed in memory and never stored.`
            : null}
          {uploading ? " Fitting the model usually takes a few seconds." : null}
        </p>

        <details className="text-ink-muted text-sm">
          <summary className="focus-visible:outline-focus cursor-pointer rounded-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2">
            What makes a good file
          </summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            <li>The first row holds the column names.</li>
            <li>
              One column has exactly two values, such as yes and no, or 0 and 1.
              That is the outcome. You can pick another one afterwards.
            </li>
            <li>
              Commas, semicolons and tabs all work. Excel files do not: save the
              sheet as CSV first.
            </li>
            <li>
              Each outcome needs enough rows for the number of columns. If it
              does not, LogitLab refuses and explains why.
            </li>
          </ul>
        </details>

        {unavailable ? (
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-ink-muted text-sm">
              The analysis service is not reachable right now.
            </p>
            <button
              type="button"
              onClick={() => void retry()}
              className="btn btn-outline btn-sm"
            >
              <RotateCw className="size-4" aria-hidden="true" />
              Try again
            </button>
          </div>
        ) : null}

        {message ? (
          <p role="alert" className="verdict-card verdict-refuse text-sm">
            {message}
          </p>
        ) : null}
      </div>
    </aside>
  );
}
