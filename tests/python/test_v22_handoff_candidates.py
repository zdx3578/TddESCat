from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_handoff_candidates import prospect


class Candidates(TestCase):
    def setUp(self):
        self.cells = [[[1, 1, 4]]]
        self.prior = [dict(event="e1", response=dict(frame=self.cells))]
        self.row = dict(command=[4, -1, -1], scope="scope", safety=[False, False, True],
                        plan=dict(caller=[3, -1, -1], holds=[[2, 0, 4]]),
                        effect=dict(id="consumer", members=[[0, 0], [1, 0]], value=1,
                                    guards=[[0, 0, 2], [1, 0, 2], [2, 0, 4]], sources=["e1"]))
        self.arb = dict(candidates=[dict(action=dict(id=3), question="q", source="relation",
                                         control=False, ready=True)])

    def test_terminal_ceiling_filters_before_an_external_action(self):
        counts, rows, _ = prospect(self.prior, [self.row], self.arb, {"e1"})
        self.assertEqual(counts, dict(routes=1, already_met=1))
        self.assertEqual(rows, [])
        active = deepcopy(self.row)
        active["effect"]["value"] = 7
        counts, rows, _ = prospect(self.prior, [active], self.arb, {"e1"})
        self.assertEqual((counts["positive"], counts["unknown"], counts["protected"]), (1, 1, 1))
        self.assertEqual(rows[0]["bound"]["upper"], 2)
        self.assertEqual(rows[0]["holds"], [[2, 0, 4]])
        self.assertEqual(rows[0]["other"][0]["question"], "q")
        self.assertFalse(rows[0]["other"][0]["qualified"])
        self.assertFalse(rows[0]["bound"]["control"])
        with self.assertRaises(ValueError):
            prospect(self.prior, [active], self.arb, set())
        with self.assertRaises(ValueError):
            prospect(self.prior, [self.row, self.row], self.arb, {"e1"})
