"""A physical successor is never an objective grant to a different branch."""
import unittest

from tests.bench.v22_public_control_outcomes import compare, horizon, gross, aggregate


class Outcomes(unittest.TestCase):
    def test_progress_and_goal_require_distinct_conditions(self):
        row = dict(status="boundary", trace=[], reproduced=True, opening=[1, -1, -1])
        reply = dict(levels_completed=3)
        status = horizon(row, [reply], 2, expected=reply)
        self.assertEqual(status, dict(first=1, later=None, verified=True))
        self.assertEqual(horizon(row, [reply], 2, expected=dict(levels_completed=4)),
                         dict(first=None, later=None, verified=False))
        row["status"] = "complete"
        row["trace"] = [{"certificate": {}}]
        self.assertEqual(horizon(row, [reply, dict(levels_completed=5)], 2, expected=reply)["later"], 3)
        row["reproduced"] = False
        self.assertEqual(horizon(row, [reply, reply], 2, expected=reply),
                         dict(first=1, later=None, verified=True))

    def test_terminal_progress_only_survives_at_the_declared_last_call(self):
        final = dict(status="boundary", trace=[dict(certificate={})], reproduced=True)
        receipts = [dict(levels_completed=2), dict(levels_completed=3)]
        self.assertEqual(horizon(final, receipts, 2, length=1)["later"], 1)
        self.assertIsNone(horizon(final, receipts, 2, length=2)["later"])

    def test_repeated_calls_and_atomic_cuts_cannot_inflate_the_effect(self):
        value = dict(initial=1, total=1, complete=True, restored=1, new=0, lost=0)
        item = dict(game="demo", budget_prefix="signed", role="continue", native="unknown",
                    coverage=dict(coverage="separate", declaration="separate", training="unknown"),
                    arms=dict(selected=dict(deadline=value), alternative=dict(deadline=None)),
                    effects=dict(deadline=None, immediate=dict(target=1, outside=-2), residual=None,
                                 progress=dict(first=0, later=None)),
                    exposure=dict(one=dict(tests=10, changed=3, exposed=1)))
        result = aggregate([item])
        self.assertEqual(result["all"]["scope_independent"], 0)
        self.assertEqual(result["all"]["deadline_unknown"], 1)
        self.assertEqual(result["by_cut"]["one"]["tests"], 10)
        self.assertEqual(result["by_cut"]["one"]["immediate_target"], 1)
        with self.assertRaises(ValueError):
            aggregate([item, item])
        current = dict(item, role="prepare")
        stats = aggregate([current])["all"]
        self.assertEqual(stats["residual_not_applicable"], 1)
        self.assertEqual(stats["residual_unknown"], 0)
        absent = dict(item, category="none")
        stats = aggregate([absent])["all"]
        self.assertEqual(stats["residual_no_opportunity"], 1)
        self.assertEqual(stats["residual_unknown"], 0)

    def test_earlier_prep_is_includeable_only_with_an_executed_parent(self):
        goal = [[0, 0, 5]]
        prep = dict(frame=[[[9, 2]]])
        original = [[5, 2]]
        after = [dict(frame=[[[5, 2]]])]
        v = gross(goal, original, [prep], after)
        self.assertEqual((v["new"], v["restored"], v["net"]), (0, 1, 0))
        direct = gross(goal, prep["frame"][-1], [], after)
        self.assertEqual((direct["new"], direct["restored"], direct["net"]), (1, 0, 1))

    def test_one_step_cannot_be_credited_as_unobserved_late_gain(self):
        a = dict(progress=dict(first=1, later=None), immediate=None, deadline=None, residual=None)
        b = dict(progress=dict(first=0, later=0), immediate=None, deadline=None, residual=None)
        delta = compare(a, b)
        self.assertEqual(delta["progress"], dict(first=1, later=None))
        self.assertIsNone(delta["deadline"])
        self.assertIsNone(delta["residual"])


if __name__ == "__main__":
    unittest.main()
