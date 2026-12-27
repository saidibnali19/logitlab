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
