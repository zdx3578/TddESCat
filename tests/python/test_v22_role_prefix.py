"""Historical prefix checks bind all obligations before observing the action."""
from io import StringIO
from types import SimpleNamespace
import unittest

from tests.bench.v22_role_prefix import COUNTERS, freeze, score


class RolePrefix(unittest.TestCase):
    def proposal(self, targets, *, metadata="1 -1 -1 2 -1 -1 0 1 0 1 1", count=1):
        header = " ".join(map(str, (1, count, 1, 2, 3, 4, *([0]*len(COUNTERS)))))
        answer = f"{header}\n{metadata} 2 {targets}\n"
        before = {"frame": [[[7, 7]]], "available_actions": [1, 2, 7]}
        return freeze(SimpleNamespace(stdin=StringIO(), stdout=StringIO(answer)), before, True, 1)["offers"]

    def test_mixed_requires_both(self):
        offers = self.proposal("0 0 7 8 1 0 7 7")
        for image, expected in (([[8, 7]], True), ([[8, 9]], False), ([[7, 7]], False), ([[7, 9]], False)):
            with self.subTest(image=image):
                hits, totals = score(offers, [1, -1, -1], [image])
                self.assertEqual(hits, [expected])
                self.assertEqual(totals, dict(mixed_offered=1, mixed_matched=1, mixed_hits=int(expected),
                                              mixed_change_misses=int(image[0][0] != 8),
                                              mixed_hold_misses=int(image[0][1] != 7)))
        for action, frames in (([2, -1, -1], [[[8, 7]]]), ([1, -1, -1], [])):
            hits, totals = score(offers, action, frames)
            self.assertEqual(hits, [])
            self.assertEqual((totals["mixed_offered"], totals["mixed_matched"]), (1, 0))

    def test_projection_traffic_normalizes_only_extra_questions(self):
        from tests.bench.v22_role_equivalence import ordinary
        row = dict(calls=9, sent=516, received=309, work=dict(
            translation_calls=2, translation_sent=201, translation_received=72, transport_digits=103))
        self.assertEqual(ordinary(row), dict(calls=7, sent=212, received=134))
        for name, invalid in (("translation_calls", 0), ("translation_calls", 10),
                              ("translation_sent", 500), ("translation_received", 1), ("transport_digits", -1)):
            with self.assertRaises(ValueError):
                ordinary({**row, "work": {**row["work"], name: invalid}})
        self.assertEqual(ordinary(dict(calls=2, sent=19, received=12, work={})),
                         dict(calls=2, sent=19, received=12))

    def test_marginal_targets_are_bound_to_the_original_composition(self):
        from tests.bench.v22_translation_delta import compare, observed
        action = [1, -1, -1]
        proposal = dict(command=action, targets=[[0, 0, 3, 5], [1, 0, 3, 3]])
        prior, after = [[3, 3]], [[5, 3]]
        row = dict(comparable=True, action=action, offers=[proposal]*2, matched_hits=[True]*2)
        before = observed(row, prior, after)
        self.assertEqual(len(before), 1)
        after_groups = {((0, 0, 3, 5), (1, 0, 3, 7))}
        entries, totals = compare(before, after_groups, prior, after, [[0, 0, 3, 5]])
        self.assertEqual(len(entries), 2)
        self.assertEqual(totals, {"added_miss": 1, "added_covered": 0, "removed_hit": 1, "removed_covered": 1,
                                 "added_write_unwritten_miss": 1, "removed_hold_unwritten_hit": 1})
        with self.assertRaises(ValueError):
            observed({**row, "matched_hits": [True, False]}, prior, after)
        with self.assertRaises(ValueError):
            compare(before, set(), prior, after, [[-1, 0, 3, 5]])

    def test_all_change(self):
        offers = self.proposal("0 0 7 8 1 0 7 9")
        hits, totals = score(offers*2, [1, -1, -1], [[[8, 9]]])
        self.assertEqual(hits, [True, True])
        self.assertEqual(sum(totals.values()), 0)

    def test_unbound_or_vacuous(self):
        for targets in ("0 0 7 7 1 0 7 7", "0 0 7 8 1 0 9 9", "0 0 7 8 0 0 7 7",
                        "0 0 7 8 -1 0 7 7", "0 0 7 8 1 -1 7 7", "0 0 7 8 2 0 7 7",
                        "0 0 7 8 1 1 7 7", "0 0 7 -1 1 0 7 7", "0 0 7 256 1 0 7 7", "0 0 7 8"):
            with self.subTest(targets=targets), self.assertRaisesRegex(ValueError, "unbound target"):
                self.proposal(targets)

    def test_malformed_pair(self):
        for fields in ("0 1 0 -1 1", "0 0 0 1 0", "0 2 0 1 1"):
            with self.assertRaises(ValueError):
                self.proposal("0 0 7 8 1 0 7 7", metadata="1 -1 -1 2 -1 -1 "+fields)
        with self.assertRaises(ValueError):
            self.proposal("0 0 7 8 1 0 7 7", count=-1)
