"""Imputation, outlier screening and the decision log. Produces the hygiene block."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config
from .options import MISSING_LEVEL, OPTION_SETS
from .profile import Profile, level_text

# What a user could choose instead of each automatic fill. The decision log shows it as
# "Alternative considered: …", so each one is a short phrase that reads after the colon.
FILL_ALTERNATIVE = {
    "median": "the mean",
    "mean": "the median",
    "mode": "a 'Missing' level",
    "missing": "the most common value",
}

# How each method reads in a sentence such as "Filled 5 missing values with the median."
FILL_PHRASE = {"median": "the median", "mean": "the mean", "mode": "the mode", "missing": "a 'Missing' level"}


@dataclass
class ColumnRule:
    column: str
    method: str  # "median" | "mean" | "mode" | "missing"
    fill_value: float | str | int
    overall_value: float | str | int  # what a plain fill would have used
    skewness: float | None
    group_column: str | None = None  # indicator that decides between 0 and fill_value


def outlier_fences(values: pd.Series) -> tuple[float, float]:
    """The IQR fences: values outside them are flagged, or capped if the visitor chose that."""
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    spread = q3 - q1
    return float(q1 - config.IQR_FENCE * spread), float(q3 + config.IQR_FENCE * spread)


class Imputer:
    """Learns fill values from one dataset and applies them to any dataset.

    Fitting on training rows only and then transforming the test rows is how the
    hold-out evaluation avoids leaking information from the test set.
    """

    def __init__(self, rules: list[ColumnRule]):
        self.rules = rules

    @classmethod
    def fit(cls, df: pd.DataFrame, profile: Profile, automatic: bool = False) -> "Imputer":
        """Learns the rules. `automatic=True` ignores the visitor's choices, to show what would have been done."""
        chosen = {} if automatic else profile.fill
        rules: list[ColumnRule] = []
        for col in profile.predictors():
            observed = df[col.name].dropna()
            if observed.empty:
                continue
            method = chosen.get(col.name)
            if col.type == "continuous":
                skew = float(observed.skew()) if len(observed) > 2 else None
                indicator = profile.partner_indicator(col.name)
                if method in ("mean", "median"):
                    centre = (lambda v: float(v.mean())) if method == "mean" else (lambda v: float(v.median()))
                    overall = centre(observed)
                    if indicator is not None:
                        positive = observed[observed > 0]
                        fill = centre(positive) if not positive.empty else overall
                        rules.append(ColumnRule(col.name, method, fill, overall, skew, indicator))
                    else:
                        rules.append(ColumnRule(col.name, method, overall, overall, skew))
                    continue
                overall = float(observed.median() if (skew is not None and abs(skew) > config.SKEW_THRESHOLD) else observed.mean())
                if indicator is not None:
                    positive = observed[observed > 0]
                    fill = float(positive.median() if not positive.empty else observed.median())
                    rules.append(ColumnRule(col.name, "median", fill, float(observed.median()), skew, indicator))
                elif skew is not None and abs(skew) > config.SKEW_THRESHOLD:
                    rules.append(ColumnRule(col.name, "median", overall, overall, skew))
                else:
                    rules.append(ColumnRule(col.name, "mean", overall, overall, skew))
            elif method == "missing":
                rules.append(ColumnRule(col.name, "missing", MISSING_LEVEL, MISSING_LEVEL, None))
            else:
                mode = observed.mode().iloc[0]
                rules.append(ColumnRule(col.name, "mode", mode, mode, None))
        return cls(rules)

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        for rule in self.rules:
            series = out[rule.column]
            if rule.group_column is not None and rule.group_column in out.columns:
                known_non = series.isna() & (out[rule.group_column] == 0)
                series = series.mask(known_non, 0)
            if rule.method == "missing":
                series = series.astype(object)  # a text level cannot sit in a numeric column
            out[rule.column] = series.fillna(rule.fill_value)
        return out


def _moments(series: pd.Series) -> dict:
    return {"mean": float(series.mean()), "median": float(series.median()), "sd": float(series.std())}


def _number(value) -> str:
    return f"{value:g}" if isinstance(value, (int, float, np.number)) else level_text(value)


def _fill_text(rule: ColumnRule, profile: Profile, raw: pd.DataFrame) -> str:
    label = profile.info(rule.column).label
    n_missing = int(raw[rule.column].isna().sum())
    if rule.group_column is not None:
        indicator = profile.info(rule.group_column).label
        n_ind = int((raw.loc[raw[rule.column].isna(), rule.group_column] == 1).sum())
        share = f"All {n_missing}" if n_ind == n_missing else f"{n_ind} of the {n_missing}"
        return (
            f"'{indicator}' is known for every row. {share} missing values belong "
            f"to rows where it is 1, so the overall median ({rule.overall_value:g}) would have "
            f"contradicted what is already known. Rows where it is 0 get 0; the others get the "
            f"median among positive values ({rule.fill_value:g})."
        )
    if rule.method == "median":
        return (
            f"Skewness is {rule.skewness:.2f}, beyond ±{config.SKEW_THRESHOLD:g}, so a few extreme values "
            f"would drag the mean. The median ({rule.fill_value:g}) is the robust choice."
        )
    if rule.method == "mean":
        skew = f"{rule.skewness:.2f}" if rule.skewness is not None else "small"
        return f"Skewness is {skew}, close to symmetric, so the mean ({rule.fill_value:.2f}) is a fair fill value."
    return f"'{label}' is categorical, so the most common value ({level_text(rule.fill_value)}) is used."


def _other_fill_method(method: str) -> str:
    """The other way to fill a column of the same kind (mean or median; mode or a 'Missing' level)."""
    for options in OPTION_SETS["fill"].values():
        if method in options:
            return next(m for m in options if m != method)
    raise ValueError(f"unknown fill method {method!r}")


def _chosen_fill_text(rule: ColumnRule, automatic: ColumnRule, profile: Profile) -> str:
    """Why a fill the visitor chose differs from the automatic one."""
    label = profile.info(rule.column).label
    if rule.method == "missing":
        return (
            f"You chose to keep missing answers in '{label}' as their own category, instead of "
            f"filling them with the most common value ({level_text(automatic.fill_value)}). "
            "That keeps the fact that an answer was missing, at the cost of one more term in the model."
        )
    text = (
        f"You chose {FILL_PHRASE[rule.method]} ({_number(rule.fill_value)}) instead of the automatic "
        f"{FILL_PHRASE[automatic.method]} ({_number(automatic.fill_value)})."
    )
    if rule.group_column is not None:
        indicator = profile.info(rule.group_column).label
        text += f" Rows where '{indicator}' is 0 still get 0, because that is already known."
    return text


def hygiene_block(
    raw: pd.DataFrame,
    profile: Profile,
    imputer: Imputer,
    imputed: pd.DataFrame,
    dropped_target_rows: int,
    duplicates: int,
    *,
    read_rows: int | None = None,
    removed_duplicates: int = 0,
    uncapped: pd.DataFrame | None = None,
    automatic_imputer: Imputer | None = None,
    automatic_target: str | None = None,
    event_changed: bool = False,
) -> dict:
    rows = len(raw)
    predictors = [c.name for c in profile.predictors()]

    # Missingness
    missing = raw[predictors].isna().sum()
    missingness = [
        {"column": name, "label": profile.info(name).label, "count": int(count), "fraction": float(count) / rows}
        for name, count in missing.sort_values(ascending=False).items()
        if count > 0
    ]
    rows_with_missing = int(raw[predictors].isna().any(axis=1).sum())

    # Imputations (only for columns that actually had gaps). A rule differs from the automatic one
    # only when the visitor chose something else.
    rule_by_column = {r.column: r for r in imputer.rules}
    automatic_by_column = {r.column: r for r in (automatic_imputer or imputer).rules}
    chosen_columns = {
        name for name, rule in rule_by_column.items() if rule.method != automatic_by_column[name].method
    }
    imputations = []
    for item in missingness:
        rule = rule_by_column[item["column"]]
        is_numeric = rule.method in ("mean", "median")
        before = _moments(raw[item["column"]].dropna()) if is_numeric else None
        after = _moments(imputed[item["column"]]) if is_numeric else None
        reason = (
            _chosen_fill_text(rule, automatic_by_column[rule.column], profile)
            if rule.column in chosen_columns
            else _fill_text(rule, profile, raw)
        )
        imputations.append(
            {
                "column": item["column"],
                "label": item["label"],
                "method": rule.method,
                "skewness": rule.skewness,
                "fillValue": rule.fill_value if is_numeric else level_text(rule.fill_value),
                # The other method on offer for this kind of column, from OPTION_SETS["fill"].
                "switchTo": _other_fill_method(rule.method),
                "reason": reason,
                "before": before,
                "after": after,
            }
        )

    # Outlier screening: flag, and keep unless the visitor chose to cap. Counts come from the data as it was read.
    counted = uncapped if uncapped is not None else raw
    flagged = []
    for col in profile.predictors():
        if col.type != "continuous":
            continue
        values = counted[col.name].dropna()
        low, high = outlier_fences(values)
        count = int(((values < low) | (values > high)).sum())
        if count:
            flagged.append({"column": col.name, "label": col.label, "count": count})
    flagged.sort(key=lambda item: item["count"], reverse=True)

    capped = bool(profile.cap) and bool(flagged)
    outlier_policy = {
        "method": f"{config.IQR_FENCE:g} × IQR fences",
        "flagged": flagged,
        "action": "capped" if capped else "kept",
        # The other choice, from OPTION_SETS["outliers"], or None when nothing was flagged to act on.
        "switchTo": ("keep" if capped else "cap") if flagged else None,
        "reason": (
            "Values outside the fences were pulled in to the nearest fence, as you chose. This limits the pull "
            "of extreme values, but an extreme value is often a real observation, and the fences are learned "
            "from all rows."
            if capped
            else "Extreme values were kept. A value outside the fences is unusual, not necessarily wrong, "
            "and the extremes are often real cases, sometimes the ones a model most needs to learn from."
        ),
    }

    # Decision log. Columns are named by their labels, the same as in every reason.
    log: list[dict] = []

    def add(step: str, decision: str, reason: str, alternative: str | None = None, automatic: bool = True):
        log.append(
            {
                "id": f"d{len(log) + 1:02d}",
                "step": step,
                "decision": decision,
                "reason": reason,
                "automatic": automatic,
                "alternative": alternative,
            }
        )

    read = read_rows if read_rows is not None else rows + dropped_target_rows
    add("ingest", f"Read {read:,} rows and {len(raw.columns)} columns.", "Every row is used unless the outcome is missing.")
    if dropped_target_rows:
        add("ingest", f"Removed {dropped_target_rows} rows with a missing outcome.", "A row without an outcome cannot teach the model anything.")
    duplicate_reason = "Nothing needed removing."
    if removed_duplicates:
        duplicate_reason = "You chose to remove them. Identical rows can be genuine, so the automatic choice keeps them."
        add(
            "ingest",
            f"Removed {removed_duplicates:,} exact duplicate rows.",
            duplicate_reason,
            "keeping the duplicate rows",
            automatic=False,
        )
    elif duplicates:
        duplicate_reason = "Identical rows can be genuine, so none are removed without your say-so."
        if duplicates / max(read, 1) > config.MANY_DUPLICATES_FRACTION:
            # With a handful of coarse columns, many different people share every answer.
            duplicate_reason += " Here many rows match because the columns have few distinct values, so they are probably different people, not copies."
        add("ingest", f"Found {duplicates:,} exact duplicate rows and kept them.", duplicate_reason, "removing the duplicate rows")
    else:
        add("ingest", "No exact duplicate rows were found.", duplicate_reason)
    duplicate_policy = {
        "found": duplicates,
        "action": "removed" if removed_duplicates else "kept",
        # The other choice, from OPTION_SETS["duplicates"], or None when there is nothing to act on.
        "switchTo": ("keep" if removed_duplicates else "remove") if duplicates else None,
        "reason": duplicate_reason,
    }

    target_label = profile.info(profile.target).label
    if profile.target_user:
        auto_label = profile.info(automatic_target).label if automatic_target in {c.name for c in profile.columns} else None
        add(
            "roles",
            f"Chose '{target_label}' as the outcome.",
            profile.target_reason,
            f"the automatic choice ('{auto_label}')" if auto_label else None,
            automatic=False,
        )
    else:
        add("roles", f"Chose '{target_label}' as the outcome.", profile.target_reason, "a different outcome column")
    if event_changed:
        add(
            "roles",
            f"Counted '{profile.positive_label}' as the outcome event.",
            f"You chose which of the two levels counts as the event. The model estimates the odds of "
            f"'{profile.positive_label}' against '{profile.negative_label}'.",
            f"counting '{profile.negative_label}' as the event",
            automatic=False,
        )
    for col in profile.columns:
        if col.role == "excluded" and col.role_source == "user":
            add("roles", f"Left out '{col.label}'.", "You chose to leave this column out of the model.", "including it", automatic=False)
        elif col.role == "excluded":
            lopsided = any(f["kind"] == "leakage" and f["column"] == col.name for f in profile.flags)
            add("roles", f"Set aside '{col.label}'.", col.role_reason, "putting it back in the model" if lopsided else None)
        elif col.role == "predictor" and col.role_source == "user":
            add(
                "roles",
                f"Put back '{col.label}'.",
                "You chose to include a column that was set aside for being filled in for one outcome only.",
                "leaving it out",
                automatic=False,
            )

    for item in imputations:
        count = next(m["count"] for m in missingness if m["column"] == item["column"])
        noun = "value" if count == 1 else "values"
        rule = rule_by_column[item["column"]]
        if item["column"] in chosen_columns:
            automatic_rule = automatic_by_column[item["column"]]
            add(
                "imputation",
                f"Filled {count} missing {noun} in '{item['label']}' with {FILL_PHRASE[rule.method]}.",
                item["reason"],
                f"the automatic choice ({FILL_PHRASE[automatic_rule.method]})",
                automatic=False,
            )
        else:
            add("imputation", f"Filled {count} missing {noun} in '{item['label']}' with the {item['method']}.", item["reason"], FILL_ALTERNATIVE[item["method"]])
    add(
        "imputation",
        "For the hold-out evaluation, fill values are re-learned from the training rows only.",
        "Learning them from all rows would let information from the test rows leak into the evaluation.",
    )

    if flagged:
        names = ", ".join(f"{item['label']} ({item['count']})" for item in flagged)
        if capped:
            add("outliers", f"Capped unusual values at the fences: {names}.", outlier_policy["reason"], "keeping the flagged values", automatic=False)
        else:
            add("outliers", f"Flagged unusual values but kept them: {names}.", outlier_policy["reason"], "capping the flagged values at the fences")
    else:
        add("outliers", "No unusual values were flagged.", f"No value fell outside the {config.IQR_FENCE:g} × IQR fences.")

    for col in profile.predictors():
        if col.type == "categorical" and col.levels:
            decision = f"Coded '{col.label}' as {len(col.levels) - 1} indicator columns against level '{col.levels[0]}'."
            if col.auto_reference is not None:
                add(
                    "encoding",
                    decision,
                    f"You chose '{col.levels[0]}' as the reference level. The automatic choice was '{col.auto_reference}'.",
                    f"the automatic reference ('{col.auto_reference}')",
                    automatic=False,
                )
            else:
                add(
                    "encoding",
                    decision,
                    "A categorical predictor needs one indicator per level except a reference level.",
                    "a different reference level",
                )

    for col in profile.predictors():
        if col.name in profile.log:
            shift = profile.log[col.name]
            add(
                "model",
                f"Used the natural logarithm of the column behind '{col.label}', instead of the column itself.",
                "You chose a log transform. It often straightens a right-skewed predictor, but its odds ratio then "
                "compares ratios of the original values, not differences."
                + (f" The column has values of zero or below, so {shift:g} was added to every value first." if shift else ""),
                "keeping it on its original scale",
                automatic=False,
            )
        if col.name in profile.spline:
            add(
                "model",
                f"Modelled '{col.label}' with a curve.",
                "You chose a natural cubic spline instead of a straight line. It uses 3 degrees of freedom, so "
                "'{0}' has one joint test and a drawn curve in place of a single odds ratio.".format(col.label),
                "keeping it as a straight line",
                automatic=False,
            )

    # Verdict
    worst = max((m["fraction"] for m in missingness), default=0.0)
    if missingness:
        top = missingness[0]
        level = "warn" if worst >= config.HIGH_MISSING_FRACTION else "pass"
        text = (
            f"{rows_with_missing:,} of {rows:,} rows ({rows_with_missing / rows:.1%}) had at least one gap, "
            f"across {len(missingness)} columns. '{top['label']}' had the most ({top['fraction']:.1%}). "
            "Every gap was filled by a rule chosen from the column's own distribution"
            + ("; section 04 checks whether the filling changes the results." if level == "warn" else ".")
        )
    else:
        level, text = "pass", "No missing values were found, so nothing needed filling."

    return {
        "verdict": {"level": level, "text": text},
        "rowsWithMissing": rows_with_missing,
        "completeCases": rows - rows_with_missing,
        "missingness": missingness,
        "imputations": imputations,
        "outlierPolicy": outlier_policy,
        "duplicatePolicy": duplicate_policy,
        "decisionLog": log,
    }
