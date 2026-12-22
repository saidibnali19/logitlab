"""What a prepared example dataset says about itself: its outcome, labels, units and notes.

The engine never assumes a dataset. Anything that depends on one (a nicer column
name, a unit, what the outcome means in words) lives in a small JSON file in
`logitlab_engine/datasets/`. A dataset with no file falls back to prettified
column names, so uploads still read sensibly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "datasets"


@dataclass(frozen=True)
class DatasetMeta:
    name: str = ""  # shown as the dataset name
    target: str | None = None  # the outcome column, when the dataset has an obvious one
    target_reason: str = "This is the outcome the example dataset was prepared around."
    target_labels: tuple[str, str] | None = None  # (what 0 means, what 1 means), in words
    labels: dict[str, str] = field(default_factory=dict)  # column -> readable name
    units: dict[str, str] = field(default_factory=dict)  # column -> unit of a continuous column
    preparation: tuple[str, ...] = ()  # how the file was filtered before the engine saw it
    caveats: tuple[str, ...] = ()  # limits of this dataset that the takeaways should repeat

    @classmethod
    def load(cls, dataset_id: str) -> "DatasetMeta":
        raw = json.loads((FOLDER / f"{dataset_id}.json").read_text(encoding="utf-8"))
        labels = raw.get("targetLabels")
        return cls(
            name=raw["name"],
            target=raw.get("target"),
            target_reason=raw.get("targetReason", cls.target_reason),
            target_labels=tuple(labels) if labels else None,
            labels=dict(raw.get("labels", {})),
            units=dict(raw.get("units", {})),
            preparation=tuple(raw.get("preparation", ())),
            caveats=tuple(raw.get("caveats", ())),
        )
