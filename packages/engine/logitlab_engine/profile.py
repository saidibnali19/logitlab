"""Column typing, roles and flags. Produces the dataGlance block."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config
from .dataset import DatasetMeta
from .options import MISSING_LEVEL, OPTION_SETS, Options, OptionsError


def pretty(name: str, labels: dict[str, str] | None = None) -> str:
    if labels and name in labels:
        return labels[name]
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name.replace("_", " "))
    return spaced.capitalize()


# What a log-transformed column is called, so its odds ratios are never read as the original's.
LOG_PREFIX = "Log of "


def level_text(value) -> str:
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    return str(value)


def _integer_like(series: pd.Series) -> bool:
    values = series.dropna()
    if values.empty or not pd.api.types.is_numeric_dtype(values):
        return False
    return bool(np.allclose(values, np.round(values)))


def detect_type(series: pd.Series, name: str) -> str:
    values = series.dropna()
    distinct = values.nunique()
    if distinct <= 1:
        return "constant"
    if pd.api.types.is_bool_dtype(series):
        return "binary"
    numeric = pd.api.types.is_numeric_dtype(series)
    if distinct == len(values):
        looks_like_id = bool(re.search(r"(^|_)id$|^id($|_)|index", name, re.I))
        if looks_like_id or not numeric or (_integer_like(series) and values.is_monotonic_increasing):
            return "id"
    if distinct == 2:
        return "binary"
    if not numeric:
        return "categorical" if distinct <= config.TEXT_MAX_LEVELS else "text"
    if _integer_like(series) and distinct <= config.CATEGORICAL_MAX_LEVELS:
        return "categorical"
    return "continuous"


def choose_target(
    df: pd.DataFrame, requested: str | None, declared: tuple[str, str] | None = None
) -> tuple[str, str]:
    """The outcome column and why. `declared` is a prepared dataset's own (column, reason)."""
    binary = outcome_columns(df)
    if requested is not None:
        if requested not in df.columns:
            raise ValueError(f"The column '{requested}' does not exist in this file.")
        if requested not in binary:
            raise ValueError(
                f"'{requested}' has {df[requested].dropna().nunique()} distinct values. "
                "Binary logistic regression needs an outcome with exactly two."
            )
        return requested, "You chose this column."

    if declared is not None and declared[0] in binary:
        return declared
    hinted = [c for c in binary if any(h in c.lower() for h in config.TARGET_HINTS)]
    if hinted:
        pick = hinted[-1]
        reason = "Exactly two distinct values, and the name suggests an outcome"
        reason += " (it is also the last column)." if pick == df.columns[-1] else "."
        return pick, reason
    if df.columns[-1] in binary:
        return df.columns[-1], "The last column has exactly two values, where outcomes usually sit."
    if len(binary) == 1:
        return binary[0], "It is the only column with exactly two values."
    if len(binary) > 1:
        listed = ", ".join(f"'{c}'" for c in binary[:8]) + (f" and {len(binary) - 8} more" if len(binary) > 8 else "")
        raise ValueError(
            f"Several columns have exactly two values ({listed}), and none is named like an outcome or sits last, "
            "so LogitLab cannot tell which one to explain. Choose the outcome column."
        )
    raise ValueError(
        "No column with exactly two distinct values was found, so there is no binary "
        "outcome to model. Binary logistic regression needs a yes/no style target."
    )


def encode_target(
    series: pd.Series, name: str, event: str | None = None, target_labels: tuple[str, str] | None = None
) -> tuple[pd.Series, str, str, object]:
    """Recodes the outcome to 0/1. By default the larger value is the event; `event` flips that."""
    values = sorted(series.dropna().unique(), key=lambda v: (str(type(v)), v))
    texts = [level_text(v) for v in values]
    flipped = False
    if event is not None:
        if event not in texts:
            raise OptionsError(f"'{event}' is not one of the two values of '{name}' ({texts[0]} and {texts[1]}).")
        flipped = texts.index(event) == 0
    if flipped:
        values = values[::-1]
    mapping = {values[0]: 0, values[1]: 1}
    if target_labels is not None:
        negative, positive = target_labels
        if flipped:
            negative, positive = positive, negative
    else:
        negative, positive = level_text(values[0]), level_text(values[1])
    return series.map(mapping), negative, positive, values[1]


def auc_vs_target(x: pd.Series, y: pd.Series) -> float | None:
    mask = x.notna() & y.notna()
    x, y = x[mask], y[mask]
    n1, n0 = int((y == 1).sum()), int((y == 0).sum())
    if n1 == 0 or n0 == 0:
        return None
    ranks = x.rank()
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


@dataclass
class ColumnInfo:
    name: str
    label: str
    type: str
    role: str
    role_reason: str
    role_source: str
    missing: int
    distinct: int
    levels: list[str] | None
    reference: object | None = None  # raw reference level for categorical columns
    auto_reference: str | None = None  # the automatic reference level, set only when the visitor chose another


def column_toggle(col: ColumnInfo) -> str | None:
    """What a visitor may do with this column: leave a predictor out, or put an excluded one back.

    An ID, a constant or free text cannot enter a regression, so it has no toggle. Neither does the outcome.
    """
    if col.role == "predictor":
        return "exclude"
    if col.role == "excluded" and col.type not in ("id", "constant", "text"):
        return "include"
    return None


def outcome_words(label: str, value: str) -> str:
    """How an outcome value reads in a sentence. A bare 0 or 1 says nothing, so it is tied to the column."""
    return f"{label} = {value}" if value in ("0", "1") else value


def outcome_columns(df: pd.DataFrame) -> list[str]:
    """Every column that could be the outcome: those with exactly two distinct values (gaps aside)."""
    return [c for c in df.columns if df[c].dropna().nunique() == 2]


def event_levels(series: pd.Series, event_value: object) -> tuple[str, str]:
    """The outcome's two values as text, as (not the event, the event)."""
    texts = [level_text(v) for v in series.dropna().unique()]
    event = level_text(event_value)
    return next(t for t in texts if t != event), event


def reference_choices(col: ColumnInfo, fill: dict[str, str]) -> list[str] | None:
    """The levels a visitor may pick as the reference: those of a categorical predictor, as read.

    A 'Missing' level added by a fill choice is not one of them (the data has no such value to
    compare against), and a two-value column made categorical only by that level has no choice to make.
    """
    if col.role != "predictor" or col.type != "categorical" or not col.levels:
        return None
    levels = list(col.levels)
    if fill.get(col.name) == "missing":
        levels = levels[:-1]
        if len(levels) < 3:
            return None
    return levels


@dataclass
class Profile:
    columns: list[ColumnInfo]
    target: str
    target_reason: str
    negative_label: str
    positive_label: str
    counts: dict
    positive_value: object = None  # the raw outcome value counted as 1
    target_user: bool = False  # the visitor picked the outcome column
    outcome_columns: list[str] = field(default_factory=list)  # every column that could be the outcome
    event_levels: tuple[str, str] = ("", "")  # the outcome's (non-event, event) values, as text
    units: dict[str, str] = field(default_factory=dict)  # column -> unit, from the dataset's description
    spline: set[str] = field(default_factory=set)  # continuous predictors modelled with a curve at the visitor's request
    log: dict[str, float] = field(default_factory=dict)  # column -> amount added before taking the logarithm
    fill: dict[str, str] = field(default_factory=dict)  # column -> fill method the visitor chose
    cap: dict[str, tuple[float, float]] = field(default_factory=dict)  # column -> (low, high) fences when capping
    flags: list[dict] = field(default_factory=list)
    # (indicator column, amount column) where indicator == (amount > 0)
    structural_pairs: list[tuple[str, str]] = field(default_factory=list)

    def predictors(self) -> list[ColumnInfo]:
        return [c for c in self.columns if c.role == "predictor"]

    def info(self, name: str) -> ColumnInfo:
        return next(c for c in self.columns if c.name == name)

    def partner_indicator(self, amount_column: str) -> str | None:
        for indicator, amount in self.structural_pairs:
            if amount == amount_column:
                return indicator
        return None


def level_label(col: ColumnInfo, level: str) -> str:
    """0/1 indicators read as No and Yes; any other level keeps its own text."""
    if col.type == "binary" and set(col.levels or []) == {"0", "1"}:
        return "Yes" if level == "1" else "No"
    return level


def _levels_and_reference(series: pd.Series, kind: str) -> tuple[list[str], object]:
    values = series.dropna()
    if kind == "categorical":
        numeric = pd.api.types.is_numeric_dtype(values)
        ordered = sorted(values.unique()) if numeric else list(values.value_counts().index)
        reference = ordered[0]
    else:
        ordered = sorted(values.unique(), key=lambda v: (str(type(v)), v))
        reference = ordered[0]
    return [level_text(v) for v in ordered], reference


def one_sided_outcome(series: pd.Series, y: pd.Series) -> tuple[int, int, int] | None:
    """(outcome value, filled rows, all rows of that value) when a column has values for one outcome only.

    A column that is filled in only where the outcome is 1 (or only where it is 0) is nearly always
    recorded because of the outcome, so it would let the model cheat. A threshold on how unlikely the
    pattern is by chance keeps a rare-but-real predictor from being caught.
    """
    filled = series.notna()
    n = int(filled.sum())
    if n < config.ONE_SIDED_MIN_ROWS:
        return None
    ones = int(y[filled].sum())
    if ones not in (0, n):
        return None
    value = 1 if ones == n else 0
    share = float((y == value).mean())
    if share**n >= config.ONE_SIDED_P:
        return None
    return value, n, int((y == value).sum())


def _check_choices(df: pd.DataFrame, target: str, options: Options) -> None:
    """Every column a choice names must exist, and the outcome cannot be left out."""
    named = [*options.exclude, *options.include, *options.spline, *options.log, *options.fill, *options.reference]
    for name in named:
        if name not in df.columns:
            raise OptionsError(f"The column '{name}' does not exist in this file.")
    if target in options.exclude:
        raise OptionsError(f"'{target}' is the outcome, so it cannot be left out of the model.")
    for name in (*options.fill, *options.reference, *options.spline, *options.log):
        if name == target:
            raise OptionsError(f"'{target}' is the outcome, so choices about filling or coding do not apply to it.")


def _reorder_reference(levels: list[str], chosen: str, name: str) -> list[str]:
    """The same levels with the chosen reference first."""
    if chosen not in levels:
        raise OptionsError(f"'{chosen}' is not a level of '{name}'. The levels are: {', '.join(levels)}.")
    return [chosen] + [level for level in levels if level != chosen]


def build_profile(
    df: pd.DataFrame,
    y: pd.Series,
    target: str,
    target_reason: str,
    negative: str,
    positive: str,
    options: Options | None = None,
    positive_value: object = None,
    target_user: bool = False,
    meta: DatasetMeta | None = None,
) -> Profile:
    options = options or Options()
    meta = meta or DatasetMeta()
    _check_choices(df, target, options)
    columns: list[ColumnInfo] = []
    profile_flags: list[dict] = []  # leakage flags found while typing columns, before the predictors are known
    put_back: set[str] = set()
    spline_columns: set[str] = set()
    for name in df.columns:
        series = df[name]
        distinct = int(series.dropna().nunique())
        missing = int(series.isna().sum())
        label = pretty(name, meta.labels)
        if name in options.log:
            label = LOG_PREFIX + label

        if name == target:
            columns.append(
                ColumnInfo(
                    name, label, "binary", "target", target_reason, "user" if target_user else "auto",
                    missing, distinct, [negative, positive],
                )
            )
            continue

        kind = detect_type(series, name)
        if kind in ("id", "constant", "text"):
            if name in options.exclude:
                raise OptionsError(f"'{name}' was already set aside because it cannot enter a regression, so it cannot be left out again.")
            if name in options.reference or name in options.fill:
                raise OptionsError(f"'{name}' was set aside, so choices about filling or coding it do not apply.")
            reasons = {
                "id": "Every row has a different value, so it identifies rows and carries no pattern to learn.",
                "constant": "Every row has the same value, so it cannot explain differences in the outcome.",
                "text": "Free text with many distinct values; it cannot enter a regression as it is.",
            }
            columns.append(
                ColumnInfo(name, label, kind, "excluded", reasons[kind], "auto", missing, distinct, None)
            )
            continue

        lopsided = one_sided_outcome(series, y)
        if lopsided is None and name in options.include:
            raise OptionsError(
                f"'{name}' was not set aside for being filled in for one outcome only, so there is nothing to put back."
            )
        if lopsided is not None:
            value, filled, group = lopsided
            side = positive if value == 1 else negative
            if name in options.exclude:
                raise OptionsError(f"'{name}' was already set aside because it is only filled in for one outcome, so it cannot be left out again.")
            if name not in options.include:
                reason = (
                    f"Every one of its {filled:,} values is in rows where the outcome is '{side}' (of {group:,} such rows), "
                    "and it is empty for the rest. A column filled in for only one outcome is usually recorded because "
                    "of the outcome, so it would let the model cheat."
                )
                profile_flags.append(
                    {"column": name, "related": [], "kind": "leakage", "level": "warn", "message": f"'{label}': {reason}"}
                )
                columns.append(ColumnInfo(name, label, kind, "excluded", reason, "auto", missing, distinct, None))
                continue
            profile_flags.append(
                {
                    "column": name, "related": [], "kind": "leakage", "level": "warn",
                    "message": f"'{label}' is only filled in where the outcome is '{side}'. You chose to include it, "
                    "so expect its effect to look too good to be true.",
                }
            )
            put_back.add(name)

        levels, reference = (None, None)
        auto_reference = None
        if kind in ("binary", "categorical"):
            levels, reference = _levels_and_reference(series, kind)
        if name in options.reference:
            if kind != "categorical":
                raise OptionsError(f"'{name}' is not a categorical column, so it has no reference level to change.")
            automatic_level = levels[0]
            levels = _reorder_reference(levels, options.reference[name], name)
            reference = next(v for v in series.dropna().unique() if level_text(v) == levels[0])
            if levels[0] != automatic_level:
                auto_reference = automatic_level
        reasons = {
            "continuous": "A continuous measurement, used as a numeric predictor.",
            "binary": "A two-value indicator, coded 0 and 1.",
            "categorical": (
                f"Categorical with {distinct} levels; coded as {max(distinct - 1, 0)} indicator "
                f"columns against the reference level '{levels[0] if levels else ''}'."
            ),
        }
        if name in options.log:
            if kind != "continuous":
                raise OptionsError(f"'{name}' is not a continuous column, so it cannot be log-transformed.")
            if name in options.exclude:
                raise OptionsError(f"'{name}' cannot be both left out of the model and log-transformed.")
            if name in options.spline:
                raise OptionsError(f"'{name}' cannot be both log-transformed and given a curve. Choose one.")
        if name in options.spline:
            if kind != "continuous":
                raise OptionsError(f"'{name}' is not a continuous column, so it cannot be modelled with a curve.")
            if name in options.exclude:
                raise OptionsError(f"'{name}' cannot be both left out of the model and given a curve.")
            spline_columns.add(name)
        if name in options.exclude:
            columns.append(
                ColumnInfo(name, label, kind, "excluded", "You chose to leave this column out of the model.", "user", missing, distinct, levels, reference, auto_reference)
            )
            continue
        columns.append(
            ColumnInfo(
                name, label, kind, "predictor", reasons[kind], "user" if name in put_back else "auto",
                missing, distinct, levels, reference, auto_reference,
            )
        )

    profile = Profile(
        columns=columns,
        target=target,
        target_reason=target_reason,
        negative_label=outcome_words(pretty(target, meta.labels), negative),
        positive_label=outcome_words(pretty(target, meta.labels), positive),
        counts={"negative": int((y == 0).sum()), "positive": int((y == 1).sum())},
        positive_value=positive_value,
        target_user=target_user,
        # A logarithm has no unit, so a unit from the dataset's description would be wrong for it.
        units={k: v for k, v in meta.units.items() if k not in options.log},
        spline=spline_columns,
    )
    profile.flags.extend(profile_flags)
    _add_flags(profile, df, y)
    _apply_fill_choices(profile, options)
    return profile


def _apply_fill_choices(profile: Profile, options: Options) -> None:
    """Checks each fill choice against the column and, for a 'Missing' level, makes it a category."""
    for name, method in options.fill.items():
        col = profile.info(name)
        if col.role != "predictor":
            raise OptionsError(f"'{name}' is not in the model, so there is nothing to fill.")
        if col.missing == 0:
            raise OptionsError(f"'{name}' has no missing values, so there is nothing to fill.")
        group = "continuous" if col.type == "continuous" else "discrete"
        allowed = OPTION_SETS["fill"][group]
        if method not in allowed:
            raise OptionsError(f"'{name}' can be filled with: {', '.join(allowed)}. '{method}' is not one of them.")
        profile.fill[name] = method
        if method == "missing":
            # A "Missing" level is one more category, so a two-value column becomes categorical.
            col.type = "categorical"
            col.levels = [*(col.levels or []), MISSING_LEVEL]
            col.role_reason = (
                f"Missing values are kept as their own '{MISSING_LEVEL}' level; coded as "
                f"{len(col.levels) - 1} indicator columns against the reference level '{col.levels[0]}'."
            )


def _leakage_flag(col: ColumnInfo, auc: float) -> dict:
    return {
        "column": col.name,
        "related": [],
        "kind": "leakage",
        "level": "warn",
        "message": f"'{col.label}' separates the outcome almost perfectly on its own "
        f"(single-variable AUC {auc:.2f}). That usually means it is "
        "recorded after, or derived from, the outcome.",
    }


def _add_flags(profile: Profile, df: pd.DataFrame, y: pd.Series) -> None:
    flags = profile.flags
    predictors = profile.predictors()
    numeric = [c for c in predictors if c.type in ("continuous", "binary") and pd.api.types.is_numeric_dtype(df[c.name])]

    # Possible leakage: one predictor separates the outcome almost perfectly.
    for col in numeric:
        auc = auc_vs_target(df[col.name], y)
        if auc is not None and (auc >= config.LEAKAGE_AUC or auc <= 1 - config.LEAKAGE_AUC):
            flags.append(_leakage_flag(col, max(auc, 1 - auc)))

    # The same test for categories, text as well as numbers: score each row by the event rate of its level.
    for col in predictors:
        is_text_binary = col.type == "binary" and not pd.api.types.is_numeric_dtype(df[col.name])
        if col.type != "categorical" and not is_text_binary:
            continue
        known = df[col.name].notna()
        rates = y[known].groupby(df.loc[known, col.name]).mean()
        auc = auc_vs_target(df.loc[known, col.name].map(rates), y[known])
        if auc is not None and auc >= config.LEAKAGE_AUC:
            flags.append(_leakage_flag(col, auc))

    # Structural redundancy: a 0/1 indicator that equals (amount > 0).
    taken: set[frozenset[str]] = set()
    indicators = [c for c in numeric if c.type == "binary" and set(df[c.name].dropna().unique()) <= {0, 1}]
    amounts = [c for c in numeric if c.type == "continuous"]
    for ind in indicators:
        for amt in amounts:
            both = df[[ind.name, amt.name]].dropna()
            if both.empty or (both[amt.name] > 0).all() or (both[amt.name] == 0).all():
                continue
            agreement = float(((both[ind.name] == 1) == (both[amt.name] > 0)).mean())
            if agreement >= config.STRUCTURAL_AGREEMENT:
                profile.structural_pairs.append((ind.name, amt.name))
                taken.add(frozenset((ind.name, amt.name)))
                flags.append(
                    {
                        "column": ind.name,
                        "related": [amt.name],
                        "kind": "redundant",
                        "level": "warn",
                        "message": f"'{ind.label}' matches '{amt.label} above zero' in "
                        f"{agreement:.1%} of rows where both are known, so the two carry almost "
                        "the same information. Both are kept and tested jointly, because their "
                        "separate odds ratios will be imprecise.",
                    }
                )

    # Near-duplicate predictors.
    if len(numeric) > 1:
        corr = df[[c.name for c in numeric]].corr()
        names = list(corr.columns)
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                if frozenset((a, b)) in taken:
                    continue
                r = corr.loc[a, b]
                if pd.notna(r) and abs(r) >= config.HIGH_CORRELATION:
                    flags.append(
                        {
                            "column": a,
                            "related": [b],
                            "kind": "redundant",
                            "level": "warn",
                            "message": f"'{profile.info(a).label}' and '{profile.info(b).label}' are "
                            f"almost duplicates (correlation {r:.2f}). Both are kept and tested jointly.",
                        }
                    )

    # Rare binary predictors: the estimate will be imprecise.
    for col in predictors:
        if col.type != "binary":
            continue
        counts = df[col.name].value_counts()
        if len(counts) != 2:
            continue
        minority_level, minority = counts.index[-1], int(counts.iloc[-1])
        fraction = minority / int(counts.sum())
        if fraction < config.RARE_FRACTION:
            flags.append(
                {
                    "column": col.name,
                    "related": [],
                    "kind": "rare",
                    "level": "warn",
                    "message": f"Only {minority} rows ({fraction:.1%}) have '{col.label}' = "
                    f"{level_text(minority_level)}. The estimate for it will be imprecise, "
                    "so expect a wide confidence interval.",
                }
            )


def glance_block(profile: Profile, rows: int) -> dict:
    predictors = profile.predictors()
    excluded = [c for c in profile.columns if c.role == "excluded"]
    positive_fraction = profile.counts["positive"] / rows
    warn = any(f["level"] == "warn" for f in profile.flags)

    text = (
        f"Target: {profile.target} ({positive_fraction:.1%} positive). "
        f"{len(predictors)} usable predictors"
    )
    if excluded:
        text += f", {len(excluded)} column(s) set aside"
    text += f"; {len(profile.flags)} flag(s) worth reading." if profile.flags else "; nothing unusual flagged."

    return {
        "verdict": {"level": "warn" if warn else "pass", "text": text},
        "columns": [
            {
                "name": c.name,
                "label": c.label,
                "type": c.type,
                "role": c.role,
                "roleReason": c.role_reason,
                "roleSource": c.role_source,
                "missing": c.missing,
                "distinct": c.distinct,
                "levels": c.levels,
                "toggle": column_toggle(c),
                "referenceChoices": reference_choices(c, profile.fill),
            }
            for c in profile.columns
        ],
        "target": {
            "name": profile.target,
            "reason": profile.target_reason,
            "negativeLabel": profile.negative_label,
            "positiveLabel": profile.positive_label,
            "counts": profile.counts,
            # What the visitor may pick instead: any column with two values, and either value as the event.
            "candidates": [{"name": n, "label": profile.info(n).label} for n in profile.outcome_columns],
            "events": [
                {"level": profile.event_levels[1], "label": profile.positive_label, "isEvent": True},
                {"level": profile.event_levels[0], "label": profile.negative_label, "isEvent": False},
            ],
        },
        "flags": profile.flags,
    }