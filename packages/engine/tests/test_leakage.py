"""A column that is only filled in for one outcome is the outcome in disguise: set aside, logged, and put-back-able."""

import unittest

import numpy as np
import pandas as pd

from helpers import analyse, expected_coefficients, framingham, script_coefficients
from logitlab_engine.options import Options, OptionsError
from logitlab_engine.pipeline import run_analysis


def with_follow_up() -> pd.DataFrame:
    """Framingham plus a column only recorded for people who went on to have CHD."""
    df = framingham().copy()
    rng = np.random.default_rng(3)
    df["follow_up_visits"] = np.where(df["TenYearCHD"] == 1, rng.integers(1, 9, len(df)), np.nan)
    return df


class OneSidedColumns(unittest.TestCase):
    def test_it_is_set_aside_flagged_and_logged_automatically(self):
        result = analyse(with_follow_up())
        column = next(c for c in result["dataGlance"]["columns"] if c["name"] == "follow_up_visits")
        self.assertEqual((column["role"], column["roleSource"]), ("excluded", "auto"))
        self.assertIn("only one outcome", column["roleReason"])
        flag = next(f for f in result["dataGlance"]["flags"] if f["column"] == "follow_up_visits")
        self.assertEqual(flag["kind"], "leakage")
        entry = next(e for e in result["hygiene"]["decisionLog"] if "Follow up visits" in e["decision"])
        self.assertTrue(entry["automatic"])
        self.assertEqual(entry["alternative"], "putting it back in the model")
        self.assertNotIn("follow_up_visits", {c["term"] for c in result["model"]["coefficients"]})

    def test_the_other_results_do_not_move(self):
        base, extra = analyse(), analyse(with_follow_up())
        self.assertEqual(base["model"]["coefficients"], extra["model"]["coefficients"])
        self.assertEqual(base["performance"]["auc"], extra["performance"]["auc"])

    def test_a_real_predictor_with_gaps_in_both_outcomes_is_untouched(self):
        # Framingham's glucose is missing for 9% of rows, in both outcome groups.
        result = analyse()
        glucose = next(c for c in result["dataGlance"]["columns"] if c["name"] == "glucose")
        self.assertEqual(glucose["role"], "predictor")

    def test_a_thin_column_is_not_judged(self):
        df = framingham().copy()
        df["rare_note"] = np.nan
        df.loc[df.index[df["TenYearCHD"] == 1][:5], "rare_note"] = 1.0
        result = analyse(df)
        self.assertNotIn("rare_note", {f["column"] for f in result["dataGlance"]["flags"]})


class NearPerfectCategories(unittest.TestCase):
    def frame(self, flip: float) -> pd.DataFrame:
        """Framingham plus a Yes/No text column that copies the outcome, with a share of rows flipped."""
        df = framingham().copy()
        rng = np.random.default_rng(5)
        copy = np.where(df["TenYearCHD"] == 1, "Yes", "No")
        flipped = rng.random(len(df)) < flip
        df["recorded_as"] = np.where(flipped, np.where(copy == "Yes", "No", "Yes"), copy)
        return df

    def test_a_text_column_that_copies_the_outcome_is_flagged_but_kept(self):
        result = analyse(self.frame(0.01))
        flag = next(f for f in result["dataGlance"]["flags"] if f["column"] == "recorded_as")
        self.assertEqual((flag["kind"], flag["level"]), ("leakage", "warn"))
        column = next(c for c in result["dataGlance"]["columns"] if c["name"] == "recorded_as")
        self.assertEqual(column["role"], "predictor")  # a warning, never a silent drop

    def test_a_weak_category_is_not_flagged(self):
        result = analyse(self.frame(0.5))
        self.assertNotIn("recorded_as", {f["column"] for f in result["dataGlance"]["flags"]})

    def test_framingham_gets_no_leakage_flags(self):
        self.assertEqual([f for f in analyse()["dataGlance"]["flags"] if f["kind"] == "leakage"], [])


class PuttingItBack(unittest.TestCase):
    def test_it_enters_the_model_and_the_choice_is_recorded(self):
        df = with_follow_up()
        result = analyse(df, Options(include=("follow_up_visits",)))
        self.assertIn("follow_up_visits", {c["term"] for c in result["model"]["coefficients"]})
        self.assertEqual(result["meta"]["choicesChanged"], 1)
        entry = next(e for e in result["hygiene"]["decisionLog"] if e["decision"].startswith("Put back"))
        self.assertFalse(entry["automatic"])
        column = next(c for c in result["dataGlance"]["columns"] if c["name"] == "follow_up_visits")
        self.assertEqual((column["role"], column["roleSource"]), ("predictor", "user"))

    def test_the_generated_script_reproduces_the_model(self):
        df = with_follow_up()
        result = analyse(df, Options(include=("follow_up_visits",)))
        script, expected = script_coefficients(result, df), expected_coefficients(result)
        self.assertEqual(set(script), set(expected))
        for name, value in expected.items():
            self.assertAlmostEqual(script[name], value, places=6)

    def test_only_a_set_aside_column_can_be_put_back(self):
        with self.assertRaises(OptionsError):
            run_analysis(framingham(), "F", "sample", options=Options(include=("glucose",)))

    def test_it_cannot_be_both_left_out_and_put_back(self):
        with self.assertRaises(OptionsError):
            run_analysis(with_follow_up(), "F", "sample", options=Options(exclude=("follow_up_visits",)))

    def test_the_client_json_accepts_include_and_rejects_typos(self):
        self.assertEqual(Options.from_dict({"include": ["a"]}).include, ("a",))
        with self.assertRaises(OptionsError):
            Options.from_dict({"includes": ["a"]})


if __name__ == "__main__":
    unittest.main()
