"""Turns uploaded bytes into a table, or says plainly why it cannot.

Pure Python with no web code, so the same checks apply however the file arrives. Nothing
here is written to disk, and no message repeats the file's contents: only counts and limits.
"""

from __future__ import annotations

import io

import pandas as pd

from . import config


class UploadError(ValueError):
    """A file that cannot be analysed. `status` is the HTTP code a service should answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _decode(raw: bytes) -> str:
    """UTF-8 (with or without a byte-order mark) first, then Windows-1252, which spreadsheets often save as."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


# The first bytes of an .xlsx or .zip, an old .xls, and a PDF.
_BINARY_SIGNATURES = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"%PDF")


def _looks_binary(raw: bytes) -> bool:
    """A spreadsheet or other non-text file: a known signature, or NUL bytes, which text never holds."""
    return raw.startswith(_BINARY_SIGNATURES) or b"\x00" in raw[:8192]


def _delimiter(header: str) -> str:
    """The separator that splits the header line into the most pieces: comma, semicolon, tab or pipe."""
    counts = {d: header.count(d) for d in (",", ";", "\t", "|")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def read_csv_bytes(raw: bytes) -> pd.DataFrame:
    """Reads an uploaded CSV, enforcing the size, row and column limits with messages that teach."""
    if len(raw) > config.UPLOAD_MAX_BYTES:
        limit = config.UPLOAD_MAX_BYTES / 1_000_000
        raise UploadError(
            f"This file is {len(raw) / 1_000_000:.1f} MB, over the {limit:g} MB limit. "
            "Remove columns you do not need, or upload a sample of the rows.",
            status=413,
        )
    if _looks_binary(raw):
        raise UploadError(
            "This looks like an Excel or other binary file, but LogitLab reads CSV (comma-separated text). "
            "In Excel, choose File, Save As, then CSV."
        )
    text = _decode(raw)
    if not text.strip():
        raise UploadError("The file is empty. Upload a CSV with a header row and at least a few rows of data.")

    first_line = text.lstrip("\r\n").split("\n", 1)[0]
    try:
        df = pd.read_csv(io.StringIO(text), sep=_delimiter(first_line), low_memory=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError):
        raise UploadError(
            "The file could not be read as a table. Check that every row has the same number of columns "
            "and that it is a CSV, not an Excel file."
        ) from None

    if df.shape[1] > config.UPLOAD_MAX_COLUMNS:
        raise UploadError(
            f"The file has {df.shape[1]} columns, over the limit of {config.UPLOAD_MAX_COLUMNS}. "
            "Keep the outcome and the columns you want to explain it with."
        )
    if len(df) > config.UPLOAD_MAX_ROWS:
        raise UploadError(
            f"The file has {len(df):,} rows, over the limit of {config.UPLOAD_MAX_ROWS:,}. "
            "Upload a random sample of the rows."
        )
    if df.shape[1] < 2 or len(df) == 0:
        raise UploadError("The file needs a header row, at least two columns and some rows of data.")
    return df
