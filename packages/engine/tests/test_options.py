"""Every override: it changes what it should, it is logged, and the script still reproduces the model."""

import unittest

import pandas as pd

from helpers import analyse, expected_coefficients, framingham, script_coefficients
from logitlab_engine.options import Options, OptionsError
from logitlab_engine.pipeline import run_analysis


def changed_entries(result: dict) -> list[dict]:
    return [e for e in result["hygiene"]["decisionLog"] if not e["automatic"]]


class ScriptReproduces:
    """Mixin: the reproducible script must give the same coefficients as the report."""

    def assertScriptMatches(self, result: dict, df: pd.DataFrame | None = None):
        coefficients = script_coefficients(result, framingham() if df is None else df)
        expected = expected_coefficients(result)
        self.assertEqual(set(coefficients), set(expected))
        for name, value in expected.items():
            self.assertAlmostEqual(coefficients[name], value, places=6, msg=name)


class OptionsParsing(unittest.TestCase):
    def test_reads_the_json_a_client_sends(self):
        options = Options.from_dict(
            {"event": 0, "capOutliers": True, "removeDuplicates": True, "fill": {"glucose": "mean"}, "exclude": ["diaBP"]}
        )
        self.assertEqual(options.event, "0")
        self.assertTrue(options.cap_outliers and options.remove_duplicates)
        self.assertEqual(options.fill, {"glucose": "mean"})
        self.assertEqual(options.exclude, ("diaBP",))

    def test_a_typo_is_refused_not_ignored(self):
        with self.assertRaises(OptionsError):
            Options.from_dict({"capOutlier": True})

    def test_nothing_sent_means_the_defaults(self):
        self.assertTrue(Options.from_dict(None).is_default())


class InvalidChoices(unittest.TestCase):
    def refused(self, **choices) -> str:
        with self.assertRaises(ValueError) as caught:
            run_analysis(framingham(), "F", "sample", options=Options(**choices))
        return str(caught.exception)

    def test_the_outcome_cannot_be_left_out(self):
        self.assertIn("outcome", self.refused(exclude=("TenYearCHD",)))

    def test_an_unknown_column_is_named(self):
        self.assertIn("nope", self.refused(exclude=("nope",)))

    def test_a_column_without_gaps_cannot_be_filled(self):
        self.assertIn("no missing values", self.refused(fill={"age": "mean"}))

    def test_a_fill_method_must_suit_the_column(self):
        self.assertIn("mean, median", self.refused(fill={"glucose": "mode"}))
        self.assertIn("mode, missing", self.refused(fill={"education": "mean"}))

    def test_only_categorical_columns_have_a_reference(self):
        self.assertIn("not a categorical", self.refused(reference={"age": "40"}))

    def test_the_reference_must_be_a_level(self):
        self.assertIn("levels are", self.refused(reference={"education": "9"}))

    def test_the_event_must_be_one_of_the_two_values(self):
        self.assertIn("not one of the two values", self.refused(event="7"))


class Event(ScriptReproduces, unittest.TestCase):
    def test_flipping_the_event_swaps_the_counts(self):
        default, flipped = analyse(), analyse(options=Options(event="0"))
        self.assertEqual(flipped["meta"]["events"], default["meta"]["rows"] - default["meta"]["events"])
        self.assertEqual(flipped["dataGlance"]["target"]["positiveLabel"], default["dataGlance"]["target"]["negativeLabel"])
        # The same model seen from the other side: the coefficients change sign.
        for a, b in zip(default["model"]["coefficients"], flipped["model"]["coefficients"]):
            self.assertAlmostEqual(a["beta"], -b["beta"], places=6)
        self.assertEqual(flipped["meta"]["choicesChanged"], 1)
        self.assertEqual(changed_entries(flipped)[0]["step"], "roles")
        self.assertScriptMatches(flipped)


class Exclude(ScriptReproduces, unittest.TestCase):
    def test_a_left_out_column_is_listed_and_not_modelled(self):
        result = analyse(options=Options(exclude=("diaBP",)))
        self.assertNotIn("diaBP", [t["column"] for t in result["model"]["terms"]])
        self.assertEqual([e["column"] for e in result["model"]["exclusions"]], ["diaBP"])
        column = next(c for c in result["dataGlance"]["columns"] if c["name"] == "diaBP")
        self.assertEqual((column["role"], column["roleSource"]), ("excluded", "user"))
        self.assertEqual(result["meta"]["choicesChanged"], 1)
        self.assertEqual(len(result["model"]["terms"]), len(analyse()["model"]["terms"]) - 1)
        self.assertScriptMatches(result)

    def test_a_column_the_engine_set_aside_cannot_be_toggled(self):
        df = framingham().assign(row_id=range(len(framingham())))
        with self.assertRaises(OptionsError):
            run_analysis(df, "F", "sample", options=Options(exclude=("row_id",)))


class Capping(ScriptReproduces, unittest.TestCase):
    def test_capped_values_stay_inside_the_fences_and_the_counts_do_not_change(self):
        default, capped = analyse(), analyse(options=Options(cap_outliers=True))
        self.assertEqual(capped["hygiene"]["outlierPolicy"]["action"], "capped")
        self.assertEqual(capped["hygiene"]["outlierPolicy"]["flagged"], default["hygiene"]["outlierPolicy"]["flagged"])
        for before, after in zip(default["eda"]["continuous"], capped["eda"]["continuous"]):
            self.assertLessEqual(after["max"], before["max"])
            self.assertGreaterEqual(after["min"], before["min"])
        self.assertEqual(capped["meta"]["rows"], default["meta"]["rows"])
        self.assertEqual(capped["meta"]["choicesChanged"], 1)
        self.assertScriptMatches(capped)


class LogTransform(ScriptReproduces, unittest.TestCase):
    def test_a_logged_column_is_modelled_on_the_log_scale_and_the_script_agrees(self):
        default, logged = analyse(), analyse(options=Options(log=("glucose",)))
        info = {c["name"]: c for c in logged["dataGlance"]["columns"]}
        self.assertEqual(info["glucose"]["label"], "Log of Glucose")
        self.assertEqual(logged["meta"]["choicesChanged"], 1)
        self.assertEqual((changed_entries(logged)[0]["step"], changed_entries(logged)[0]["automatic"]), ("model", False))
        before = {c["term"]: c["orRaw"] for c in default["model"]["coefficients"]}
        after = {c["term"]: c["orRaw"] for c in logged["model"]["coefficients"]}
        self.assertNotAlmostEqual(before["glucose"], after["glucose"], places=3)
        self.assertEqual(logged["meta"]["rows"], default["meta"]["rows"])
        self.assertScriptMatches(logged)

    def test_a_column_with_zeros_is_shifted_first_and_says_so(self):
        logged = analyse(options=Options(log=("cigsPerDay",)))
        self.assertIn("was added to every value first", changed_entries(logged)[0]["reason"])
        self.assertScriptMatches(logged)

    def test_it_combines_with_capping_and_the_script_still_agrees(self):
        both = analyse(options=Options(log=("glucose",), cap_outliers=True))
        self.assertEqual(both["meta"]["choicesChanged"], 2)
        self.assertScriptMatches(both)

    def test_what_cannot_be_logged_is_refused_in_plain_words(self):
        def refused(**choices) -> str:
            with self.assertRaises(ValueError) as caught:
                run_analysis(framingham(), "F", "sample", options=Options(**choices))
            return str(caught.exception)

        self.assertIn("continuous", refused(log=("male",)))
        self.assertIn("outcome", refused(log=("TenYearCHD",)))
        self.assertIn("both", refused(log=("age",), spline=("age",)))
        self.assertIn("both", refused(log=("age",), exclude=("age",)))
        self.assertIn("does not exist", refused(log=("nope",)))


class Duplicates(ScriptReproduces, unittest.TestCase):
    def test_removing_duplicates_restores_the_original_rows(self):
        doubled = pd.concat([framingham(), framingham().head(40)], ignore_index=True)
        kept = analyse(doubled)
        removed = analyse(doubled, Options(remove_duplicates=True))
        self.assertEqual(kept["meta"]["rows"], len(doubled))
        self.assertEqual(removed["meta"]["rows"], len(framingham()))
        entry = changed_entries(removed)[0]
        self.assertEqual((entry["step"], entry["automatic"]), ("ingest", False))
        self.assertIn("40", entry["decision"])
        # The first log line still says how many rows were read.
        self.assertIn(f"{len(doubled):,}", removed["hygiene"]["decisionLog"][0]["decision"])
        self.assertScriptMatches(removed, doubled)


class ReferenceLevel(ScriptReproduces, unittest.TestCase):
    def test_a_new_reference_level_moves_to_the_front(self):
        result = analyse(options=Options(reference={"education": "3"}))
        terms = [t for t in result["model"]["terms"] if t["column"] == "education"]
        self.assertEqual({t["reference"] for t in terms}, {"3"})
        self.assertEqual(sorted(t["name"] for t in terms), ["education[1]", "education[2]", "education[4]"])
        column = next(c for c in result["dataGlance"]["columns"] if c["name"] == "education")
        self.assertEqual(column["levels"][0], "3")
        entry = changed_entries(result)[0]
        self.assertEqual((entry["step"], entry["automatic"]), ("encoding", False))
        self.assertIn("automatic choice was '1'", entry["reason"])
        self.assertScriptMatches(result)


class FillMethod(ScriptReproduces, unittest.TestCase):
    def test_a_chosen_mean_replaces_the_automatic_median(self):
        default = next(i for i in analyse()["hygiene"]["imputations"] if i["column"] == "glucose")
        result = analyse(options=Options(fill={"glucose": "mean"}))
        chosen = next(i for i in result["hygiene"]["imputations"] if i["column"] == "glucose")
        self.assertEqual((default["method"], chosen["method"]), ("median", "mean"))
        self.assertAlmostEqual(chosen["fillValue"], framingham()["glucose"].mean(), places=6)
        self.assertEqual(result["meta"]["choicesChanged"], 1)
        self.assertScriptMatches(result)

    def test_a_missing_level_adds_a_category(self):
        result = analyse(options=Options(fill={"education": "missing", "BPMeds": "missing"}))
        names = [t["name"] for t in result["model"]["terms"]]
        self.assertIn("education[Missing]", names)
        self.assertIn("BPMeds[Missing]", names)  # a yes/no column becomes categorical
        self.assertEqual(result["meta"]["choicesChanged"], 2)
        imputation = next(i for i in result["hygiene"]["imputations"] if i["column"] == "education")
        self.assertEqual((imputation["method"], imputation["fillValue"]), ("missing", "Missing"))
        self.assertIsNone(imputation["before"])
        self.assertScriptMatches(result)

    def test_a_chosen_fill_for_a_linked_column_keeps_the_known_zeros(self):
        result = analyse(options=Options(fill={"cigsPerDay": "mean"}))
        chosen = next(i for i in result["hygiene"]["imputations"] if i["column"] == "cigsPerDay")
        self.assertEqual(chosen["method"], "mean")
        self.assertIn("still get 0", chosen["reason"])
        self.assertScriptMatches(result)


class Notes(unittest.TestCase):
    def test_notes_stop_claiming_nothing_changed(self):
        notes = analyse(options=Options(exclude=("diaBP",)))["meta"]["notes"]
        self.assertTrue(any("from the automatic" in n for n in notes))
        self.assertFalse(any("No predictor is removed" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
