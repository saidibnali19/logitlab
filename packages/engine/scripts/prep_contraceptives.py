"""Cleans the Kenya contraceptive survey into a small CSV the engine can read.

Usage (from packages/engine):
    python scripts/prep_contraceptives.py <contraceptives.xlsx> [out.csv]

Needs `openpyxl` to read the Excel file. It is a prep-only dependency, so it is
not in requirements.txt: the engine itself never reads Excel.

The output goes to `out/` (git-ignored) by default. The survey's terms of use
have not been checked, so the cleaned data is not committed or published.
"""

import sys
from pathlib import Path

import pandas as pd

ENGINE = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ENGINE / "out" / "contraceptives_clean.csv"

# Survey answers arrive as "1. Yes". Each map lists every label we expect, so a
# surprise label stops the script instead of becoming a silent blank.
YES_NO = {"1. Yes": 1, "0. No": 0}
URBAN = {"1. URBAN": 1, "2. RURAL": 0}
SCHOOL = {
    "0. never": "Never",
    "1. primary": "Primary",
    "2. post-primary_vocational": "Post-primary vocational",
    "3. secondary_A_level": "Secondary",
    "4. college": "College",
    "5. Univerisity": "University",  # the typo is in the source file
}
MARITAL = {
    "1. Yes, currently married": "Married",
    "2. Yes, living with a man": "Living with partner",
    "3. Not currently in union: Divorced / separated": "Divorced or separated",
    "4. Not currently in union: Widow": "Widowed",
    "5. No, never in union": "Never in union",
}
# Codes that mean "no answer", not a category. They become blanks.
NO_ANSWER = {"-99. No response", "-88. Unsure"}


def recode(series: pd.Series, mapping: dict, name: str) -> pd.Series:
    """Maps labels to clean values, turns no-answer codes into blanks, rejects anything new."""
    unknown = set(series.dropna().unique()) - set(mapping) - NO_ANSWER
    if unknown:
        raise ValueError(f"{name}: unexpected labels {sorted(unknown)}")
    return series.map(mapping)


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Returns the model-ready table and a plain-English account of every row dropped."""
    notes = [f"Started with {len(raw):,} rows."]

    # Women who did not consent were never asked anything else.
    consented = raw["consent_obtained"] == "1. Yes"
    notes.append(f"Dropped {(~consented).sum():,} rows: consent not given.")

    # Pregnant women were not asked about current use, so their outcome is blank
    # by design. Filling it in would invent an answer.
    pregnant = consented & (raw["pregnant"] == "1. Yes")
    notes.append(f"Dropped {pregnant.sum():,} rows: pregnant, so not asked about current use.")

    kept = raw[consented & ~pregnant]
    out = pd.DataFrame(
        {
            "current_user": recode(kept["current_user"], YES_NO, "current_user"),
            "age": kept["age"],  # whole years
            "school": recode(kept["school"], SCHOOL, "school"),
            "marital_status": recode(kept["marital_status"], MARITAL, "marital_status"),
            "urban": recode(kept["ur"], URBAN, "ur"),
        }
    )

    # "-99. No response" on the outcome is a real non-answer: drop, don't guess.
    no_outcome = out["current_user"].isna()
    notes.append(f"Dropped {no_outcome.sum():,} rows: outcome answered 'No response'.")
    out = out[~no_outcome].astype({"current_user": int, "age": int})

    blanks = out.isna().sum()
    blanks = blanks[blanks > 0]
    for column, count in blanks.items():
        notes.append(f"Left {count:,} blank in {column} ('No response'); the engine fills it and logs it.")
    notes.append(f"Finished with {len(out):,} rows and {out.shape[1]} columns.")
    return out.reset_index(drop=True), notes


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    source = Path(sys.argv[1])
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT

    raw = pd.read_excel(source)
    result, notes = clean(raw)
    target.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(target, index=False)

    print("\n".join(notes))
    rate = result["current_user"].mean()
    print(f"Current use: {rate:.1%} yes ({int(result['current_user'].sum()):,} of {len(result):,}).")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
