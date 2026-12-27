# LogitLab analysis service

A small FastAPI service that wraps the engine (`packages/engine`) so a visitor can analyse an uploaded CSV or change the automatic choices. The site uses it only when `NEXT_PUBLIC_API_URL` points here; without that, the site is exactly version 1. Deploy it with [render.yaml](../../render.yaml).

## Run it

From `packages/engine`, with the engine's virtual environment:

```
pip install -r ../../apps/api/requirements-dev.txt -c ../../apps/api/constraints.txt
python -m uvicorn main:app --app-dir ../../apps/api --port 8000
```

Test it: `python -m unittest discover -s ../../apps/api/tests`. The tests include one that starts the exact command from `render.yaml` and asks it for `/health`.

## Endpoints

| Endpoint        | What it does                                                                                          |
| --------------- | ----------------------------------------------------------------------------------------------------- |
| `GET /health`   | Instant. The page calls it early to wake a sleeping service, and reads the engine/schema version.     |
| `GET /options`  | The choices the engine offers, the upload limits and the example dataset ids.                         |
| `POST /analyse` | JSON body: `{"sample": "<id>"}` or `{"csv": "<text>", "filename": "x.csv"}`, plus `"options": {...}`. |

Errors are `{"error": {"kind", "message"}}` with a plain-English message: `upload` (unreadable, too big), `choice` (an override that cannot be applied), `data` (the engine refused the analysis), `busy` (HTTP 503 with `Retry-After`: other files are being analysed) or `server`. Every answer, errors included, carries the CORS headers for an allowed page, so a browser can show the message.

## Privacy: what the code does

"Processed in memory and never stored" is a promise, so the service is built to keep it:

- The file arrives as text in a JSON body. It is never written to disk (a multipart upload would spool a large file to a temporary one) and never put in a URL (access logs record URLs).
- Nothing about a file is logged: no contents, no column names, no filename. A failure logs only the type of error. A test checks this.
- No database, no cookies, no analytics. Responses are `Cache-Control: no-store`.
- Malformed requests are answered without echoing them back.

## Limits and configuration

- Size, rows and columns come from `logitlab_engine/config.py` (5 MB, 50,000 rows, 60 columns). A body over the size is refused before it is read.

Settings come from the environment, are checked once at start-up (a bad value stops the service with a plain message) and are listed in [.env.example](.env.example):

| Variable                  | Default                                             | What it does                                                                                                                       |
| ------------------------- | --------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `LOGITLAB_ORIGINS`        | `http://localhost:3000,https://logitlab.vercel.app` | Pages allowed to call the service from a browser. Scheme and host only: no path, no `*`.                                           |
| `LOGITLAB_ORIGIN_REGEX`   | none                                                | For pages whose address changes, such as Vercel preview deployments. A pattern that allows every site is refused.                  |
| `LOGITLAB_MAX_CONCURRENT` | 1                                                   | Analyses that run at once. They run one at a time because statsmodels and scikit-learn need a good share of a small host's memory. |
| `LOGITLAB_QUEUE_SECONDS`  | 25                                                  | How long a visitor waits for a free slot before the service answers "busy". At most three requests may wait.                       |

## Deploying on Render

[render.yaml](../../render.yaml) is the whole configuration, and a test checks it against the code:

- **Pinned libraries.** The build installs with [constraints.txt](constraints.txt), the exact versions the frozen results were produced with, so a new release of pandas or statsmodels cannot change an analysis between deploys. Every pinned version has a Linux wheel for Python 3.13, so nothing is compiled during the build. To upgrade, change the pins, run both test suites and regenerate the samples.
- **Health check.** Render calls `/health` before routing traffic to a deploy.
- **Deploys** come from `main` only, and only when `apps/api`, `packages/engine`, the sample CSVs or `render.yaml` change.
- **No access log** (`--no-access-log`), and the service logs nothing about a file.

Measured on a Windows development machine (the Python process, including about 100 MB of libraries):

| File                | Analysis time | Peak memory  |
| ------------------- | ------------- | ------------ |
| 3.1 MB, 50,000 x 12 | 1.5 s         | about 240 MB |
| 4.8 MB, 15,000 x 60 | 6 s           | about 275 MB |

That fits a 512 MB host with one analysis at a time, which is why `LOGITLAB_MAX_CONCURRENT` defaults to 1. Repeat the measurement on the chosen host: Linux memory use and a slower shared CPU will differ.
