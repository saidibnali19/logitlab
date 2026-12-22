import { readResult, type LoadOutcome } from "./load";

/** Where the analysis service lives. Unset in version 1, so nothing here can run by accident. */
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

/** True once a service is configured. Until then the site is exactly version 1. */
export const API_ENABLED = API_URL !== "";

/** What a visitor can change. The engine's own `Options` JSON; the page never invents a choice. */
export type AnalysisChoices = {
  target?: string;
  event?: string;
  fill?: Record<string, string>;
  capOutliers?: boolean;
  removeDuplicates?: boolean;
  reference?: Record<string, string>;
  exclude?: string[];
  include?: string[];
  spline?: string[];
};

/** Either an example dataset by id, or the text of a CSV the visitor chose. */
export type AnalysisRequest = (
  | { sample: string; csv?: undefined }
  | { csv: string; filename?: string; sample?: undefined }
) & { options?: AnalysisChoices };

/** What the engine offers and the upload limits, so no option or limit is written in the page. */
export type ServiceOptions = {
  options: Record<string, unknown>;
  limits: { maxBytes: number; maxRows: number; maxColumns: number };
  samples: string[];
};

function fail(
  kind: "network" | "malformed" | "upload" | "choice" | "data" | "server",
  message: string,
): LoadOutcome {
  return { ok: false, error: { kind, message } };
}

/** A sleeping host takes a while to answer, so this is cheap to call early and ignore. */
export async function wakeService(signal?: AbortSignal): Promise<boolean> {
  if (!API_URL) return false;
  try {
    const response = await fetch(`${API_URL}/health`, {
      cache: "no-store",
      signal,
    });
    return response.ok;
  } catch {
    return false;
  }
}

export async function fetchServiceOptions(
  signal?: AbortSignal,
): Promise<ServiceOptions | null> {
  if (!API_URL) return null;
  try {
    const response = await fetch(`${API_URL}/options`, {
      cache: "no-store",
      signal,
    });
    return response.ok ? ((await response.json()) as ServiceOptions) : null;
  } catch {
    return null;
  }
}

/** Sends the file and the choices to the service and returns the same outcome a sample load does. */
export async function analyse(
  request: AnalysisRequest,
  signal?: AbortSignal,
): Promise<LoadOutcome> {
  if (!API_URL) {
    return fail("network", "The analysis service is not available yet.");
  }
  let response: Response;
  try {
    response = await fetch(`${API_URL}/analyse`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
      cache: "no-store",
      signal,
    });
  } catch {
    return fail(
      "network",
      "The analysis service could not be reached. It may be waking up: wait a moment and try again.",
    );
  }

  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return fail("malformed", "The service sent something unreadable.");
  }

  if (!response.ok) {
    const error = (body as { error?: { kind?: string; message?: string } })
      ?.error;
    const kinds = ["upload", "choice", "data", "server"] as const;
    const kind = kinds.find((k) => k === error?.kind) ?? "server";
    return fail(
      kind,
      typeof error?.message === "string"
        ? error.message
        : "The analysis could not be completed.",
    );
  }
  return readResult(body);
}
