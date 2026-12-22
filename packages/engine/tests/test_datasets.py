"""A dataset's own description drives labels, outcome and notes; nothing is assumed from Framingham."""

import importlib.util
import json
import unittest

import pandas as pd

from helpers import ENGINE, SAMPLES, framingham
from logitlab_engine.dataset import DatasetMeta
from logitlab_engine.options import Options
from logitlab_engine.pipeline import run_analysis
from logitlab_engine.serialize import clean


def survey_result() -> dict:
    meta = DatasetMeta.load("contraceptives")
    df = pd.read_csv(SAMPLES / "contraceptives.csv")
    result, _ = run_analysis(df, meta.name, "sample", csv_name="contraceptives.csv", dataset=meta)
    return json.loads(json.dumps(clean(result)))


class ContraceptiveSurvey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = survey_result()

    def test_matches_the_committed_result(self):
        committed = json.loads((SAMPLES / "contraceptives.result.json").read_text(encoding="utf-8"))
        self.assertEqual(self.result, committed)

    def test_the_declared_outcome_is_the_automatic_choice(self):
        glance = self.result["dataGlance"]
        target = next(c for c in glance["columns"] if c["role"] == "target")
        self.assertEqual(target["name"], "current_user")
        self.assertEqual(target["roleSource"], "auto")
        self.assertEqual(self.result["meta"]["choicesChanged"], 0)

    def test_the_outcome_is_read_in_words_not_as_a_zero_or_one(self):
        positive = self.result["model"]["coefficients"][0]["interpretation"]
        self.assertIn("Currently using contraception", positive)

    def test_the_notes_and_caveats_say_who_is_in_the_file(self):
        notes = " ".join(self.result["meta"]["notes"])
        self.assertIn("pregnant", notes)
        self.assertNotIn("No rows are removed", notes)
        self.assertTrue(any("survey weights" in c for c in self.result["takeaways"]["caveats"]))

    def test_many_matching_rows_are_explained_not_just_counted(self):
        log = {e["step"] + e["decision"]: e["reason"] for e in self.result["hygiene"]["decisionLog"]}
        duplicates = next(reason for key, reason in log.items() if "duplicate" in key)
        self.assertIn("different people", duplicates)


class AgeCurveOnTheSurvey(unittest.TestCase):
    """The case that motivated the remedy: use rises, peaks in the late twenties or thirties, then falls."""

    @classmethod
    def setUpClass(cls):
        meta = DatasetMeta.load("contraceptives")
        df = pd.read_csv(SAMPLES / "contraceptives.csv")
        result, _ = run_analysis(
            df, meta.name, "sample", csv_name="contraceptives.csv", dataset=meta, options=Options(spline=("age",))
        )
        cls.result = json.loads(json.dumps(clean(result)))
        cls.straight = survey_result()

    def test_it_matches_the_committed_curve_preview(self):
        committed = json.loads((SAMPLES / "contraceptives-curve.result.json").read_text(encoding="utf-8"))
        self.assertEqual(self.result, committed)

    def test_the_curve_peaks_in_the_prime_childbearing_years(self):
        curve = self.result["model"]["curves"][0]
        self.assertTrue(25 <= curve["highest"]["x"] <= 35)
        self.assertLess(curve["lowest"]["or"], 0.5)
        self.assertLess(curve["pValue"], 0.001)
        self.assertLess(curve["curvaturePValue"], 0.001)  # it is clearly not a straight line

    def test_the_curve_fits_better_and_the_misfit_warning_goes(self):
        self.assertLess(self.result["model"]["fit"]["aic"], self.straight["model"]["fit"]["aic"] - 100)
        self.assertGreater(self.result["performance"]["calibration"]["hosmerLemeshow"]["pValue"], 0.05)
        self.assertLess(self.straight["performance"]["calibration"]["hosmerLemeshow"]["pValue"], 0.05)


class NothingIsAssumedFromFramingham(unittest.TestCase):
    def test_without_a_description_labels_are_prettified_and_units_absent(self):
        result, _ = run_analysis(framingham(), "Some data", "sample")
        columns = {c["name"]: c for c in result["dataGlance"]["columns"]}
        self.assertEqual(columns["male"]["label"], "Male")
        self.assertNotEqual(columns["TenYearCHD"]["label"], "10-year CHD")
        age = next(c for c in result["model"]["coefficients"] if c["term"] == "age")
        self.assertIn("one-unit increase", age["interpretation"])
        self.assertNotIn("years", age["interpretation"])


class PrepScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("prep", ENGINE / "scripts" / "prep_contraceptives.py")
        cls.prep = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.prep)

    def raw(self, **overrides) -> pd.DataFrame:
        row = {
            "consent_obtained": "1. Yes", "pregnant": "0. No", "current_user": "1. Yes", "age": 30.0,
            "school": "1. primary", "marital_status": "1. Yes, currently married", "ur": "1. URBAN",
        }
        return pd.DataFrame([{**row, **overrides}])

    def test_labels_become_clean_values(self):
        out, _ = self.prep.clean(self.raw())
        self.assertEqual(out.iloc[0].to_dict(), {
            "current_user": 1, "age": 30, "school": "Primary", "marital_status": "Married", "urban": 1,
        })

    def test_rows_with_no_outcome_are_dropped_and_counted(self):
        raw = pd.concat([
            self.raw(), self.raw(consent_obtained="0. No", current_user=None),
            self.raw(pregnant="1. Yes", current_user=None), self.raw(current_user="-99. No response"),
        ], ignore_index=True)
        out, notes = self.prep.clean(raw)
        self.assertEqual(len(out), 1)
        self.assertTrue(any("consent" in n for n in notes) and any("pregnant" in n for n in notes))

    def test_no_response_in_a_predictor_is_a_gap_not_a_level(self):
        out, _ = self.prep.clean(self.raw(marital_status="-99. No response"))
        self.assertTrue(out["marital_status"].isna().all())

    def test_an_unexpected_label_stops_the_script(self):
        with self.assertRaises(ValueError):
            self.prep.clean(self.raw(school="9. astronaut"))


if __name__ == "__main__":
    unittest.main()
