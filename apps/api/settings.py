"""Everything the host can configure, read once from the environment and checked up front.

A wrong value stops the service at start-up with a plain message, instead of surfacing later as a
browser CORS error or a hung request. Nothing here is a secret: the service has none.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

# Local development and the live site. A preview deployment is added on the host, not here.
DEFAULT_ORIGINS = "http://localhost:3000,https://logitlab.vercel.app"


class SettingsError(ValueError):
    """A setting the host gave the service cannot be used."""


def _whole_number(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} must be a whole number, not {raw!r}.") from None
    if not minimum <= value <= maximum:
        raise SettingsError(f"{name} must be between {minimum} and {maximum}, not {value}.")
    return value


def _origins(raw: str) -> list[str]:
    origins = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        # An origin is scheme and host only. A path, or a "*", would silently never match (or
        # match everything), so it is refused here instead.
        if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?", origin):
            raise SettingsError(
                f"LOGITLAB_ORIGINS entries must look like https://example.com (no path, no *), not {item.strip()!r}."
            )
        origins.append(origin)
    return origins


@dataclass(frozen=True)
class Settings:
    """The service's configuration."""

    # Pages allowed to call the service from a browser.
    origins: tuple[str, ...]
    # An optional pattern for pages whose address changes (preview deployments).
    origin_regex: str | None
    # Analyses that may run at once. Each needs a good share of a small host's memory.
    max_concurrent: int
    # How long a visitor waits in the queue before being told the service is busy.
    queue_seconds: int

    @classmethod
    def from_environment(cls) -> "Settings":
        origins = _origins(os.environ.get("LOGITLAB_ORIGINS", DEFAULT_ORIGINS))
        pattern = os.environ.get("LOGITLAB_ORIGIN_REGEX", "").strip() or None
        if pattern is not None:
            try:
                re.compile(pattern)
            except re.error as problem:
                raise SettingsError(f"LOGITLAB_ORIGIN_REGEX is not a valid pattern: {problem}.") from None
            if pattern in {".*", ".+", "^.*$", "^.+$"}:
                raise SettingsError("LOGITLAB_ORIGIN_REGEX would allow every site. Name the pages you mean.")
        if not origins and pattern is None:
            raise SettingsError("LOGITLAB_ORIGINS names no page, so no browser could use the service.")
        return cls(
            origins=tuple(origins),
            origin_regex=pattern,
            max_concurrent=_whole_number("LOGITLAB_MAX_CONCURRENT", 1, 1, 8),
            queue_seconds=_whole_number("LOGITLAB_QUEUE_SECONDS", 25, 1, 120),
        )
