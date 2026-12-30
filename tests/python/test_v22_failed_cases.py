"""Failed and unfinished collections cannot acquire credit from diagnostic replay."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import v22_failed_cases as cases


class DispatchScope(TestCase):
    def setUp(self):
        self.policy = dict(jobs=3, peak_tree_gib=2, per_game_gib=2, reserve_gib=1)
        self.first = dict(time_ns=1, available=5 << 30, limit=2, active=0, start=["a", "b"])
        self.second = dict(time_ns=3, available=3 << 30, limit=1, active=1, start=[])
        self.third = dict(time_ns=5, available=7 << 30, limit=3, active=1, start=["c"])
        self.games = list("abc")
        self.snapshot = dict(version=1, jobs=3, policy=self.policy,
                             decisions=[self.first, self.second, self.third], completed=["b"])

    def open(self, **kwargs):
        return cases.admissions(dict(self.snapshot, **kwargs), 3, self.policy, self.games)

    def test_recompute_admission_and_reject_unrelated_completion(self):
        self.assertEqual(self.open(), (self.games, ["b"]))
        self.assertEqual(self.open(decisions=[self.first]), (["a", "b"], ["b"]))
        for change in (dict(completed=[]), dict(completed=["b", "b"]), dict(completed=["b", "x"]),
                       dict(jobs=True), dict(version=True), dict(policy={}), dict(decisions=[self.third]),
                       dict(decisions=[self.first], completed=["c"])):
            self.assertRaises(ValueError, self.open, **change)
        for change in (dict(time_ns=2), dict(active=2), dict(limit=1), dict(start=[]), dict(available=1)):
            self.assertRaises(ValueError, self.open,
                              decisions=[self.first, self.second, dict(self.third, **change)])

    def test_missing_payment_does_not_turn_into_zero(self):
        one = dict(attempt="initial", charged_actions=7, unconfirmed=2, commands=9, resets=1)
        retry = dict(attempt="transport-retry", charged_actions=44, unconfirmed=0, commands=46, resets=1)
        both = cases.charges([one, retry], 50)
        self.assertEqual(both, dict(charged=51, resets=2, unconfirmed=2, over_budget=True))
        for rows in ([], [dict(one, resets=None)], [one, dict(retry, charged_actions=None)]):
            self.assertIsNone(cases.charges(rows, 50)["charged"])
        for rows in ([retry], [one, one], [dict(one, resets=True)], [dict(one, unconfirmed=10)]):
            self.assertRaises(ValueError, cases.charges, rows, 50)
        row = dict(game="b", result="failed", **both)
        data = cases.summary(self.games, ["a", "b"], ["b"], [row])
        self.assertEqual(data["dispatched_pending"], ["a"])
        self.assertEqual(data["undispatched"], ["c"])
        self.assertEqual(data["over_budget"], ["b"])
        self.assertEqual(data["known_completed_worker_charges"], 51)
        self.assertRaises(ValueError, cases.summary, self.games, ["a", "b"], ["a"], [row])

    def test_audited_status_with_later_receipt_or_feedback_error_stays_failed(self):
        row = dict(status="audited", stages=dict.fromkeys(cases.STAGES, 0), original={}, receipts={},
                   reflection={}, review_latency="digest")
        self.assertEqual(cases.classification(row)[0], "awaiting_batch_review")
        for change in (dict(status="failed"), dict(status="unsealed"), dict(receipt_error="bad"),
                       dict(reflection_error="details\nno_ack"), dict(stages={"windows": 1})):
            self.assertEqual(cases.classification(dict(row, **change))[0], "failed")
        self.assertRaises(ValueError, cases.classification, dict(row, status="running"))
        self.assertRaises(ValueError, cases.classification, dict(row, stages={"windows": False}))
        del row["reflection"]
        self.assertRaises(ValueError, cases.classification, row)


class IndependentLogs(TestCase):
    def test_unavailable_measurements_and_peak_tampering(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        logfile = root/("resources-windows-"+"c"*32+".jsonl")
        command = dict(start_ns=3, end_ns=15)
        values = {"tree.rss_bytes": 12}
        rows = [
            dict(kind="start", elapsed=0, time_ns=4, role="windows", max_gap_seconds=4.0),
            dict(kind="sample", elapsed=1, time_ns=6, missing=[], values=values),
            dict(kind="end", elapsed=2, time_ns=10, samples=1, alerts=0, peaks=values,
                 coverage=dict(status="observed", samples=1, errors=0, gaps=0, output_failure=None)),
        ]

        def measure(records):
            logfile.write_text("".join(json.dumps(row)+"\n" for row in records))
            return cases.stage_samples(root, "windows", command)

        self.assertFalse(cases.stage_samples(root, "windows", command)["reliable"])
        self.assertTrue(measure(rows)["reliable"])
        self.assertFalse(measure(rows[:-1])["reliable"])
        self.assertFalse(measure([*rows[:-1], dict(rows[-1], elapsed=6)])["reliable"])
        for i, change in ((0, dict(role="diagnostic")), (1, dict(elapsed=3)), (2, dict(time_ns=19)),
                          (2, dict(peaks={})), (2, dict(alerts=1))):
            damaged = deepcopy(rows)
            damaged[i].update(change)
            self.assertRaises(ValueError, measure, damaged)
        self.assertRaises(ValueError, measure, [*rows, *rows])

    def test_no_failure_reclassification_even_if_overlap_is_hidden(self):
        row = dict(knowledge_release=dict(pending=dict(open_construction=dict(cursors={
            "count": 43, "format": "construction-cursors/v1", "source": {"sha256": "a"*64, "bytes": 17000}}))))
        timer = dict(total_before_publication_ns=10, stages_ns=dict(walk_and_evidence_refs_ns=7,
                                                                   knowledge_release_ns=6))
        journal = dict(timing=timer, manifest="same")

        def inspect(entry, prior):
            return cases.clock_reading(entry, "same", None, False, row, prior, lambda: "nested")

        failure = inspect(journal, None)
        self.assertEqual((failure["status"], failure["excess_lower_bound_ns"]), ("rejected", 3))
        timer["total_before_publication_ns"] = 20
        hidden = inspect(journal, None)
        self.assertEqual((hidden["status"], hidden["excess_lower_bound_ns"]), ("rejected", 0))
        self.assertNotIn("before_ns", hidden)
        self.assertEqual(inspect(journal, row), dict(status="measured", before_ns=20, sync_ns=None, cursor="reuse"))
        self.assertEqual(inspect(None, row)["status"], "unmeasured")
        self.assertEqual(inspect(dict(journal, manifest="other"), row)["status"], "unmeasured")
