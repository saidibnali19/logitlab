"""Builds the model's design matrix and the list of terms shared by every later step."""

from __future__ import annotations

import pandas as pd

from . import config
from .profile import Profile, level_text
from .spline import PARTS, SplineBasis, fit_bases, term_names


def unit_phrases(unit: str | None, sd: float) -> tuple[str, str]:
    """How one unit and one SD read in a label, e.g. "per year" and "per SD (8.6 years)"."""
    if unit is None:
        return "per unit", f"per SD ({sd:.2g})"
    return f"per {config.UNIT_SINGULAR.get(unit, unit)}", f"per SD ({sd:.1f} {unit})"


def build_design(
    imputed: pd.DataFrame, profile: Profile, bases: dict[str, SplineBasis] | None = None
) -> tuple[pd.DataFrame, list[dict]]:
    """Returns the design matrix (with a constant first) and the contract's `Term` list.

    `bases` holds the curve columns' knots. Pass the ones learned on the training rows when
    scoring other rows, so nothing about the other rows shapes the curve.
    """
    if bases is None:
        bases = fit_bases(imputed, profile)
    columns: dict[str, pd.Series] = {"const": pd.Series(1.0, index=imputed.index)}
    terms: list[dict] = []

    for col in profile.predictors():
        series = imputed[col.name]
        unit = profile.units.get(col.name)

        if col.type == "continuous" and col.name in bases:
            parts = bases[col.name].columns(series.to_numpy(float))
            for i, name in enumerate(term_names(col.name)):
                columns[name] = pd.Series(parts[:, i], index=series.index)
                terms.append(
                    {
                        "name": name,
                        "column": col.name,
                        "label": f"{col.label} (curve, part {i + 1} of {PARTS})",
                        "kind": "spline",
                        "reference": None,
                        "unit": None,
                        "perUnit": None,
                        "perSd": None,
                        "mean": None,
                        "sd": None,
                    }
                )

        elif col.type == "continuous":
            values = series.astype(float)
            columns[col.name] = values
            per_unit, per_sd = unit_phrases(unit, float(values.std()))
            terms.append(
                {
                    "name": col.name,
                    "column": col.name,
                    "label": col.label,
                    "kind": "continuous",
                    "reference": None,
                    "unit": unit,
                    "perUnit": per_unit,
                    "perSd": per_sd,
                    "mean": float(values.mean()),
                    "sd": float(values.std()),
                }
            )

        elif col.type == "binary":
            if set(series.unique()) <= {0, 1}:
                coded = series.astype(float)
            else:
                coded = (series.map(level_text) == (col.levels or [])[1]).astype(float)
            columns[col.name] = coded
            terms.append(
                {
                    "name": col.name,
                    "column": col.name,
                    "label": col.label,
                    "kind": "binary",
                    "reference": None,
                    "unit": None,
                    "perUnit": None,
                    "perSd": None,
                    "mean": None,
                    "sd": None,
                }
            )

        else:  # categorical: one indicator per level except the reference
            levels = col.levels or []
            reference = levels[0]
            text = series.map(level_text)
            for level in levels[1:]:
                name = f"{col.name}[{level}]"
                columns[name] = (text == level).astype(float)
                terms.append(
                    {
                        "name": name,
                        "column": col.name,
                        "label": f"{col.label}: {level} vs {reference}",
                        "kind": "level",
                        "reference": reference,
                        "unit": None,
                        "perUnit": None,
                        "perSd": None,
                        "mean": None,
                        "sd": None,
                    }
                )

    return pd.DataFrame(columns), terms