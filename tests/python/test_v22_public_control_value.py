"""Separate the original designated consumer from its setup obligations."""
import unittest

from tests.bench.v22_public_control_value import membership, baseline, withdrawn, changes, obligation


def story():
    history = [dict(event="start", step=0), dict(event="prepared", step=1), dict(event="read", step=2)]
    paid = dict(event="read", step=2, status="executed", action=[2, -1, -1])
    current = dict(step=1, before="start", event="prepared", segment=1,
                   request=dict(kind="prepare", served=True, handoff="ready", caller=paid["action"],
                                next=paid, current=dict(target=True)))
    row = dict(step=2, event="read", before="prepared", segment=1, action=paid["action"])
    case = dict(index=2, offer=dict(kind="continue", command=paid["action"], opened="prepared"))
    return case, history, [current, row]


class OriginalGoal(unittest.TestCase):
    def test_new_restored_lost_and_held_positions_have_disjoint_meanings(self):
        goal = [[i, 0, 1] for i in range(5)]
        start = [[1, 0, 1, 1, 0]]
        during = [[[0, 1, 1, 1, 0]], [[1, 0, 0, 1, 1]]]
        v = membership(goal, start, during)
        self.assertEqual((v["restored"], v["maintained"], v["new"], v["lost"]), (1, 1, 1, 1))
        self.assertEqual((v["initial"], v["hits"], v["net"], v["still_missing"]), (3, 3, 0, 1))
        self.assertEqual(v["outside"], 0)
        self.assertFalse(v["complete"])
        with self.assertRaises(ValueError):
            membership(goal+goal[:1], start, during)

    def test_caller_counts_from_before_preparation_only_when_it_is_the_real_successor(self):
        case, stream, rows = story()
        self.assertEqual(baseline(case, stream, rows), 0)
        wrong = dict(case, offer=dict(case["offer"], opened="other"))
        with self.assertRaises(ValueError):
            baseline(wrong, stream, rows)
        rows[0]["request"]["next"]["status"] = "expired"
        with self.assertRaises(ValueError):
            baseline(case, stream, rows)
        self.assertEqual(baseline(dict(case, offer=dict(kind="experiment")), stream, rows), 1)

    def test_continuation_debt_includes_its_parent_and_does_not_assign_read_ports(self):
        case, s, rows = story()
        rows[0]["request"]["current"].update(safe=False)
        self.assertFalse(obligation(case, s, rows, True))
        rows[0]["request"]["current"] = None
        self.assertIsNone(obligation(case, s, rows, True))
        self.assertFalse(obligation(case, s, rows, False))
        self.assertIsNone(obligation(case, s, rows, None))
        self.assertTrue(obligation(dict(case, offer=dict(kind="experiment")), s, rows, True))

    def test_cuts_share_one_physical_prefix_and_survival_is_not_a_vote_change(self):
        actual, absent = [6, 1, 1], [6, 1, 2]
        keep = dict(changed=False, choice=actual, lost=[], rebound=dict(x="other"))
        drop = dict(changed=True, choice=absent, lost=["x"], rebound={})
        req = dict(selected=actual, without=absent, direct=True, cut=dict(
            one=dict(s1=drop, s2=keep, s3=drop), equivalent=dict(x=drop),
            confirmation=dict(g=drop), all=drop, restored=dict(keep, rebound={})))
        stats = withdrawn(req)
        self.assertEqual(stats["one"], dict(tests=3, changed=2, retained=1, rebound=1, exposed=1))
        self.assertEqual(stats["all"]["exposed"], 1)
        req["cut"]["one"]["s2"] = dict(keep, choice=absent)
        with self.assertRaises(ValueError):
            withdrawn(req)

    def test_mismatched_or_missing_horizon_has_no_estimated_payoff(self):
        a, b = dict(net=2, eligible=None), dict(net=1, eligible=True)
        self.assertEqual(changes(a, b, ("net", "eligible")), dict(net=1, eligible=None))
        self.assertIsNone(changes(a, None, ("net",)))
        self.assertEqual(changes(b, a, ("net",))["net"], -1)


if __name__ == "__main__":
    unittest.main()
