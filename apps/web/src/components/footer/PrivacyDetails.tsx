import { ChevronDown } from "lucide-react";

import { API_ENABLED } from "@/lib/report/api";

/** Says only what the code does. The upload promise appears only when an analysis service is configured; until then it is labelled as planned. */
export function PrivacyDetails() {
  return (
    <details className="group rounded-card border-line bg-surface max-w-2xl border">
      <summary className="rounded-card focus-visible:outline-focus flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 [&::-webkit-details-marker]:hidden">
        Privacy
        <ChevronDown
          className="text-ink-muted size-4 transition-transform group-open:rotate-180"
          aria-hidden="true"
        />
      </summary>
      <ul className="text-ink-muted list-disc space-y-1.5 px-4 pb-4 pl-8 text-sm">
        {API_ENABLED ? (
          <>
            <li>
              The example datasets are prepared files. Opening one sends nothing
              anywhere.
            </li>
            <li>
              If you upload a CSV, its contents are sent to LogitLab&apos;s
              analysis service. It analyses the file in memory and never stores
              it: it writes no files, keeps no database, and logs nothing about
              your file, not its contents, column names or file name. The
              hosting provider keeps ordinary connection logs, which do not
              include your file.
            </li>
            <li>
              Opening this page asks the service to wake up, because it sleeps
              when idle. That request carries no data from you.
            </li>
          </>
        ) : (
          <>
            <li>
              This version reads no files: there is no upload, and nothing you
              enter or choose is sent anywhere.
            </li>
            <li>
              Version 2 is planned to analyse an uploaded file in memory and
              never store it.
            </li>
          </>
        )}
        <li>
          There are no accounts, no database, no analytics and no tracking
          cookies.
        </li>
        <li>
          The one thing the site remembers is your light or dark theme choice,
          kept in your browser.
        </li>
      </ul>
    </details>
  );
}
