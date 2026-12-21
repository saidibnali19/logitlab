"""The automatic choices must reproduce the frozen Framingham result, number for number."""

import json
import unittest

from helpers import SAMPLES, analyse, framingham
from logitlab_engine.options import Options


class DefaultsAreFrozen(unittest.TestCase):
    def test_framingham_matches_the_committed_result(self):
        committed = json.loads((SAMPLES / "framingham.result.json").read_text(encoding="utf-8"))
        self.assertEqual(analyse(), committed)

    def test_the_refused_sample_matches_the_committed_result(self):
        committed = json.loads((SAMPLES / "framingham-small.result.json").read_text(encoding="utf-8"))
        small = framingham().sample(150, random_state=7).reset_index(drop=True)
        result = analyse(small, name="Framingham Heart Study, 150-row sample (too few events)")
        self.assertEqual(result, committed)

    def test_choices_that_match_the_automatic_ones_change_nothing(self):
        same = Options(
            event="1",  # already the event
            reference={"education": "1"},  # already the reference
            fill={"BPMeds": "mode"},  # already the fill for a yes/no column
            cap_outliers=False,
            remove_duplicates=False,
        )
        result = analyse(options=same)
        self.assertEqual(result["meta"]["choicesChanged"], 0)
        self.assertEqual(result, analyse())

    def test_frozen_headline_numbers(self):
        result = analyse()
        self.assertAlmostEqual(result["model"]["fit"]["llrChi2"], 404.6, places=1)
        self.assertAlmostEqual(result["performance"]["auc"]["test"], 0.70, places=2)


if __name__ == "__main__":
    unittest.main()
