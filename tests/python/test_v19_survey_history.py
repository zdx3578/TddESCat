"""A survey may reopen only outside the failed pre-action history cell."""
import unittest

from scripts.v14_public_validation import checked_survey_history
from tests.bench.v14_program_process import CoverageHistory


class SurveyHistory(unittest.TestCase):
    def test_failure_uses_current_suffix_and_does_not_erase_the_candidate(self):
        h = CoverageHistory()
        h.rows.update(left=(None, [1, -1, -1], "a"), other=(None, [1, -1, -1], "b"),
                      failed=("left", [3, -1, -1], "c"), latest=("left", [3, -1, -1], "d"))
        h.contexts["here"] = ["failed", "latest"]
        h.previous = "other"
        offer = dict(source="spatial", reason="inspect_unseen_neighborhood", question="q", action=dict(id=3),
                     ready=False, survey_gate=dict(survey=dict(witnessed_first=False), failed="failed"))
        arb = dict(candidates=[offer], served=[])
        def check(receipts=False):
            return checked_survey_history(arb, h, "here", dict(width=1, receipts=receipts),
                lambda r: (None, dict(state="GAME_OVER" if r == "failed" else "NOT_FINISHED")))
        check()
        offer["ready"] = True
        with self.assertRaises(ValueError):
            check()
        offer["survey_gate"]["failed"] = None
        with self.assertRaises(ValueError):
            check()
        check(True)
        h.previous = "left"
        with self.assertRaises(ValueError):
            check(True)
        h.previous = None
        check()
        del offer["survey_gate"]
        with self.assertRaises(ValueError):
            check()
