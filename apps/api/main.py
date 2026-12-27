"""LogitLab's analysis service: a thin web wrapper around the engine.

It is stateless on purpose, because "processed in memory and never stored" is a public promise:

- A request carries the CSV text and the visitor's choices in one JSON body. Nothing is written
  to disk (a multipart upload would spool large files to a temporary file) and nothing travels
  in a URL (access logs record URLs).
- Nothing is logged about a file: no contents, no column names, no filename. A failure logs
  only the kind of error.
- No database, no cookies, no analytics.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from settings import Settings

# The engine is a sibling package in this repository, not an installed one.
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "engine"))

from logitlab_engine import config  # noqa: E402
from logitlab_engine.dataset import FOLDER as DATASET_FOLDER, DatasetMeta  # noqa: E402
from logitlab_engine.ingest import UploadError, read_csv_bytes  # noqa: E402
from logitlab_engine.options import OPTION_SETS, Options, OptionsError  # noqa: E402
from logitlab_engine.pipeline import run_analysis  # noqa: E402
from logitlab_engine.serialize import clean  # noqa: E402

SAMPLES = ROOT / "apps" / "web" / "public" / "samples"
# JSON escaping makes a body a little bigger than the CSV inside it.
MAX_BODY_BYTES = int(config.UPLOAD_MAX_BYTES * 1.6)
# Read once, and checked now: a bad value stops the service at start-up with a plain message.
SETTINGS = Settings.from_environment()
# A request waiting for a free slot already holds its file in memory, so only a few may wait.
MAX_WAITING = 3

log = logging.getLogger("logitlab.api")
app = FastAPI(title="LogitLab analysis service", docs_url=None, redoc_url=None, openapi_url=None)
_slots = asyncio.Semaphore(SETTINGS.max_concurrent)
_waiting = 0


class AnalyseRequest(BaseModel):
    """Either an example dataset by id, or the text of an uploaded CSV. The choices are the same."""

    sample: str | None = None
    csv: str | None = None
    filename: str | None = None
    options: dict | None = None


def _error(status: int, kind: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(
        {"error": {"kind": kind, "message": message}},
        status_code=status,
        headers={"Cache-Control": "no-store", **(headers or {})},
    )


def sample_ids() -> list[str]:
    """The example datasets: a CSV in the samples folder with a description beside the engine."""
    return sorted(p.stem for p in SAMPLES.glob("*.csv") if (DATASET_FOLDER / f"{p.stem}.json").exists())


def _dataset_name(filename: str | None) -> str:
    """A readable name from the file's name, or a neutral one. It is only echoed back to the sender."""
    stem = re.sub(r"[^A-Za-z0-9]+", " ", Path(filename or "").stem).strip()
    return stem[:60].title() if stem else "Uploaded data"


def _run(request: AnalyseRequest, options: Options) -> dict:
    if request.sample is not None:
        meta = DatasetMeta.load(request.sample)
        df = pd.read_csv(SAMPLES / f"{request.sample}.csv")
        result, _ = run_analysis(df, meta.name, "sample", csv_name=f"{request.sample}.csv", options=options, dataset=meta)
    else:
        df = read_csv_bytes(request.csv.encode("utf-8"))
        name = Path(request.filename or "data.csv").name
        result, _ = run_analysis(df, _dataset_name(name), "upload", csv_name=name if name.lower().endswith(".csv") else "data.csv", options=options)
    return clean(result)


@app.get("/health")
def health() -> dict:
    """Cheap and instant, so the page can wake a sleeping service before the visitor needs it."""
    return {"status": "ok", "engineVersion": config.ENGINE_VERSION, "schemaVersion": config.SCHEMA_VERSION}


@app.get("/options")
def options() -> dict:
    """What the engine offers, so the page renders its choices from here and never hard-codes them."""
    return {
        "options": {k: v for k, v in OPTION_SETS.items()},
        "limits": {
            "maxBytes": config.UPLOAD_MAX_BYTES,
            "maxRows": config.UPLOAD_MAX_ROWS,
            "maxColumns": config.UPLOAD_MAX_COLUMNS,
        },
        "samples": sample_ids(),
    }


@app.middleware("http")
async def limit_body(request: Request, call_next):
    """Refuses a body that is too big, or of unknown size, before any of it is read."""
    if request.method == "POST":
        length = request.headers.get("content-length")
        if length is None:
            return _error(411, "upload", "The request must say how big it is (Content-Length).")
        if length.isdigit() and int(length) > MAX_BODY_BYTES:
            limit = config.UPLOAD_MAX_BYTES / 1_000_000
            return _error(
                413,
                "upload",
                f"This file is over the {limit:g} MB limit. Remove columns you do not need, or upload a sample of the rows.",
            )
    return await call_next(request)


@app.middleware("http")
async def harden(request: Request, call_next):
    """Plain headers every answer should carry: the service only ever sends JSON."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


async def _wait_for_slot() -> bool:
    """Waits a short while for a free analysis slot. False means the service is too busy right now."""
    global _waiting
    if _slots.locked() and _waiting >= MAX_WAITING:
        return False
    _waiting += 1
    try:
        await asyncio.wait_for(_slots.acquire(), timeout=SETTINGS.queue_seconds)
        return True
    except asyncio.TimeoutError:
        return False
    finally:
        _waiting -= 1


@app.post("/analyse")
async def analyse(request: AnalyseRequest):
    if (request.sample is None) == (request.csv is None):
        return _error(422, "request", "Send either the id of an example dataset or the text of a CSV file, not both.")
    if request.sample is not None and request.sample not in sample_ids():
        return _error(404, "request", "That example dataset does not exist.")
    try:
        choices = Options.from_dict(request.options)
    except OptionsError as problem:
        return _error(422, "choice", str(problem))

    if not await _wait_for_slot():
        return _error(
            503,
            "busy",
            "The service is analysing other files right now. Wait a moment and try again.",
            {"Retry-After": str(SETTINGS.queue_seconds)},
        )
    try:
        result = await run_in_threadpool(_run, request, choices)
    except UploadError as problem:
        return _error(problem.status, "upload", str(problem))
    except OptionsError as problem:
        return _error(422, "choice", str(problem))
    except ValueError as problem:
        # The engine's own plain-English reasons, such as "no binary outcome". They may name a
        # column, and go only to the sender: they are not logged.
        return _error(422, "data", str(problem))
    except Exception as problem:  # noqa: BLE001 - a service must not leak a traceback
        log.error("analysis failed: %s", type(problem).__name__)
        return _error(500, "server", "The analysis could not be completed. Check that the file is a CSV with a yes/no outcome column, then try again.")
    finally:
        _slots.release()
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


# Added last, so it is the outermost layer: even the size refusal made by `limit_body` carries CORS
# headers. Without them a browser hides the plain-English message and reports only "unreachable".
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(SETTINGS.origins),
    allow_origin_regex=SETTINGS.origin_regex,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    max_age=3600,
)


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, __: RequestValidationError):
    """A malformed request. The default answer repeats the request's contents, so this one does not."""
    return _error(422, "request", "The request was not in the expected format.")
