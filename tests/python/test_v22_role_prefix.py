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
