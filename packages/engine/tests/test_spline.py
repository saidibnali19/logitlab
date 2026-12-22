"""A visitor can model a continuous predictor with a curve: one row, a joint test, a drawn curve."""

import unittest

import numpy as np

from helpers import analyse, expected_coefficients, framingham, script_coefficients
from logitlab_engine.options import Options, OptionsError
from logitlab_engine.pipeline import run_analysis


def curve(x, knots, mean, sd):
    """The restricted cubic spline basis, written out again here so the shipped knots are checked independently."""
    t = np.asarray(knots)
    k = len(t)
    cube = lambda v: np.clip(v, 0, None) ** 3  # noqa: E731
    scale = (t[-1] - t[0]) ** 2
    cols = [x]
    for j in range(k - 2):
        cols.append(
            (
                cube(x - t[j])
                - cube(x - t[k - 2]) * (t[k - 1] - t[j]) / (t[k - 1] - t[k - 2])
                + cube(x - t[k - 1]) * (t[k - 2] - t[j]) / (t[k - 1] - t[k - 2])
            )
            / scale
        )
    return (np.column_stack(cols) - np.asarray(mean)) / np.asarray(sd)


class CurveForOnePredictor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = analyse(options=Options(spline=("age",)))
        cls.model = cls.result["model"]

    def test_the_straight_line_result_has_no_curves_at_all(self):
        self.assertNotIn("curves", analyse()["model"])

    def test_age_becomes_three_curve_terms_and_one_curve_row(self):
        parts = [t for t in self.model["terms"] if t["kind"] == "spline"]
        self.assertEqual([t["name"] for t in parts], ["age[curve 1]", "age[curve 2]", "age[curve 3]"])
        self.assertNotIn("age", {t["name"] for t in self.model["terms"]})
        (curve_row,) = self.model["curves"]
        self.assertEqual((curve_row["column"], curve_row["label"], curve_row["df"]), ("age", "Age (curve)", 3))
        self.assertEqual(len(curve_row["curve"]), 50)

    def test_the_parts_are_never_counted_or_called_significant_on_their_own(self):
        by_term = {c["term"]: c for c in self.model["coefficients"]}
        for name in ("age[curve 1]", "age[curve 2]", "age[curve 3]"):
            self.assertFalse(by_term[name]["significant"])
            self.assertIn("Read the curve", by_term[name]["interpretation"])
        counted = self.model["counts"]["significant"] + self.model["counts"]["notSignificant"]
        straight = analyse()["model"]["counts"]
        self.assertEqual(counted, straight["significant"] + straight["notSignificant"])  # age is one term either way

    def test_the_model_pays_three_degrees_of_freedom_for_age(self):
        self.assertEqual(self.model["fit"]["llrDf"], analyse()["model"]["fit"]["llrDf"] + 2)

    def test_the_curve_is_measured_against_a_reference_and_has_intervals(self):
        row = self.model["curves"][0]
        nearest = min(row["curve"], key=lambda p: abs(p["x"] - row["reference"]))
        self.assertAlmostEqual(nearest["or"], 1.0, delta=0.1)
        self.assertTrue(all(p["lo"] <= p["or"] <= p["hi"] for p in row["curve"]))
        self.assertTrue(row["significant"])
        self.assertLess(row["pValue"], 0.001)

    def test_the_choice_is_logged_and_counted(self):
        self.assertEqual(self.result["meta"]["choicesChanged"], 1)
        entry = next(e for e in self.result["hygiene"]["decisionLog"] if e["step"] == "model")
        self.assertFalse(entry["automatic"])
        self.assertEqual(entry["alternative"], "keeping it as a straight line")

    def test_the_linearity_check_records_the_remedy_instead_of_testing_a_line(self):
        check = next(c for c in self.result["assumptions"]["checks"] if c["id"] == "linearity")
        applied = {r["id"]: r["applied"] for r in check["remedies"]}
        self.assertEqual((applied["spline"], applied["keep-linear"]), (True, False))
        self.assertNotIn("age", {row["column"] for row in self.result["assumptions"]["boxTidwell"]})

    def test_the_parts_of_a_curve_do_not_trigger_a_multicollinearity_warning(self):
        check = next(c for c in self.result["assumptions"]["checks"] if c["id"] == "multicollinearity")
        self.assertNotEqual(check["verdict"]["level"], "warn")
        groups = lambda result: [g["terms"] for g in result["assumptions"]["groupTests"]]  # noqa: E731
        self.assertEqual(groups(self.result), groups(analyse()))  # no group is made of a curve's own parts

    def test_the_summary_counts_the_curve_once(self):
        take = self.result["takeaways"]
        self.assertIn("Age (curve)", " ".join(b["text"] for b in take["bullets"]))
        self.assertNotIn("curve, part", " ".join(b["text"] for b in take["bullets"]))

    def test_the_whatif_ships_what_a_browser_needs_to_rebuild_the_curve(self):
        what = self.result["whatIf"]
        control = next(c for c in what["controls"] if c["column"] == "age")
        self.assertEqual(control["spline"]["terms"], ["age[curve 1]", "age[curve 2]", "age[curve 3]"])
        # Recompute the baseline risk the way a browser would, from the shipped knots alone.
        logit = what["intercept"]
        for c in what["controls"]:
            if c["column"] == "age":
                parts = curve(np.array([c["default"]]), **{k: control["spline"][k] for k in ("knots", "mean", "sd")})[0]
                logit += sum(parts[i] * what["betas"][name] for i, name in enumerate(control["spline"]["terms"]))
            elif c["kind"] == "slider":
                logit += what["betas"][c["column"]] * c["default"]
            elif c["kind"] == "toggle":
                logit += what["betas"][c["column"]] * c["default"]
            else:
                chosen = c["options"][int(c["default"])]["term"]
                logit += what["betas"][chosen] if chosen else 0.0
        self.assertAlmostEqual(1 / (1 + np.exp(-logit)), what["baselineRisk"], places=9)

    def test_the_generated_script_reproduces_every_coefficient(self):
        script, expected = script_coefficients(self.result, framingham()), expected_coefficients(self.result)
        self.assertEqual(set(script), set(expected))
        for name, value in expected.items():
            self.assertAlmostEqual(script[name], value, places=6)

    def test_the_hold_out_evaluation_still_runs(self):
        self.assertGreater(self.result["performance"]["auc"]["test"], 0.6)


class GuardRails(unittest.TestCase):
    def refused(self, **choices) -> str:
        with self.assertRaises(OptionsError) as caught:
            run_analysis(framingham(), "F", "sample", options=Options(**choices))
        return str(caught.exception)

    def test_only_a_continuous_predictor_can_have_a_curve(self):
        self.assertIn("not a continuous", self.refused(spline=("education",)))

    def test_the_outcome_cannot_have_a_curve(self):
        self.assertIn("outcome", self.refused(spline=("TenYearCHD",)))

    def test_a_column_cannot_be_both_left_out_and_curved(self):
        self.assertIn("both", self.refused(spline=("age",), exclude=("age",)))

    def test_a_column_with_too_few_distinct_values_says_so(self):
        # Half of Framingham's smokers' counts are zero, so the lower knots land on the same value.
        self.assertIn("too few distinct values", self.refused(spline=("cigsPerDay",)))

    def test_an_unknown_column_is_named(self):
        self.assertIn("does not exist", self.refused(spline=("nope",)))

    def test_the_client_json_accepts_spline_and_rejects_typos(self):
        self.assertEqual(Options.from_dict({"spline": ["age"]}).spline, ("age",))
        with self.assertRaises(OptionsError):
            Options.from_dict({"splines": ["age"]})


if __name__ == "__main__":
    unittest.main()
