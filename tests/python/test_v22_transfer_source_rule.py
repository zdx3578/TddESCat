"""A cold start may inherit one pure, checked rule and no proposed action."""
import unittest
from copy import deepcopy

from scripts.v22_generated_methods import MethodReview
from scripts.v22_operational import digest
from tests.bench.v22_transfer_source_rule import CHOSEN, PARENT, plant, schedule


class SourceTest(unittest.TestCase):
    def test_schedule_depends_only_on_seed_step_and_legal_ordinary_menu(self):
        for title in CHOSEN:
            for i in range(1, 51):
                candidates = [[n, -1, -1] for n in (1, 2, 4)]
                ordered = sorted(candidates, key=lambda c: digest([PARENT, title, i, c]))
                self.assertEqual(schedule(i, title, [3, -1, -1], [7, 3, 6, 4, 1, 2]), ordered[0])
                self.assertEqual(schedule(i, title, None, [4, 1, 2]), ordered[0])
        self.assertIsNone(schedule(2, CHOSEN[0], [1, -1, -1], [6, 7, 1]))

    def test_transfer_cannot_copy_live_or_pending_knowledge(self):
        source = dict(generation=1, parent=None, proofs=[dict(at=41, roots={"a", "b"})])
        ledger = MethodReview(7)
        plant(ledger, source)
        self.assertEqual(set(ledger.library.methods), {PARENT})
        source["proofs"].clear()
        self.assertTrue(ledger.library.methods[PARENT]["proofs"])
        with self.assertRaises(ValueError):
            plant(ledger, deepcopy(ledger.library.methods[PARENT]))
        for k, value in (("previous", "a"), ("active", {"a": "b"}), ("sequence", 10)):
            other = MethodReview(7)
            setattr(other, k, value)
            with self.assertRaises(ValueError):
                plant(other, ledger.library.methods[PARENT])

    def test_disallow_new_proof_or_changed_chronology(self):
        source = dict(generation=1, parent=None, proofs=[dict(at=41, roots={"a", "b"})])
        for row in (dict(source, generation=2), dict(source, parent="a"), dict(source, proofs=[]),
                    dict(source, proofs=source["proofs"]*2), dict(source, proofs=[dict(at=43, roots={"a"})])):
            with self.assertRaises(ValueError):
                plant(MethodReview(7), row)
