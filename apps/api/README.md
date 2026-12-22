# LogitLab analysis service

A small FastAPI service that wraps the engine (`packages/engine`) so a visitor can analyse an uploaded CSV or change the automatic choices. The site uses it only when `NEXT_PUBLIC_API_URL` points here; without that, the site is exactly version 1. Deploy it with [render.yaml](../../render.yaml).

## Run it

From `packages/engine`, with the engine's virtual environment:

```
pip install -r ../../apps/api/requirements.txt
python -m uvicorn main:app --app-dir ../../apps/api --port 8000
```

Test it: `python -m unittest discover -s ../../apps/api/tests`.

## Endpoints

| Endpoint         | What it does                                                                                       |
| ---------------- | -------------------------------------------------------------------------------------------------- |
| `GET /health`    | Instant. The page calls it early to wake a sleeping service, and reads the engine/schema version. |
| `GET /options`   | The choices the engine offers, the upload limits and the example dataset ids.                      |
| `POST /analyse`  | JSON body: `{"sample": "<id>"}` or `{"csv": "<text>", "filename": "x.csv"}`, plus `"options": {...}`. |

Errors are `{"error": {"kind", "message"}}` with a plain-English message: `upload` (unreadable, too big), `choice` (an override that cannot be applied), `data` (the engine refused the analysis) or `server`.

## Privacy: what the code does

"Processed in memory and never stored" is a promise, so the service is built to keep it:

- The file arrives as text in a JSON body. It is never written to disk (a multipart upload would spool a large file to a temporary one) and never put in a URL (access logs record URLs).
- Nothing about a file is logged: no contents, no column names, no filename. A failure logs only the type of error. A test checks this.
- No database, no cookies, no analytics. Responses are `Cache-Control: no-store`.
- Malformed requests are answered without echoing them back.

## Limits and configuration

- Size, rows and columns come from `logitlab_engine/config.py` (5 MB, 50,000 rows, 60 columns). A body over the size is refused before it is read.
- `LOGITLAB_MAX_CONCURRENT` (default 1): analyses run one at a time, because statsmodels and scikit-learn need a good share of a small host's memory.
- `LOGITLAB_ORIGINS`: comma-separated origins allowed by CORS. Defaults to `http://localhost:3000` and `https://logitlab.vercel.app`.

## Still to do

Hosting is not decided (leaning Render).

Measured on a Windows development machine (the Python process, including about 100 MB of libraries):

| File                    | Analysis time | Peak memory |
| ----------------------- | ------------- | ----------- |
| 3.1 MB, 50,000 x 12     | 1.5 s         | about 240 MB |
| 4.8 MB, 15,000 x 60     | 6 s           | about 275 MB |

That fits a 512 MB host with one analysis at a time, which is why `LOGITLAB_MAX_CONCURRENT` defaults to 1. Repeat the measurement on the chosen host: Linux memory use and a slower shared CPU will differ.
