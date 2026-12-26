import unittest

from scripts.v22_scope_trials import compare, select
from tests.bench.v22_scope_audit import boundary, check_conflict, parts


class ScopeEvidence(unittest.TestCase):
    def test_domains_and_terminal_answers(self):
        frame = [[0, 2, 0]]
        row = dict(members=[[1, 0]], before=[2], click=[0, 0])
        bound = [[0, 0, 2]]
        dims, _ = parts([(0, row)], [frame], bound, training=False)
        self.assertEqual(dims, (1, 1))
        with self.assertRaisesRegex(ValueError, "wrong visibility"):
            parts([(0, dict(row, answer=[0]))], [frame], bound, training=False)
        with self.assertRaisesRegex(ValueError, "unbound preimage"):
            parts([(0, row)], [[[0, 0, 0]]], bound, training=False)
        self.assertEqual(boundary(bound, 1), [(-1, 0), (0, -1), (0, 1), (1, 0)])
        self.assertEqual(len(boundary([[0, 0, 2], [0, 1, 2]], 1)), 6)

    def test_failed_obligation_and_no_change(self):
        check_conflict((1, 2), [[0, 0]], [1, 2])
        with self.assertRaisesRegex(ValueError, "obstruction"):
            check_conflict((1, 2), [[0, 1]], [1, 2])
        with self.assertRaisesRegex(ValueError, "hidden contradiction"):
            check_conflict((0, 0), [[1, 1]], [1, 2])
        q = dict(members=[[0, 0]], before=[1], click=[1, 0])
        with self.assertRaisesRegex(ValueError, "no supported"):
            select([q, q], [[1], None])
        self.assertEqual(select([q, q], [None, [0]])["index"], 1)

    def test_unknown_cannot_receive_credit(self):
        counts = compare([dict(before=[1])]*5, [[1], [0], None, [1], [1]],
                         [[1], [1], [0], None, [0]], [[1], [1], [0], [1], None])
        self.assertEqual(counts, dict(questions=5, both=1, lost=1, recovered=2, holds=2, changes=1,
                                      unknown=2, incomparable=1))
