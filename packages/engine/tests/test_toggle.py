"""The engine says what a visitor may do with each column, so the page never decides it."""

import unittest

from helpers import analyse
from logitlab_engine.options import Options


def toggles(result: dict) -> dict:
    return {c["name"]: c["toggle"] for c in result["dataGlance"]["columns"]}


class ColumnToggles(unittest.TestCase):
    def test_predictors_can_be_left_out_and_the_outcome_cannot(self):
        found = toggles(analyse())
        self.assertEqual(found["age"], "exclude")
        self.assertIsNone(found["TenYearCHD"])

    def test_a_column_the_visitor_left_out_can_be_put_back(self):
        found = toggles(analyse(options=Options(exclude=("glucose",))))
        self.assertEqual(found["glucose"], "include")
        self.assertEqual(found["age"], "exclude")

    def test_a_column_the_engine_set_aside_for_being_unusable_has_no_toggle(self):
        from helpers import framingham

        df = framingham().copy()
        df["row_id"] = range(len(df))  # an ID: every value different
        df["site"] = "same"  # a constant
        found = toggles(analyse(df))
        self.assertIsNone(found["row_id"])
        self.assertIsNone(found["site"])


class OutlierSwitch(unittest.TestCase):
    def test_the_engine_names_the_other_choice(self):
        kept = analyse()["hygiene"]["outlierPolicy"]
        self.assertEqual((kept["action"], kept["switchTo"]), ("kept", "cap"))
        capped = analyse(options=Options(cap_outliers=True))["hygiene"]["outlierPolicy"]
        self.assertEqual((capped["action"], capped["switchTo"]), ("capped", "keep"))


class FillSwitch(unittest.TestCase):
    def test_each_filled_column_is_offered_the_other_method_for_its_kind(self):
        imputations = analyse()["hygiene"]["imputations"]
        self.assertTrue(imputations)
        other = {"mean": "median", "median": "mean", "mode": "missing", "missing": "mode"}
        for item in imputations:
            self.assertEqual(item["switchTo"], other[item["method"]], item["column"])

    def test_after_a_switch_the_offer_is_the_way_back(self):
        automatic = {i["column"]: i for i in analyse()["hygiene"]["imputations"]}
        column = next(c for c, i in automatic.items() if i["method"] in ("mean", "median"))
        switched = analyse(options=Options(fill={column: automatic[column]["switchTo"]}))
        item = next(i for i in switched["hygiene"]["imputations"] if i["column"] == column)
        self.assertEqual(item["method"], automatic[column]["switchTo"])
        self.assertEqual(item["switchTo"], automatic[column]["method"])


class OutcomeOffer(unittest.TestCase):
    def test_every_two_valued_column_is_offered_and_the_events_are_named(self):
        target = analyse()["dataGlance"]["target"]
        names = [c["name"] for c in target["candidates"]]
        self.assertIn("TenYearCHD", names)
        self.assertIn("male", names)
        self.assertNotIn("age", names)  # many values
        self.assertNotIn("education", names)  # four values
        self.assertEqual([e["isEvent"] for e in target["events"]], [True, False])
        self.assertEqual(target["events"][0]["label"], target["positiveLabel"])
        self.assertEqual({e["level"] for e in target["events"]}, {"0", "1"})

    def test_choosing_the_other_event_swaps_which_is_which(self):
        default = analyse()["dataGlance"]["target"]
        flipped = analyse(options=Options(event=default["events"][1]["level"]))["dataGlance"]["target"]
        self.assertEqual(flipped["positiveLabel"], default["negativeLabel"])
        self.assertEqual(flipped["events"][0]["level"], default["events"][1]["level"])

    def test_a_chosen_outcome_is_modelled_and_the_old_one_becomes_a_predictor(self):
        result = analyse(options=Options(target="diabetes"))
        glance = result["dataGlance"]
        self.assertEqual(glance["target"]["name"], "diabetes")
        roles = {c["name"]: c["role"] for c in glance["columns"]}
        self.assertEqual(roles["diabetes"], "target")
        self.assertNotEqual(roles["TenYearCHD"], "target")
        self.assertEqual(result["meta"]["choicesChanged"], 1)

    def test_the_datasets_words_for_its_own_outcome_are_not_borrowed_by_another(self):
        target = analyse(options=Options(target="diabetes"))["dataGlance"]["target"]
        self.assertNotIn("CHD", target["positiveLabel"] + target["negativeLabel"])
        self.assertEqual(target["events"][0]["label"], target["positiveLabel"])


def survey(options=None) -> dict:
    """The Kenyan survey example, whose age is flagged as non-linear (Framingham has nothing flagged)."""
    import json

    import pandas as pd

    from helpers import SAMPLES, clean, run_analysis
    from logitlab_engine.dataset import DatasetMeta

    meta = DatasetMeta.load("contraceptives")
    df = pd.read_csv(SAMPLES / "contraceptives.csv")
    result, _ = run_analysis(df, meta.name, "sample", csv_name="contraceptives.csv", options=options, dataset=meta)
    return json.loads(json.dumps(clean(result)))


class RemedyOffer(unittest.TestCase):
    def linearity(self, result: dict) -> dict:
        return {r["id"]: r for c in result["assumptions"]["checks"] if c["id"] == "linearity" for r in c["remedies"]}

    def test_a_flagged_column_is_offered_a_curve_and_then_the_way_back(self):
        before = self.linearity(survey())
        flagged = [e["column"] for e in before["spline"]["columns"] if not e["applied"]]
        self.assertTrue(flagged, "the survey's age is flagged as non-linear")
        self.assertTrue(all(e["option"] == "spline" and e["set"] for e in before["spline"]["columns"]))
        self.assertEqual(before["keep-linear"]["columns"], [])  # already linear: nothing to go back to
        after = self.linearity(survey(Options(spline=tuple(flagged))))
        self.assertEqual([e["column"] for e in after["spline"]["columns"] if e["applied"]], flagged)
        self.assertEqual([(e["column"], e["set"]) for e in after["keep-linear"]["columns"]], [(c, False) for c in flagged])

    def test_a_logged_column_is_offered_the_way_back_and_no_curve(self):
        after = self.linearity(survey(Options(log=("age",))))
        self.assertEqual([(e["column"], e["option"], e["set"]) for e in after["keep-linear"]["columns"]], [("age", "log", False)])
        self.assertEqual([e["applied"] for e in after["log"]["columns"]], [True])
        self.assertEqual(after["spline"]["columns"], [])  # already on the log scale: no curve on top

    def test_every_remedy_says_whether_there_is_anything_to_switch(self):
        for remedy in self.linearity(survey()).values():
            self.assertIn("columns", remedy)


class ReferenceOffer(unittest.TestCase):
    def choices(self, result: dict) -> dict:
        return {c["name"]: c["referenceChoices"] for c in result["dataGlance"]["columns"]}

    def test_only_categorical_predictors_are_offered_levels(self):
        found = self.choices(analyse())
        self.assertEqual(found["education"], ["1", "2", "3", "4"])
        self.assertIsNone(found["age"])  # continuous
        self.assertIsNone(found["male"])  # binary: nothing to compare against but the other level
        self.assertIsNone(found["TenYearCHD"])  # the outcome

    def test_a_column_left_out_is_not_offered(self):
        self.assertIsNone(self.choices(analyse(options=Options(exclude=("education",))))["education"])

    def test_after_a_choice_the_offer_lists_the_same_levels_with_the_new_reference_first(self):
        found = self.choices(analyse(options=Options(reference={"education": "3"})))
        self.assertEqual(found["education"], ["3", "1", "2", "4"])

    def test_a_missing_level_added_by_filling_is_not_a_choice(self):
        found = self.choices(analyse(options=Options(fill={"education": "missing"})))
        self.assertEqual(found["education"], ["1", "2", "3", "4"])


class DuplicateSwitch(unittest.TestCase):
    def test_nothing_is_offered_when_there_are_no_duplicates(self):
        policy = analyse()["hygiene"]["duplicatePolicy"]
        self.assertEqual((policy["found"], policy["action"], policy["switchTo"]), (0, "kept", None))

    def test_the_engine_names_the_other_choice(self):
        from helpers import framingham
        import pandas as pd

        doubled = pd.concat([framingham(), framingham().head(40)], ignore_index=True)
        kept = analyse(doubled)["hygiene"]["duplicatePolicy"]
        self.assertEqual((kept["found"], kept["action"], kept["switchTo"]), (40, "kept", "remove"))
        removed = analyse(doubled, options=Options(remove_duplicates=True))["hygiene"]["duplicatePolicy"]
        self.assertEqual((removed["found"], removed["action"], removed["switchTo"]), (40, "removed", "keep"))


if __name__ == "__main__":
    unittest.main()


class ExcludeOneOffer(unittest.TestCase):
    """A redundant pair is the only thing that makes the multicollinearity check warn, so build one."""

    @staticmethod
    def pair(options=None) -> dict:
        import json

        import numpy as np
        import pandas as pd

        from helpers import clean, run_analysis

        rng = np.random.default_rng(7)
        n = 1500
        a = rng.normal(size=n)
        b = a + rng.normal(scale=0.2, size=n)  # nearly a copy of a, but not perfectly
        c = rng.normal(size=n)
        y = (rng.random(n) < 1 / (1 + np.exp(-(0.8 * a + 0.5 * c - 0.3)))).astype(int)
        df = pd.DataFrame({"first": a, "second": b, "third": c, "outcome": y})
        result, _ = run_analysis(df, "pair", "upload", csv_name="pair.csv", options=options)
        return json.loads(json.dumps(clean(result)))

    def remedy(self, result: dict) -> dict:
        check = next(c for c in result["assumptions"]["checks"] if c["id"] == "multicollinearity")
        self.assertEqual(check["verdict"]["level"], "warn")
        return next(r for r in check["remedies"] if r["id"] == "exclude-one")

    def test_the_pair_is_offered_for_leaving_out_but_not_the_unrelated_column(self):
        offered = self.remedy(self.pair())["columns"]
        self.assertEqual(sorted(e["column"] for e in offered), ["first", "second"])
        self.assertTrue(all(e["option"] == "exclude" and e["set"] and not e["applied"] for e in offered))

    def test_leaving_one_out_clears_the_warning_and_is_logged(self):
        result = self.pair(Options(exclude=("second",)))
        check = next(c for c in result["assumptions"]["checks"] if c["id"] == "multicollinearity")
        self.assertEqual(check["verdict"]["level"], "pass")
        self.assertEqual(result["meta"]["choicesChanged"], 1)
        self.assertIn("second", [e["column"] for e in result["model"]["exclusions"]])
