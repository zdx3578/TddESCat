from unittest import TestCase

from scripts.v22_operational import digest
from tests.bench.v22_site_controls import compare, schedule


def reply(cmd, *frames):
    return dict(action_input=dict(id=cmd[0], data={}), frame=[[list(row)] for row in frames])


def proof(r):
    return dict(status="aligned", receipt=digest(r))


class OriginalCommandTests(TestCase):
    def setUp(self):
        self.row = dict(game="g", horizon=50, index=4, frame="f", prefix="u",
                        command=[2, -1, -1], paid=[1, -1, -1],
                        roles=[dict(command=[2, -1, -1], prior=0,
                                    predictions=[[1, 1, 0, 1], [2, 1, 0, 0], [3, 1, 1, 0]])])
        self.old = reply(self.row["paid"], (0, 0, 1))
        self.new = reply(self.row["command"], (0, 0, 1), (0, 1, 2))

    def test_reuse_same_complete_control_only(self):
        rows = [self.row, dict(self.row, command=[4, -1, -1]), dict(self.row, prefix="v"),
                dict(self.row, paid=[6, 0, 4]), dict(self.row, paid=[6, 4, 0])]
        result = schedule(rows)
        self.assertEqual(result["paired"], [0, 0, 1, 2, 3])
        with self.assertRaises(ValueError):
            schedule([self.row, dict(self.row, frame="other")])
        with self.assertRaises(ValueError):
            schedule([dict(self.row, paid=self.row["command"])])

    def test_distinguish_trajectory_from_endpoint(self):
        a, b = self.old, self.new
        c, records = compare(self.row, proof(a), proof(b), a, b, digest(a))
        self.assertEqual(c["different_final_cells"], 2)
        self.assertEqual(c["disagreements"], 2)
        self.assertEqual(c["different"], 1)
        self.assertEqual(c["requested"], 1)
        self.assertEqual(c["requested_different"], 0)
        self.assertEqual(c["requested_trajectory"], 1)
        self.assertEqual(c["different_lengths"], 1)
        self.assertEqual([r["winner"] for r in records], ["relative", "fixed"])

    def test_discontinuity_divergence_and_unbound_response(self):
        a, b = self.old, self.new
        invalid = dict(status="divergent")
        for left, right, original in ((invalid, proof(b), digest(a)), (proof(a), invalid, digest(a)),
                                      (proof(a), proof(b), "different")):
            result, rows = compare(self.row, left, right, a, b, original)
            self.assertFalse(rows)
            self.assertEqual(result["aligned"], 0)
        with self.assertRaises(ValueError):
            compare(self.row, proof(a), proof(b), b, a, digest(a))
        with self.assertRaises(ValueError):
            compare(dict(self.row, roles=self.row["roles"]*2), proof(a), proof(b), a, b, digest(a))
