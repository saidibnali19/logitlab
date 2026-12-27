import { SCHEMA_VERSION, type AnalysisResult } from "./types";

/** Where an example's precomputed result lives. Fetched at runtime, never bundled. */
export function sampleUrl(id: string): string {
  return `/samples/${id}.result.json`;
}

/** The id the analysis service knows the main example by. */
export const SAMPLE_ID = "framingham";

/** The second example, a survey from Kenya. The service knows it by the same id. */
export const SURVEY_ID = "contraceptives";

/** Where the Framingham sample result lives. */
export const SAMPLE_URL = sampleUrl(SAMPLE_ID);

/** A small Framingham sample the engine refuses: too few events per term. */
export const REFUSED_SAMPLE_URL = "/samples/framingham-small.result.json";

export type LoadErrorKind =
  | "network"
  | "malformed"
  | "version"
  // From the analysis service (version 2): an unreadable or oversize file, a choice that cannot
  // be applied, data the engine refuses, a service busy with other files, and a fault on its side.
  | "upload"
  | "choice"
  | "data"
  | "busy"
  | "server";
export type LoadError = { kind: LoadErrorKind; message: string };

export type LoadOutcome =
  { ok: true; result: AnalysisResult } | { ok: false; error: LoadError };

function fail(kind: LoadErrorKind, message: string): LoadOutcome {
  return { ok: false, error: { kind, message } };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Checks that parsed JSON is a result this version of the app can read.
 * The engine already validates the full shape when it writes the file, so
 * this only guards the things that can drift: the version and the top level.
 */
export function readResult(value: unknown): LoadOutcome {
  if (!isObject(value) || !isObject(value.meta)) {
    return fail("malformed", "The result file is not in the expected format.");
  }
  if (value.meta.schemaVersion !== SCHEMA_VERSION) {
    return fail(
      "version",
      "This result was made by a different version of the engine than this page expects.",
    );
  }
  const blocks = ["dataGlance", "hygiene", "eda", "assumptions", "takeaways"];
  if (blocks.some((block) => !isObject(value[block]))) {
    return fail(
      "malformed",
      "The result file is missing some of its sections.",
    );
  }
  return { ok: true, result: value as unknown as AnalysisResult };
}

export async function loadSampleResult(
  url: string = SAMPLE_URL,
): Promise<LoadOutcome> {
  let response: Response;
  try {
    response = await fetch(url, { cache: "no-store" });
  } catch {
    return fail(
      "network",
      "The sample could not be loaded. Check your connection and try again.",
    );
  }
  if (!response.ok) {
    return fail(
      "network",
      `The sample could not be loaded (status ${response.status}).`,
    );
  }

  let parsed: unknown;
  try {
    parsed = await response.json();
  } catch {
    return fail("malformed", "The sample file could not be read.");
  }
  return readResult(parsed);
}
