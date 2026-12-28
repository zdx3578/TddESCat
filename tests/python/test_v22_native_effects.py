"""Independent readers for immutable Julia outputs supplied by the native run."""
import json
import os
from pathlib import Path
import unittest

from scripts.v22_special_replay import counting, diagram, probability


def load(name):
    return json.loads(Path(os.environ[name]).read_bytes())


@unittest.skipUnless(os.environ.get("TDDE_SPECIAL_CASE"), "requires original Julia samples")
class SpecialReceipts(unittest.TestCase):
    def test_role_order_and_slots(self):
        data = diagram(load("TDDE_SPECIAL_CASE"))
        self.assertEqual((data["assignments"], data["batches"]), (24, 3))
        self.assertEqual((data["unique_per_batch_total"], data["restored_slots"]), (9, 15))
        self.assertEqual({r["expected"] for r in data["roles"]}, {False, True})

    def test_real_consumer_and_withdrawal(self):
        data = counting(load("TD_TEST_LITERAL_DESIGN"), load("TD_TEST_LITERAL_FAILURE"))
        self.assertEqual(len(data["success"]), 2)
        self.assertEqual([r["distinguished"] for r in data["success"] if r["paid"]], [True])
        self.assertEqual(set(data["rejected"]), {"interrupt", "conflict"})
        for failed in data["rejected"].values():
            self.assertEqual(len(failed), 2)
            self.assertFalse(any(r["paid"] or r["selected"] or r["readers"] for r in failed))

    def test_risk_offer_without_issuance(self):
        data = probability(load("TDDE_GOAL_PROBABILITY"))
        self.assertEqual((data["aliases"], data["outcomes"]), (4, 2))
        offer, = data["offers"]
        self.assertTrue(offer["admitted"])
        self.assertFalse(offer["paid"] or offer["selected"])
        self.assertIsNone(offer["actual"])
        self.assertEqual(offer["risk_origin"], "unknown")
        self.assertEqual((offer["fit_mass"], offer["check_mass"]), ([1, 2], [1, 2]))
        self.assertEqual(len({s["group"] for s in offer["samples"]}), 4)

@unittest.skipUnless(os.environ.get("TDDE_SELF_FORECAST"), "requires independently collected window")
class ForecastReceipts(unittest.TestCase):
    def test_held_out_parent_errors(self):
        from scripts.v22_self_effects import application, fit, grade
        cases = [dict(action=[6 if i <= 3 else 2, -1, -1], group=f"g{i}", event=f"e{i}",
                      actual=dict(wrong_write=i % 2 == 1, ordered_path=False)) for i in range(1, 6)]
        model = fit("fixture", "w1", 5, 2, 1, "parent", cases)
        receipt = load("TDDE_SELF_FORECAST")
        self.assertEqual(receipt["model"], model)
        base = dict(version=1, before="e5", command="c6", action=6, level=1,
                    work=dict(tested=7, offered=0, probes=0))
        readout = application(base, "epoch", "proof", model, "read")
        self.assertEqual(receipt["readout"], readout)
        results = dict(wrong_write=False, missed_change=True, ordered_path=True,
                       bound_members=True, empty_expansion=True)
        self.assertEqual(grade(readout, "g6", results), receipt["grade"])
