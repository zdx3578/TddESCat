import unittest
from itertools import permutations

from scripts.v14_public_windows import binary_group_scores
from scripts.v14_public_validation import reduced_history_key
from tests.bench.v14_computation_process import binary_marginals, checked_history_columns


class HistoryTests(unittest.TestCase):
    def test_lag_and_response(self):
        old = dict(width=1, receipts=False)
        current = dict(width=3, receipts=True)
        points = [dict(event=str(2*x+y), action=1, old=(0,), fine=((x,1),(1,1),(0,y)), output=x^y)
                  for x in range(2) for y in range(2)]
        for order in permutations(points):
            result = checked_history_columns(order, old, current)
            self.assertEqual(result["proof"]["selected"], [1, 4])
            self.assertEqual(len(result["proof"]["deletion"]), 2)
        with self.assertRaises(ValueError):
            checked_history_columns(points, old, dict(current, width=4))
        with self.assertRaises(ValueError):
            checked_history_columns([dict(p, output=p["fine"][0][0]) for p in points], old, current)

    def test_transfer_projection(self):
        basis = dict(before_scope=dict(width=1, receipts=False), after_scope=dict(width=3, receipts=True),
                     selected=[dict(lag=1, field="response"), dict(lag=3, field="command")])
        self.assertEqual(reduced_history_key(basis, []), [[], [None, None]])
        for x in range(3):
            for y in range(3):
                for z in range(3):
                    history = [[x, z], [z, z], [0, y]]
                    self.assertEqual(reduced_history_key(basis, history), [[0], [y, x]])
                    self.assertEqual(reduced_history_key(basis, history[1:]), [[0], [y, None]])
        basis["before_scope"]["receipts"] = True
        basis["selected"].pop(0)
        self.assertEqual(reduced_history_key(basis, [[1, 3]]), [[[1, 3]], [None]])

    def test_joint_marginals(self):
        targets = [dict(domain=[0, 1]), dict(domain=[0, 1, 2]), dict(domain=[False, True])]
        weights = [.25, .75]
        rows = [[0.] * 11 + [1.], [0.] * 6 + [1.] + [0.] * 5]
        output = binary_marginals(targets, [1, 0, None], weights, rows)
        self.assertEqual(output, {0: dict(probability=1., outcome=1), 2: dict(probability=.25, outcome=None)})
        self.assertEqual(binary_marginals(targets, [0, 1, 1], [.25, .5], rows), {})
        with self.assertRaises(ValueError):
            binary_marginals(targets, [0, 1, 1], weights, [rows[0], rows[1][:-1]])

    def test_group_means(self):
        points = [dict(event=i, scope="a", group=group, status="scored", target=dict(domain=[0,1]),
                       probability=p, outcome=y) for i, (group,p,y) in enumerate([(1,.5,0), (1,.5,1), (2,1.,0)])]
        missing = dict(points[0], scope="b", status="missing_probability")
        first, second = binary_group_scores([*points, points[0], missing])
        self.assertEqual(first["brier"], .625)
        self.assertEqual(first["by_group"], {1:.25, 2:1.})
        self.assertIsNone(second["brier"])
        with self.assertRaises(ValueError):
            binary_group_scores([*points, dict(points[1], probability=.8)])
