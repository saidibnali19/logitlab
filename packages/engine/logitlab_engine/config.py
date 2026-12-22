"""Thresholds and display metadata. Change a rule here, not in the logic."""

ENGINE_VERSION = "0.1.0"
SCHEMA_VERSION = 1

# Uploads (version 2)
UPLOAD_MAX_BYTES = 5_000_000  # a file bigger than this is refused before it is read
UPLOAD_MAX_ROWS = 50_000
UPLOAD_MAX_COLUMNS = 60

# Column typing
CATEGORICAL_MAX_LEVELS = 5  # integer-coded columns with up to this many levels
TEXT_MAX_LEVELS = 12  # text columns with more levels are treated as free text

# Imputation
SKEW_THRESHOLD = 1.0  # |skewness| above this -> median, otherwise mean
HIGH_MISSING_FRACTION = 0.05  # a column missing more than this earns a warning
MANY_DUPLICATES_FRACTION = 0.10  # more duplicate rows than this share is explained, not just counted

# Flags
RARE_FRACTION = 0.01  # a binary predictor with a minority group below this
ONE_SIDED_MIN_ROWS = 20  # a column filled in for fewer rows than this is too thin to judge
ONE_SIDED_P = 0.001  # chance of all its values landing in one outcome group by luck, below which it is set aside
LEAKAGE_AUC = 0.95  # a single predictor this good (or this bad) looks like leakage
HIGH_CORRELATION = 0.90  # near-duplicate predictors
STRUCTURAL_AGREEMENT = 0.99  # "indicator equals (amount > 0)" agreement

# Outliers
IQR_FENCE = 1.5


# Assumption checks
MIN_EPV = 10  # events per term needed for a stable model
REFUSE_EPV = 5  # below this the analysis is refused
VIF_LIMIT = 5.0
GROUP_CORRELATION = 0.6  # predictors correlated at least this much are tested together
BOX_TIDWELL_ALPHA = 0.05  # divided by the number of continuous predictors tested
COOKS_LIMIT = 1.0  # Cook's distance above this warns
HISTOGRAM_BINS = 20


# Model and sensitivity
FIT_SPREAD_RANGE = (1e-3, 1e4)  # a column whose standard deviation is outside this is fitted on a friendlier scale
CONFIDENCE_Z = 1.959964  # 95% interval
SENSITIVITY_BT_P = 0.10  # predictors with a raw Box-Tidwell p below this get a spline comparison
SPLINE_KNOT_QUANTILES = (0.05, 0.35, 0.65, 0.95)  # four knots give a 3-df natural spline
CURVE_POINTS = 50
BINNED_POINTS = 10
MATTERS_DELTA_AIC = 4.0  # a spline must beat the line by more than this to matter
MATTERS_OR_CHANGE = 0.10  # or move another odds ratio by more than this fraction
INFLUENCE_REFIT_FRACTION = 0.01  # share of the most influential rows removed in the stretch refit


# Performance
SPLIT_SEED = 42
TEST_FRACTION = 0.2
CV_FOLDS = 5
CURVE_MAX_POINTS = 100  # ROC and precision-recall curves are thinned to about this many points
CALIBRATION_BINS = 10
CALIBRATION_SLOPE_RANGE = (0.8, 1.2)  # a slope outside this means predictions are too extreme or too cautious
HOSMER_ALPHA = 0.05

TARGET_HINTS = (
    "chd",
    "target",
    "outcome",
    "label",
    "class",
    "churn",
    "survived",
    "disease",
    "default",
    "fraud",
    "response",
)

# Units that change in the singular, so a sentence can say "per year", not "per 1 years".
UNIT_SINGULAR = {
    "years": "year",
    "cigarettes": "cigarette",
}


def sample_notes(rows: int, changed: int = 0, preparation: tuple[str, ...] = ()) -> list[str]:
    """Plain notes about how the sample analysis was run. Changed choices make the usual notes untrue, so they replace them."""
    if changed:
        plural = "choice differs" if changed == 1 else "choices differ"
        return [
            f"{changed} {plural} from the automatic ones, so these numbers are not the standard example's. "
            "The decision log lists each change.",
            "Coefficients come from an unweighted fit on the rows that were used, with no class weighting.",
        ]
    # A prepared file was filtered before the engine saw it, so "no rows are removed" would be half the story.
    rows_note = (
        f"All {rows:,} rows of this prepared file are used. The engine removes none."
        if preparation
        else f"All {rows:,} rows are used. No rows are removed."
    )
    return [
        *preparation,
        rows_note,
        "No predictor is removed. When an assumption check fails, the tool warns "
        "and runs a sensitivity check instead of dropping the predictor.",
        "Coefficients come from an unweighted fit on all rows, with no class weighting.",
    ]