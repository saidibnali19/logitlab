"""The analysis entry point. Grows block by block; later steps add more blocks."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from . import config
from .assumptions import build_assumptions
from .dataset import DatasetMeta
from .design import build_design
from .eda import eda_block
from .hygiene import Imputer, hygiene_block, outlier_fences
from .logit import LogitFit
from .model import curve_blocks, model_block
from .options import Options, OptionsError
from .performance import performance_block
from .profile import Profile, build_profile, choose_target, encode_target, event_levels, glance_block, outcome_columns
from .script import script_block
from .sensitivity import sensitivity_block
from .spline import SplineBasis, fit_bases
from .takeaways import refused_takeaways, takeaways_block
from .whatif import whatif_block


@dataclass
class Prepared:
    """Everything later steps need, so nothing is recomputed."""

    data: pd.DataFrame  # target-complete rows, target recoded to 0/1, capped if the visitor chose that
    profile: Profile
    imputer: Imputer  # fitted on all rows (used for the inference model)
    imputed: pd.DataFrame  # data with gaps filled
    design: pd.DataFrame | None = None  # design matrix with a constant first
    terms: list[dict] | None = None  # the contract's Term list
    y: pd.Series | None = None
    fit: LogitFit | None = None  # the full-data logistic fit
    # What the decision log and the reproducible script need to tell the same story.
    read_rows: int = 0
    removed_duplicates: int = 0
    uncapped: pd.DataFrame | None = None  # the data before capping, when the visitor chose to cap
    automatic_imputer: Imputer | None = None  # what the automatic fill would have been
    automatic_target: str | None = None
    event_changed: bool = False
    bases: dict[str, SplineBasis] | None = None  # knots for the columns modelled with a curve


def _sorted_values(series: pd.Series) -> list:
    return sorted(series.dropna().unique(), key=lambda v: (str(type(v)), v))


def check_columns(df: pd.DataFrame) -> None:
    """Refuses a file whose columns would quietly break the model, with a message that says what to change."""
    if "const" in df.columns:
        raise ValueError(
            "A column is named 'const', which the model reserves for its intercept. Rename that column and try again."
        )
    if df.columns.duplicated().any():
        names = ", ".join(f"'{c}'" for c in df.columns[df.columns.duplicated()].unique()[:5])
        raise ValueError(f"Some column names appear more than once ({names}). Give each column its own name.")
    numeric = df.select_dtypes(include="number")
    infinite = [c for c in numeric.columns if np.isinf(numeric[c].to_numpy(dtype=float, na_value=np.nan)).any()]
    if infinite:
        names = ", ".join(f"'{c}'" for c in infinite[:5])
        raise ValueError(
            f"{names} contain infinite values (inf or -inf). Replace them with blanks or real numbers and try again."
        )


def _take_logs(data: pd.DataFrame, target: str, options: Options) -> dict[str, float]:
    """Replaces each chosen column with its natural logarithm, and returns the amount added first.

    Logarithms need strictly positive values, so a column with zeros or negatives is shifted up first
    (the same rule the linearity test uses). Done before anything else looks at the column, so the
    fences, gaps and model all see the logged values.
    """
    shifts: dict[str, float] = {}
    for column in options.log:
        if column not in data.columns:
            raise OptionsError(f"The column '{column}' does not exist in this file.")
        series = data[column]
        if column == target:
            raise OptionsError(f"'{target}' is the outcome, so choices about transforming it do not apply.")
        if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            raise OptionsError(f"'{column}' is not a number, so it cannot be log-transformed.")
        low = float(series.min()) if series.notna().any() else 1.0
        shifts[column] = 0.0 if low > 0 else 1.0 - low
        data[column] = np.log(series.astype(float) + shifts[column])
    return shifts


def prepare(
    df: pd.DataFrame, options: Options | None = None, meta: DatasetMeta | None = None
) -> tuple[Prepared, int, int]:
    options = options or Options()
    meta = meta or DatasetMeta()
    check_columns(df)
    declared = (meta.target, meta.target_reason) if meta.target else None
    read_rows = len(df)
    duplicates = int(df.duplicated().sum())
    removed_duplicates = 0
    if options.remove_duplicates and duplicates:
        df = df.drop_duplicates().reset_index(drop=True)
        removed_duplicates = duplicates

    try:
        automatic = choose_target(df, None, declared)
    except ValueError:
        automatic = None  # no obvious outcome: only a chosen one can work
    if options.target is not None and (automatic is None or options.target != automatic[0]):
        name, reason = choose_target(df, options.target, declared)
        target_user = True
    else:
        name, reason = automatic if automatic is not None else choose_target(df, None, declared)
        target_user = False

    data = df.copy()
    dropped = int(data[name].isna().sum())
    data = data[data[name].notna()].reset_index(drop=True)

    # The dataset's words for the two outcomes describe the outcome it was prepared around (the one
    # chosen automatically), not a different column the visitor picked.
    words = meta.target_labels if automatic is not None and name == automatic[0] else None
    y, negative, positive, positive_value = encode_target(data[name], name, options.event, words)
    event_changed = options.event is not None and positive_value != _sorted_values(data[name])[1]
    data[name] = y.astype(int)

    logged = _take_logs(data, name, options)
    profile = build_profile(data, data[name], name, reason, negative, positive, options, positive_value, target_user, meta)
    profile.log = logged
    profile.outcome_columns = outcome_columns(df)
    profile.event_levels = event_levels(df[name], positive_value)

    uncapped = None
    if options.cap_outliers:
        uncapped = data.copy()
        for col in profile.predictors():
            if col.type != "continuous":
                continue
            values = data[col.name].dropna()
            low, high = outlier_fences(values)
            if ((values < low) | (values > high)).any():
                profile.cap[col.name] = (low, high)
                data[col.name] = data[col.name].clip(low, high)

    imputer = Imputer.fit(data, profile)
    imputed = imputer.transform(data)
    prepared = Prepared(
        data,
        profile,
        imputer,
        imputed,
        read_rows=read_rows,
        removed_duplicates=removed_duplicates,
        uncapped=uncapped,
        automatic_imputer=Imputer.fit(data, profile, automatic=True) if profile.fill else imputer,
        automatic_target=automatic[0] if automatic else None,
        event_changed=event_changed,
    )
    return prepared, dropped, duplicates


def run_analysis(
    df: pd.DataFrame,
    dataset_name: str,
    source: str = "sample",
    target: str | None = None,
    csv_name: str = "data.csv",
    options: Options | None = None,
    dataset: DatasetMeta | None = None,
) -> tuple[dict, Prepared]:
    options = options or Options()
    dataset = dataset or DatasetMeta()
    if target is not None and options.target is None:
        options = replace(options, target=target)
    prepared, dropped, duplicates = prepare(df, options, dataset)
    profile, data = prepared.profile, prepared.data
    rows = len(data)

    hygiene = hygiene_block(
        prepared.data,
        profile,
        prepared.imputer,
        prepared.imputed,
        dropped,
        duplicates,
        read_rows=prepared.read_rows,
        removed_duplicates=prepared.removed_duplicates,
        uncapped=prepared.uncapped,
        automatic_imputer=prepared.automatic_imputer,
        automatic_target=prepared.automatic_target,
        event_changed=prepared.event_changed,
    )
    changed = sum(1 for entry in hygiene["decisionLog"] if not entry["automatic"])

    meta = {
        "schemaVersion": config.SCHEMA_VERSION,
        "engineVersion": config.ENGINE_VERSION,
        "datasetName": dataset_name,
        "source": source,
        "rows": rows,
        "columns": int(data.shape[1]),
        "events": profile.counts["positive"],
        "prevalence": profile.counts["positive"] / rows,
        "status": "complete",
        "refusal": None,
        "notes": config.sample_notes(rows, changed, dataset.preparation) if source == "sample" else [],
        "choicesChanged": changed,
    }

    prepared.bases = fit_bases(prepared.imputed, profile)
    prepared.design, prepared.terms = build_design(prepared.imputed, profile, prepared.bases)
    prepared.y = prepared.data[profile.target]

    assumptions, refusal, fit = build_assumptions(prepared.design, prepared.y, prepared.terms, prepared.imputed, profile)
    prepared.fit = fit
    if refusal is not None:
        meta["status"] = "refused"
        meta["refusal"] = refusal

    result = {
        "meta": meta,
        "dataGlance": glance_block(profile, rows),
        "hygiene": hygiene,
        "eda": eda_block(prepared.imputed, profile),
        "assumptions": assumptions,
    }

    if refusal is None and fit is not None:
        outcome = profile.positive_label
        exclusions = [
            {"column": c.name, "reason": c.role_reason}
            for c in profile.columns
            if c.role == "excluded" and c.role_source == "user"
        ]
        curves = curve_blocks(fit, prepared.bases, prepared.imputed, profile, outcome)
        result["model"] = model_block(fit, prepared.terms, prepared.y, outcome, exclusions, curves)
        result["sensitivity"] = sensitivity_block(
            prepared.design, prepared.y, prepared.terms, fit, prepared.imputed, prepared.data, profile, assumptions
        )
        result["performance"] = performance_block(prepared.data, profile)
        result["whatIf"] = whatif_block(prepared.design, prepared.terms, fit, prepared.imputed, prepared.data, profile, prepared.bases)
        result["takeaways"] = takeaways_block(result, dataset.caveats)
        result["takeaways"]["script"] = script_block(df, prepared, dataset_name, csv_name)
    else:
        result["model"] = result["sensitivity"] = result["performance"] = result["whatIf"] = None
        result["takeaways"] = refused_takeaways(refusal or {"title": "No model", "message": "A model could not be fitted."})
    return result, prepared
