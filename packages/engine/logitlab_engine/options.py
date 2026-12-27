"""The choices a visitor may change, and the one place that lists what they can pick from.

At the defaults nothing here changes the analysis: an empty `Options()` is the
automatic result. Every choice that differs from the automatic one is recorded in
the decision log, so the report can say how many choices were changed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

# The level that "keep missing values as their own category" adds to a column.
MISSING_LEVEL = "Missing"

# What each override may be set to. The report shows these as the alternatives, so the
# front end never hard-codes an option.
OPTION_SETS = {
    "fill": {
        "continuous": ("mean", "median"),
        "discrete": ("mode", "missing"),
    },
    "outliers": ("keep", "cap"),
    "duplicates": ("keep", "remove"),
}


class OptionsError(ValueError):
    """A choice that cannot be applied. The message says why, in plain English."""


@dataclass(frozen=True)
class Options:
    target: str | None = None  # the outcome column
    event: str | None = None  # which of the outcome's two levels counts as the event (as text)
    fill: Mapping[str, str] = field(default_factory=dict)  # column -> a fill method
    cap_outliers: bool = False  # cap values outside the IQR fences instead of keeping them
    remove_duplicates: bool = False  # drop exact duplicate rows instead of keeping them
    reference: Mapping[str, str] = field(default_factory=dict)  # categorical column -> reference level
    exclude: tuple[str, ...] = ()  # predictor columns to leave out of the model
    include: tuple[str, ...] = ()  # columns set aside for being filled in for one outcome only, put back
    spline: tuple[str, ...] = ()  # continuous predictors to model with a curve instead of a straight line
    log: tuple[str, ...] = ()  # continuous predictors to replace with their natural logarithm

    @classmethod
    def from_dict(cls, raw: Mapping | None) -> "Options":
        """Reads the JSON a client sends. Unknown keys are refused so a typo is never silently ignored."""
        raw = dict(raw or {})
        known = {"target", "event", "fill", "capOutliers", "removeDuplicates", "reference", "exclude", "include", "spline", "log"}
        unknown = sorted(set(raw) - known)
        if unknown:
            raise OptionsError(f"Unknown choice(s): {', '.join(unknown)}.")
        lists = {}
        for key in ("exclude", "include", "spline", "log"):
            value = raw.get(key) or ()
            if isinstance(value, str) or not all(isinstance(c, str) for c in value):
                raise OptionsError(f"'{key}' must be a list of column names.")
            lists[key] = tuple(dict.fromkeys(value))
        return cls(
            target=raw.get("target"),
            event=None if raw.get("event") is None else str(raw["event"]),
            fill=dict(raw.get("fill") or {}),
            cap_outliers=bool(raw.get("capOutliers", False)),
            remove_duplicates=bool(raw.get("removeDuplicates", False)),
            reference={k: str(v) for k, v in dict(raw.get("reference") or {}).items()},
            exclude=lists["exclude"],
            include=lists["include"],
            spline=lists["spline"],
            log=lists["log"],
        )

    def is_default(self) -> bool:
        return self == Options()
