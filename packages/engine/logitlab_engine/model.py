"""The full-data model block: coefficients, odds ratios and plain-English readings."""

from __future__ import annotations

import numpy as np
from scipy.stats import chi2

from . import config
from .fmt import fmt_p
from .logit import LogitFit
from .spline import term_names


def odds_ratios(fit: LogitFit, terms: list[dict]) -> dict[str, dict]:
    """Per-unit and per-SD odds ratios with 95% intervals, keyed by term name."""
    z = config.CONFIDENCE_Z
    params, ses, pvalues = fit.params.to_dict(), fit.se.to_dict(), fit.pvalues.to_dict()
    out = {}
    for t in terms:
        beta, se = float(params[t["name"]]), float(ses[t["name"]])
        scale = t["sd"] if t["kind"] == "continuous" and t["sd"] else 1.0
        out[t["name"]] = {
            "beta": beta,
            "se": se,
            "p": float(pvalues[t["name"]]),
            "raw": (float(np.exp(beta)), float(np.exp(beta - z * se)), float(np.exp(beta + z * se))),
            "std": (float(np.exp(beta * scale)), float(np.exp((beta - z * se) * scale)), float(np.exp((beta + z * se) * scale))),
        }
    return out


def _percent(odds_ratio: float) -> str:
    change = (odds_ratio - 1) * 100
    if abs(change) >= 100:
        return f"{odds_ratio:.2f} times the odds"
    return f"{abs(change):.0f}% {'higher' if change > 0 else 'lower'} odds"


def _ci(lo: float, hi: float) -> str:
    return f"{lo:.2f} to {hi:.2f}"


def _reading(term: dict, o: dict, significant: bool, outcome: str) -> str:
    raw, std = o["raw"], o["std"]
    stats = f"OR {raw[0]:.2f}, 95% CI {_ci(raw[1], raw[2])}, {fmt_p(o['p'])}"
    if term["kind"] == "continuous":
        unit = f" {term['unit']}" if term["unit"] else ""
        singular = config.UNIT_SINGULAR.get(term["unit"], term["unit"])
        subject = f"each extra {singular}" if term["unit"] else "each one-unit increase"
        sd_text = f"1 SD ({term['sd']:.1f}{unit})"
        if significant:
            return (
                f"With the other predictors held fixed, {subject} of {term['label']} goes with "
                f"{_percent(raw[0])} of {outcome} ({stats}). Per {sd_text}: OR {std[0]:.2f} "
                f"(95% CI {_ci(std[1], std[2])})."
            )
        return (
            f"There is no clear evidence that {term['label']} is associated with {outcome} once the "
            f"other predictors are accounted for ({stats}). The data fit both a small increase and a "
            "small decrease, so this does not prove it has no effect."
        )
    what = term["label"]
    if significant:
        return (
            f"With the other predictors held fixed, {what} goes with {_percent(raw[0])} of {outcome} "
            f"({stats})."
        )
    return (
        f"There is no clear evidence that {what} is associated with {outcome} once the other predictors "
        f"are accounted for ({stats}). The data fit both a small increase and a small decrease, so "
        "this does not prove it has no effect."
    )


def _wald(fit: LogitFit, names: list[str]) -> tuple[float, int, float]:
    """Joint Wald test that every named coefficient is zero: (chi-square, df, p)."""
    beta = fit.params[names].to_numpy(float)
    cov = fit.cov.loc[names, names].to_numpy(float)
    statistic = float(beta @ np.linalg.solve(cov, beta))
    return statistic, len(names), float(chi2.sf(statistic, len(names)))


def curve_blocks(fit: LogitFit, bases: dict, imputed, profile, outcome: str) -> list[dict]:
    """One entry per predictor modelled with a curve: a joint test and the curve against a reference value."""
    z = config.CONFIDENCE_Z
    blocks = []
    for col in profile.predictors():
        if col.name not in bases:
            continue
        basis, names = bases[col.name], term_names(col.name)
        values = imputed[col.name].to_numpy(float)
        reference = float(np.median(values))
        grid = np.linspace(np.quantile(values, 0.01), np.quantile(values, 0.99), config.CURVE_POINTS)

        # Log-odds of each grid value against the reference value, with the interval from the joint covariance.
        diff = basis.columns(grid) - basis.columns(np.array([reference]))
        beta = fit.params[names].to_numpy(float)
        cov = fit.cov.loc[names, names].to_numpy(float)
        centre = diff @ beta
        half = z * np.sqrt(np.einsum("ij,jk,ik->i", diff, cov, diff))
        points = [
            {"x": round(float(x), 4), "or": float(np.exp(c)), "lo": float(np.exp(c - h)), "hi": float(np.exp(c + h))}
            for x, c, h in zip(grid, centre, half)
        ]

        statistic, df, p_value = _wald(fit, names)
        bend_statistic, bend_df, bend_p = _wald(fit, names[1:])  # the two curvature parts only
        high, low = points[int(np.argmax(centre))], points[int(np.argmin(centre))]
        unit = profile.units.get(col.name)
        at = lambda x: f"{round(x, 1):g}" + (f" {unit}" if unit else "")  # noqa: E731
        significant = p_value < 0.05
        if significant:
            shape = (
                "The curve is clearly not a straight line" if bend_p < 0.05 else "The curve is close to a straight line"
            ) + f" ({fmt_p(bend_p)})."
            reading = (
                f"With the other predictors held fixed, the odds of {outcome} change with {col.label} along a curve, "
                f"not one odds ratio (joint test: χ² = {statistic:.1f}, df = {df}, {fmt_p(p_value)}). "
                f"Compared with {col.label} of {at(reference)}, the odds are highest at {at(high['x'])} "
                f"(OR {high['or']:.2f}) and lowest at {at(low['x'])} (OR {low['or']:.2f}). {shape}"
            )
        else:
            reading = (
                f"There is no clear evidence that {col.label} is associated with {outcome} once the other predictors "
                f"are accounted for (joint test: χ² = {statistic:.1f}, df = {df}, {fmt_p(p_value)}). "
                "This does not prove it has no effect."
            )
        blocks.append(
            {
                "column": col.name,
                "label": f"{col.label} (curve)",
                "terms": names,
                "statistic": statistic,
                "df": df,
                "pValue": p_value,
                "significant": significant,
                "curvatureStatistic": bend_statistic,
                "curvatureDf": bend_df,
                "curvaturePValue": bend_p,
                "reference": reference,
                "highest": {"x": high["x"], "or": high["or"]},
                "lowest": {"x": low["x"], "or": low["or"]},
                "curve": points,
                "interpretation": reading,
                "basis": basis.to_dict(),
            }
        )
    return blocks


def model_block(
    fit: LogitFit,
    terms: list[dict],
    y,
    outcome_label: str,
    exclusions: list[dict] | None = None,
    curves: list[dict] | None = None,
) -> dict:
    n = len(y)
    events = float(y.sum())
    p0 = events / n
    llnull = events * np.log(p0) + (n - events) * np.log(1 - p0)
    llr = max(2 * (fit.llf - llnull), 0.0)
    df = len(terms)

    odds = odds_ratios(fit, terms)
    coefficients = []
    for t in terms:
        o = odds[t["name"]]
        significant = not (o["raw"][1] <= 1 <= o["raw"][2])
        if t["kind"] == "spline":
            significant = False  # a part of a curve has no meaning alone; the curve's joint test speaks for it
        coefficients.append(
            {
                "term": t["name"],
                "label": t["label"],
                "beta": o["beta"],
                "se": o["se"],
                "z": o["beta"] / o["se"],
                "pValue": o["p"],
                "orRaw": o["raw"][0],
                "orRawLo": o["raw"][1],
                "orRawHi": o["raw"][2],
                "orStd": o["std"][0],
                "orStdLo": o["std"][1],
                "orStdHi": o["std"][2],
                "significant": significant,
                "interpretation": (
                    f"One of three parts of the curve for {t['label'].split(' (curve')[0]}. "
                    "Read the curve and its joint test, not this number alone."
                    if t["kind"] == "spline"
                    else _reading(t, o, significant, outcome_label)
                ),
            }
        )

    curves = curves or []
    plain = [c for c, t in zip(coefficients, terms) if t["kind"] != "spline"]  # a curve counts once, below
    n_sig = sum(c["significant"] for c in plain) + sum(c["significant"] for c in curves)
    n_not = len(plain) + len(curves) - n_sig
    verdict = {
        "level": "info",
        "text": f"{n_sig} of {n_sig + n_not} terms show clear evidence of an association with the outcome; "
        f"{n_not} do not. A term with no clear evidence stays in the model.",
    }
    block = {
        "verdict": verdict,
        "description": f"Unweighted logistic regression on all {n:,} rows",
        "intercept": float(fit.params.to_dict()["const"]),
        "terms": terms,
        "coefficients": coefficients,
        "fit": {
            "n": n,
            "llrChi2": float(llr),
            "llrDf": df,
            "llrPValue": float(chi2.sf(llr, df)),
            "mcFaddenR2": float(1 - fit.llf / llnull),
            "aic": fit.aic,
        },
        "counts": {"significant": n_sig, "notSignificant": n_not},
        "exclusions": exclusions or [],
    }
    if curves:  # only present when the visitor chose a curve, so a straight-line result is unchanged
        block["curves"] = curves
    return block