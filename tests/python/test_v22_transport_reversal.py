import unittest

from tests.bench import v22_transport_reversal as reverse
from tests.bench.v22_reversal_lessons import history
from tests.bench.v22_reversal_trials import score


def example():
    x = [5, 3, 5, 7, 4, 6, 3]
    a, b = [6, 1, 3], [6, 3, 1]
    rows = [dict(before=[u], after=[v], event=str(i), command=a if i else b)
            for i, (u, v) in enumerate(zip(x, x[1:]))]
    return dict(rows=rows, id=1, lesson="seed", origin=[3], mark=4,
                shape=[1, 9], command=a, menu=[6])


def response(cells, level=0):
    return dict(frame=[[cells]], full_reset=False, state="NOT_FINISHED",
                levels_completed=level, available_actions=[6])


class ReversalTests(unittest.TestCase):
    def test_complete_commands(self):
        item = example()
        q, = reverse.derive(item)["questions"]
        self.assertEqual(q["command"], [6, 3, 1])
        self.assertEqual(q["direct"], [1])
        self.assertEqual(q["teachers"], ["0"])
        self.assertEqual(q["witness"], dict(reverse=[6], restored=[3], returned=[3], ordinary=[3]))
        self.assertEqual(reverse.derive(item, {"0"})["status"], "withdrawn")
        self.assertEqual(reverse.derive(item, {"1"})["status"], "withdrawn")
        self.assertEqual(reverse.derive(dict(item, menu=[1]))["status"], "unavailable")
        self.assertEqual(reverse.derive(dict(item, command=[6, 2, 1]))["status"], "unknown")
        with self.assertRaises(ValueError):
            reverse.derive(dict(item, origin=[4]))
        with self.assertRaises(ValueError):
            reverse.derive(dict(item, rows=item["rows"][:1]+item["rows"][2:]))
        with self.assertRaises(ValueError):
            reverse.derive(dict(item, rows=item["rows"]+item["rows"]))

    def test_counterexample_does_not_select_a_reversal(self):
        item = example()
        item["rows"][0]["before"] = [3]
        q, = reverse.derive(item)["questions"]
        self.assertIsNone(q["witness"])
        item["rows"][0]["before"] = [1]
        q, = reverse.derive(item)["questions"]
        self.assertIsNone(q["witness"])
        # No observations from a different command may stand in for B.
        self.assertFalse(reverse.derive(dict(item, rows=item["rows"][1:]))["questions"])

    def test_cut_before_decision(self):
        records = [dict(action=[6, 1, 3], response=response(p))
                   for p in ([4, 0], [0, 4], [4, 0], [0, 4])]

        def teach():
            return history(records, 4, "seed")

        self.assertEqual(len(teach()["rows"]), 3)
        records[2]["response"]["full_reset"] = True
        self.assertEqual(len(teach()["rows"]), 1)
        records[2]["response"]["full_reset"] = False
        records[2]["action"] = [7, -1, -1]
        self.assertEqual(len(teach()["rows"]), 1)
        records[3]["response"]["levels_completed"] = 1
        self.assertEqual(teach()["rows"], [])

    def test_restore_is_scoped(self):
        item = example()
        q, = reverse.derive(item)["questions"]
        e = dict(item, frame="different", **{k: q[k] for k in ("witness", "direct")})
        after = response([0, 0, 4, 0, 0, 0, 0, 0, 1])
        got = score("AB", e, after)["counts"]
        self.assertEqual(got["restored_target"], 1)
        self.assertEqual(got["restored_frame"], 0)
        self.assertEqual(got["distinguished"], 0)
        stayed = score("B", e, after)["counts"]
        self.assertEqual(stayed["distinguished"], 1)
        self.assertEqual(stayed["plain_wrong"], 1)
        self.assertEqual(stayed["inverse_wrong"], 1)
        won = score("B", e, response([0, 0, 0, 0, 0, 4, 0, 0, 0]))["counts"]
        self.assertEqual(won["inverse_only"], 1)
        self.assertEqual(won["plain_only"], 0)
        with self.assertRaises(ValueError):
            score("BA", e, response([4, 0]))
