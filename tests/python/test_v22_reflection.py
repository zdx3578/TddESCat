"""Use real reviewer messages to separate advancement from execution and uptake."""
from copy import deepcopy
import unittest

from scripts.v22_reflection import aggregate, outcome_summary
from tests.python import test_v21_review_delivery as fixture


class ReviewSummary(unittest.TestCase):
    def audit(self, close=False):
        driver = fixture.ReviewDelivery()
        driver.setUp()
        if close:
            for k in (driver.dispatch, driver.key, driver.settle):
                driver.finish(driver.start(k))
            rows = driver.close()
        else:
            rows = driver.late()
        delivery = driver.followups(rows)
        delivery["unread_reset_dispatches"] = []
        return dict(ordinary=1, windows=[dict(start=1, end=1, tail=True, terminal_residuals=dict(
                        due=3, verified=2, violated=0, inconclusive=1))], review_delivery=delivery,
                    computation_windows=[dict(window=driver.key, selected=driver.settle, subsequent_recheck=not close)],
                    status="inconclusive", sampling=dict(reliable=True), service=dict(on_duty=True),
                    continuous=dict(delivered=1, executed=1, independent_model=0),
                    structural={"verified": 3}, rechecked={"verified": 3},
                    backlog=dict(peak_outstanding=3, pending=[]))

    def test_duplicate_reply_is_execution_without_a_second_first_read(self):
        item = outcome_summary(self.audit())
        self.assertEqual((item["advanced_rechecks"], item["physical_rechecks"], item["replies"]), (1, 1, 4))
        self.assertEqual((item["effective"], item["first_reads"], item["active_unread"]), (3, 3, 0))
        self.assertEqual(item["disposition"], {"duplicate": 1})
        later = outcome_summary(self.audit(close=True))
        self.assertEqual(later["physical_rechecks"], 0)
        self.assertEqual(later["reasons"], {"advanced": 1})
        result = aggregate([item, later])
        self.assertEqual(result["counts"]["recommendations"], 2)
        self.assertEqual(result["counts"]["advanced_rechecks"], 1)
        self.assertEqual(result["counts"]["tails"], 2)
        self.assertEqual(result["statuses"], {"inconclusive": 2})
        self.assertEqual(result["outcomes"], {"rechecked": 1, "closed_before_rotation": 1})

    def test_reject_rewritten_admission_completion_or_window(self):
        audit = self.audit()
        for key, value in (("manifest", "alien"), ("window", "window/1/5"), ("status", "queued_without_completion"),
                           ("reason", "already_next"), ("selected", None), ("attempt", 5), ("disposition", "effective")):
            altered = deepcopy(audit)
            altered["review_delivery"]["followups"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                outcome_summary(altered)
        for altered in (dict(audit, windows=[]), dict(audit, ordinary=2), dict(audit, computation_windows=[])):
            with self.assertRaises(ValueError):
                outcome_summary(altered)
        with self.assertRaises(ValueError):
            outcome_summary(audit, outcomes=False)
        audit["windows"][0]["terminal_residuals"]["verified"] = 3
        with self.assertRaises(ValueError):
            outcome_summary(audit)
