"""A thin wrapper around statsmodels' Logit so the rest of the engine stays simple."""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tools.sm_exceptions import PerfectSeparationError

from . import config


class Refused(Exception):
    """Raised when an honest analysis is impossible. The message teaches why."""

    def __init__(self, check: str, title: str, message: str, column: str | None = None):
        super().__init__(message)
        self.check, self.title, self.message, self.column = check, title, message, column

    def as_dict(self) -> dict:
        return {"check": self.check, "title": self.title, "message": self.message, "column": self.column}


@dataclass
class LogitFit:
    params: pd.Series
    se: pd.Series
    pvalues: pd.Series
    cov: pd.DataFrame
    llf: float
    aic: float
    fitted: np.ndarray
    converged: bool
    separated: bool
    result: object  # the underlying statsmodels result


def _awkward_scale(X: pd.DataFrame) -> pd.Series:
    """A divisor for each column whose spread is so large or small that the optimiser struggles, else 1."""
    spread = X.std(ddof=0)
    awkward = (spread > 0) & ((spread < config.FIT_SPREAD_RANGE[0]) | (spread > config.FIT_SPREAD_RANGE[1]))
    return spread.where(awkward, 1.0)


def fit_logit(X: pd.DataFrame, y: pd.Series) -> LogitFit:
    separated = False
    # A column in tiny or huge units is fitted on a friendlier scale and mapped back, so units never decide
    # whether the model converges. Ordinary columns are left alone, so ordinary results do not change.
    divisor = _awkward_scale(X)
    X_fit = X / divisor if (divisor != 1.0).any() else X
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = sm.Logit(y, X_fit).fit(disp=0, maxiter=200)
        except np.linalg.LinAlgError:
            raise Refused(
                "multicollinearity",
                "The model could not be fitted",
                "Some predictors overlap so much that the model cannot tell their effects apart. "
                "Exclude one of the overlapping predictors and run it again.",
            )
        except PerfectSeparationError:
            raise Refused(
                "separation",
                "Perfect separation",
                "A predictor, or a combination of predictors, splits the outcome perfectly, so the "
                "model's estimates would run off to infinity. Check for a column that is really the "
                "outcome in disguise.",
            )
    for w in caught:
        text = f"{w.category.__name__} {w.message}".lower()
        if "perfectseparation" in text or "perfect separation" in text:
            separated = True

    params, se, pvalues, cov = result.params, result.bse, result.pvalues, result.cov_params()
    if (divisor != 1.0).any():
        params, se = params / divisor, se / divisor
        cov = cov / np.outer(divisor, divisor)
    converged = bool(result.mle_retvals.get("converged", True))
    # A huge coefficient means separation only when it is huge per standard deviation: a column measured in
    # tiny units has a huge coefficient for the same real effect.
    spread = X.std(ddof=0).replace(0, 1.0)
    spread["const"] = 1.0
    if not converged or float((params * spread).abs().max()) > 25:
        separated = True

    return LogitFit(
        params=params,
        se=se,
        pvalues=pvalues,
        cov=cov,
        llf=float(result.llf),
        aic=float(result.aic),
        fitted=np.asarray(result.predict()),
        converged=converged,
        separated=separated,
        result=result,
    )