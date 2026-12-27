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

    def test_unrequested_is_neither_unexecuted_nor_a_physical_recheck(self):
        driver = fixture.ReviewDelivery()
        driver.setUp()
        for k in (driver.dispatch, driver.settle, driver.key):
            driver.finish(driver.start(k))
        driver.review.submit(driver.key, dict(driver.window, manifest="m2"))
        driver.finish(driver.start(driver.key))
        ledger = driver.followups(driver.close())
        ledger["unread_reset_dispatches"] = []
        audit = self.audit()
        audit["review_delivery"] = ledger
        w, = audit["computation_windows"]
        w.update(selected=None, subsequent_recheck=None)
        item = outcome_summary(audit)
        self.assertEqual(item["reasons"], {"unchanged_focus": 1})
        self.assertEqual(item["outcomes"], {"window_superseded": 1, "not_requested": 1})
        self.assertEqual((item["recommendations"], item["physical_rechecks"], item["advanced_rechecks"]), (0, 0, 0))
        ledger["followups"][-1]["reason"] = "no_rotating_target"
        self.assertEqual(outcome_summary(audit)["reasons"], {"no_rotating_target": 1})
        for key, value in (("reason", "advanced"), ("disposition", "effective"), ("attempt", 3),
                           ("status", "worker_gap")):
            altered = deepcopy(audit)
            altered["review_delivery"]["followups"][-1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                outcome_summary(altered)
        for flag in (False, True, 0):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                outcome_summary(dict(audit, computation_windows=[dict(w, subsequent_recheck=flag)]))
        del w["subsequent_recheck"]
        with self.assertRaises(ValueError):
            outcome_summary(audit)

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

    def test_waiting_only_counts_after_a_later_command(self):
        import json
        from unittest.mock import patch
        from scripts.v22_window_effects import routes
        request = dict(id="a", owner="history", window="r1")
        wait = dict(id="a", window="r1", reason="previously_confirmed")
        reply = dict(id="a", owner="history", event="e3")
        docs, windows = {}, []
        for i in (1, 2, 3):
            record = "r"+str(i)
            windows.append(dict(start=i, end=i, record=record))
            docs[record] = dict(start_step=i, end_step=i, id=record, phase="settled", revision=False,
                                previous_record=None if i == 1 else "r"+str(i-1),
                                pending_requests=[request] if i < 3 else [],
                                interventions=[dict(event="e"+str(i), sequence=i, history_wait=wait if i==2 else None)],
                                previous_consumptions=[reply] if i==3 else [])
        with patch("scripts.v22_window_effects.public_blob", side_effect=lambda p, r: json.dumps(docs[r])), \
                patch("scripts.v22_window_effects.confirmed", side_effect=lambda *args: dict(effect="command")):
            partial = routes(None, windows[:2])
            self.assertEqual(partial["unconfirmed"], ["a"])
            self.assertEqual(partial["changes"], [])
            final = routes(None, windows)
            self.assertEqual(final["counts"]["resumed"], 1)
            self.assertEqual(final["counts"]["first_followup_changes"], 0)
            self.assertEqual(final["changes"][0]["waits"][0]["event"], "e2")
            docs["r3"]["previous_consumptions"].append(reply)
            with self.assertRaises(ValueError):
                routes(None, windows)
            docs["r3"]["previous_consumptions"].pop()
            docs["r2"]["pending_requests"] = [dict(request, window="r2")]
            with self.assertRaises(ValueError):
                routes(None, windows)
            docs["r2"]["pending_requests"] = [request]
            docs["r2"]["previous_record"] = "r3"
            with self.assertRaises(ValueError):
                routes(None, windows)
