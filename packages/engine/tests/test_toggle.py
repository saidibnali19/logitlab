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


if __name__ == "__main__":
    unittest.main()
