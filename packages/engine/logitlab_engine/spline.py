"""A natural cubic spline ("curve") for a continuous predictor: its basis, and the curve it draws.

A straight line says every extra unit changes the odds by the same factor. A curve lets
the effect rise and fall. The basis has three columns (the variable itself plus two
curvature columns), so a curved predictor costs 3 degrees of freedom, not 1.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config
from .options import OptionsError

PARTS = 3  # the variable itself plus two curvature columns


def _spline_columns(x: np.ndarray, knots: np.ndarray) -> np.ndarray:
    """Restricted cubic spline basis: the variable itself plus two curvature columns (3 df)."""
    t = knots
    k = len(t)
    cube = lambda v: np.clip(v, 0, None) ** 3  # noqa: E731
    scale = (t[-1] - t[0]) ** 2
    cols = [x]
    for j in range(k - 2):
        h = (
            cube(x - t[j])
            - cube(x - t[k - 2]) * (t[k - 1] - t[j]) / (t[k - 1] - t[k - 2])
            + cube(x - t[k - 1]) * (t[k - 2] - t[j]) / (t[k - 1] - t[k - 2])
        ) / scale
        cols.append(h)
    return np.column_stack(cols)


class SplineBasis:
    """A fitted basis: knots plus the centring and scaling used to keep the optimiser stable."""

    def __init__(self, values: np.ndarray):
        self.knots = np.quantile(values, config.SPLINE_KNOT_QUANTILES)
        raw = _spline_columns(values, self.knots)
        self.mean, self.sd = raw.mean(axis=0), raw.std(axis=0)

    def usable(self) -> bool:
        return bool(np.all(np.diff(self.knots) > 0)) and bool(np.all(self.sd > 0))

    def columns(self, values: np.ndarray) -> np.ndarray:
        return (_spline_columns(values, self.knots) - self.mean) / self.sd

    def to_dict(self) -> dict:
        """What a browser or a script needs to rebuild the same columns."""
        return {
            "knots": [float(v) for v in self.knots],
            "mean": [float(v) for v in self.mean],
            "sd": [float(v) for v in self.sd],
        }


def term_names(column: str) -> list[str]:
    return [f"{column}[curve {i}]" for i in range(1, PARTS + 1)]


def fit_bases(imputed: pd.DataFrame, profile) -> dict[str, SplineBasis]:
    """One basis per column the visitor chose to model with a curve, learned from the rows given."""
    bases: dict[str, SplineBasis] = {}
    for col in profile.predictors():
        if col.name not in profile.spline:
            continue
        basis = SplineBasis(imputed[col.name].to_numpy(float))
        if not basis.usable():
            raise OptionsError(
                f"'{col.name}' has too few distinct values to draw a curve through, so keep it as a straight line."
            )
        bases[col.name] = basis
    return bases
