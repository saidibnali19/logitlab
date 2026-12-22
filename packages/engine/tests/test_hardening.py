"""Awkward files must end in a result, a clear refusal, or a plain-English error: never a raw traceback.

Uploads (version 2) will send anything. These are the shapes that used to crash or mislead.
"""

import json
import unittest
import warnings

import numpy as np
import pandas as pd

from logitlab_engine.options import Options
from logitlab_engine.pipeline import run_analysis
from logitlab_engine.serialize import clean
from logitlab_engine.validate import validate_result

N = 400


def frame() -> pd.DataFrame:
    """Two real predictors, one category and a yes/no outcome that depends on the first two."""
    rng = np.random.default_rng(0)
    x1, x2 = rng.normal(size=N), rng.normal(size=N)
    y = (rng.random(N) < 1 / (1 + np.exp(-(0.8 * x1 - 0.5 * x2)))).astype(int)
    return pd.DataFrame({"x1": x1, "x2": x2, "grp": rng.choice(["a", "b", "c"], N), "y": y})


def analyse(df: pd.DataFrame, options: Options | None = None) -> dict:
    """The result as a client would read it, checked against the contract."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result, _ = run_analysis(df, "Test data", "upload", options=options)
    plain = json.loads(json.dumps(clean(result)))
    problems = validate_result(plain)
    assert not problems, problems
    return plain


class NothingToModel(unittest.TestCase):
    def test_an_outcome_alone_is_refused_not_a_crash(self):
        result = analyse(frame()[["y"]])
        self.assertEqual(result["meta"]["status"], "refused")
        self.assertEqual(result["meta"]["refusal"]["check"], "predictors")

    def test_a_file_of_only_ids_and_constants_is_refused(self):
        df = pd.DataFrame({"row_id": range(N), "same": 1, "y": frame()["y"]})
        result = analyse(df)
        self.assertEqual(result["meta"]["refusal"]["check"], "predictors")
        self.assertIn("set aside", result["meta"]["refusal"]["message"])


class FindingTheOutcome(unittest.TestCase):
    def test_a_lone_yes_no_column_is_the_outcome_wherever_it_sits(self):
        df = frame()
        df.insert(0, "y", df.pop("y"))  # first, not last, and not named like an outcome
        df["later"] = np.arange(N) * 1.5
        result = analyse(df)
        target = next(c for c in result["dataGlance"]["columns"] if c["role"] == "target")
        self.assertEqual(target["name"], "y")
        self.assertIn("only column", target["roleReason"])

    def test_several_candidates_ask_for_a_choice_and_name_them(self):
        df = frame().assign(flag=np.arange(N) % 2).assign(more=np.arange(N) % 3)
        df = df[["x1", "y", "flag", "x2", "more"]]  # two binary columns, neither last nor named like an outcome
        with self.assertRaises(ValueError) as caught:
            analyse(df)
        self.assertIn("Several columns", str(caught.exception))
        self.assertIn("'y'", str(caught.exception))

    def test_a_chosen_outcome_settles_it(self):
        df = frame().assign(flag=np.arange(N) % 2)[["x1", "y", "flag", "x2"]]
        result = analyse(df, Options(target="y"))
        self.assertEqual(result["meta"]["status"], "complete")

    def test_no_binary_column_says_so(self):
        for df in (frame().assign(y=np.arange(N) % 3), frame().assign(y=1), frame().head(0)):
            with self.assertRaises(ValueError) as caught:
                analyse(df)
            self.assertIn("no binary outcome", str(caught.exception))


class ColumnsThatWouldBreakTheModel(unittest.TestCase):
    def test_a_column_called_const_is_refused_because_it_would_replace_the_intercept(self):
        with self.assertRaises(ValueError) as caught:
            analyse(frame().rename(columns={"x1": "const"}))
        self.assertIn("'const'", str(caught.exception))

    def test_repeated_column_names_are_refused(self):
        df = pd.concat([frame(), frame()[["x1"]]], axis=1)
        with self.assertRaises(ValueError) as caught:
            analyse(df)
        self.assertIn("more than once", str(caught.exception))

    def test_infinite_values_are_refused_and_the_column_is_named(self):
        df = frame()
        df.loc[5, "x1"] = np.inf
        with self.assertRaises(ValueError) as caught:
            analyse(df)
        self.assertIn("'x1'", str(caught.exception))
        self.assertIn("infinite", str(caught.exception))


class UnitsDoNotDecideTheAnswer(unittest.TestCase):
    def test_the_same_effect_in_tiny_or_huge_units_gives_the_same_model(self):
        reference = analyse(frame())
        base = {c["term"]: c for c in reference["model"]["coefficients"]}
        for factor in (1e-9, 1e12):
            df = frame().assign(x2=frame()["x2"] * factor)
            result = analyse(df)
            self.assertEqual(result["meta"]["status"], "complete", factor)
            got = {c["term"]: c for c in result["model"]["coefficients"]}
            self.assertAlmostEqual(got["x2"]["orStd"], base["x2"]["orStd"], places=5)
            self.assertAlmostEqual(got["x2"]["pValue"], base["x2"]["pValue"], places=5)
            self.assertAlmostEqual(result["performance"]["auc"]["test"], reference["performance"]["auc"]["test"], places=4)

    def test_a_real_separation_is_still_refused(self):
        result = analyse(frame().assign(leak=frame()["y"] * 10.0))
        self.assertEqual(result["meta"]["refusal"]["check"], "separation")


class OddShapesThatShouldStillWork(unittest.TestCase):
    def completes(self, df: pd.DataFrame, **options):
        result = analyse(df, Options(**options) if options else None)
        self.assertEqual(result["meta"]["status"], "complete")
        return result

    def test_a_predictor_with_no_values_at_all(self):
        self.completes(frame().assign(empty=np.nan))

    def test_a_date_column(self):
        self.completes(frame().assign(when=pd.date_range("2020-01-01", periods=N, freq="D")))

    def test_yes_no_text_and_true_false_outcomes(self):
        self.completes(frame().assign(y=np.where(frame()["y"] == 1, "Yes", "No")))
        self.completes(frame().assign(y=frame()["y"].astype(bool)))

    def test_names_with_brackets_spaces_and_accents(self):
        result = self.completes(frame().rename(columns={"x1": "x[1]", "x2": "a b-c/é"}))
        self.assertIn("x[1]", {c["term"] for c in result["model"]["coefficients"]})

    def test_numbers_stored_as_text_categories(self):
        self.completes(frame().assign(code=np.random.default_rng(1).choice(["1", "2", "3"], N)))

    def test_every_row_repeated(self):
        self.completes(pd.concat([frame().head(50)] * 8, ignore_index=True))

    def test_too_few_events_is_a_refusal_with_a_reason(self):
        result = analyse(frame().assign(y=(np.arange(N) < 8).astype(int)))
        self.assertEqual(result["meta"]["refusal"]["check"], "sample-size")
        self.assertIn("events", result["meta"]["refusal"]["message"])

    def test_two_identical_columns_are_refused_with_both_named(self):
        result = analyse(frame().assign(x1_copy=frame()["x1"]))
        self.assertEqual(result["meta"]["refusal"]["check"], "multicollinearity")


if __name__ == "__main__":
    unittest.main()
