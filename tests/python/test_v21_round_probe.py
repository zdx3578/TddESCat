"""Only the finite ranking algebra is exercised here. There are no simulated outcomes."""
from copy import deepcopy
import unittest

from scripts.v21_round_probe import compare_round


class ReopenedRound(unittest.TestCase):
    def setUp(self):
        self.baseline = dict(action={"id": 1}, source="base", question="base", ready=True, control=False,
                             reason="uncovered", comparison_scope="old", unit="observation")
        self.query = dict(action={"id": 2}, source="relation", question="probe", ready=True, control=False,
                          reason="probe_blocked_query", comparison_scope="new", unit="controlled_contrast",
                          subject=[{"reopened": ["request"]}])
        self.arb = dict(candidates=[self.baseline, self.query], service_index=0, choice=self.baseline,
                        ready=["base"], ranking_ready=["base"])
        self.service = dict(question="probe", ready=True, reopened=True, in_round=False)

    def test_only_ready_reopened_proposals_are_added(self):
        original = deepcopy(self.arb)
        row = compare_round(self.arb, [self.service])
        self.assertTrue(row["changed"] and row["selected_added"])
        self.assertEqual(row["hypothetical"]["action"], {"id": 2})
        self.assertEqual(row["added"], ["probe"])
        self.assertEqual(original, self.arb)
        for change in (dict(ready=False), dict(reopened=False), dict(in_round=True)):
            self.assertIsNone(compare_round(self.arb, [dict(self.service, **change)]))

    def test_rejects_changed_baseline_or_control_offer(self):
        with self.assertRaisesRegex(ValueError, "original service"):
            compare_round(dict(self.arb, choice=self.query), [self.service])
        self.query["control"] = True
        with self.assertRaisesRegex(ValueError, "Only reopened"):
            compare_round(self.arb, [self.service])

    def test_command_identity_includes_coordinates(self):
        self.baseline["action"] = dict(id=6, x=0, y=0)
        self.query["action"] = dict(id=6, x=1, y=0)
        self.assertTrue(compare_round(self.arb, [self.service])["changed"])
        self.query["action"]["x"] = 0
        self.assertFalse(compare_round(self.arb, [self.service])["changed"])
