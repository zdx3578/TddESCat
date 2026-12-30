"""Outcome identities and full denominators for the precommitted handoff study."""
from copy import deepcopy
import unittest

from tests.bench.v22_waiting_prices import arms, assess, pair, total
from tests.bench.v22_waiting_trials import price
from tests.python.test_v22_conditional_live import reply
from tests.python.test_v22_waiting_trials import ready


def measured():
    order = ready()
    caller = order["end"]["consumer"]
    alt = order["commands"]["original"]
    order.update(authority=False, origin="before")
    order["permit"].update(arm=alt, progress=0, authority=False, direct=False)
    order["permit"]["check"].update(protected=3)
    order["reply"]["monitor"].update(single="withdrawn", complete="withdrawn", selected=caller,
                                       outcome=dict(ready=True, status="natural", authority=False))
    order["reply"]["later"] = dict(ballot=dict(selected=alt), served=False, offer=None)
    order["commands"]["scheduled"] = alt
    a, b = reply(1, 4), reply(5, 1)
    def terminal(command, result, follow):
        second, third = reply(result, command[0]), reply(follow, order["trailing"][0])
        return dict(command=command, second=price(order, a, b, second), subsequent="issue",
                    third=dict(command=order["trailing"], end=price(order, a, b, second, third)))
    case = dict(game="A", step=5, prefix="P", anchor="A", first=alt, chosen=dict(use=order["end"]),
                watch=dict(mode="passive"), labels=dict(coverage=alt), original=dict(served=False))
    return dict(case=case, seal="before", reservation=order, overlap=[],
                terminals=[terminal(caller, 9, 1), terminal(alt, 1, 9)])


class Cost(unittest.TestCase):
    def test_two_actions_and_fixed_followup_can_have_opposite_effects(self):
        row = measured()
        groups = arms(row)
        x, y = groups["original"], groups["monitor"]
        self.assertEqual(x, groups["scheduled"])
        self.assertEqual(y, groups["physical"])
        self.assertEqual(pair(x, y, "second")["gained"], 1)
        self.assertEqual(pair(x, y, "third")["lost"], 1)
        self.assertEqual(y["third"]["earned"], False)
        self.assertTrue(x["third"]["later_only"])
        report = total([assess(row)])
        self.assertEqual(report["counts"]["switch"], 1)
        self.assertEqual(report["counts"]["branches"], 2)
        self.assertEqual(report["counts"]["first_checked"], 3)
        self.assertEqual(report["counts"]["first_broken"], 0)
        self.assertEqual(report["second"]["monitor"]["second_checked"], 1)
        self.assertEqual(report["second"]["original_monitor"]["attained_delta"], 1)
        self.assertEqual(report["third"]["original_monitor"]["attained_delta"], -1)
        self.assertEqual(report["third"]["monitor"]["lost_later"], 1)

    def test_no_opportunity_or_changed_budget_stays_in_the_denominator(self):
        zero = measured()
        del zero["reservation"], zero["terminals"]
        zero["case"]["watch"] = zero["case"]["chosen"] = None
        zero["case"].update(step=2, prefix="Q")
        row = measured()
        t = row["terminals"][1]
        t.update(subsequent="budget", third=None)
        out = total([assess(zero), assess(row)])
        self.assertEqual(out["counts"]["steps"], 2)
        self.assertEqual(out["counts"]["selected"], 1)
        self.assertEqual(out["third"]["original_monitor"]["unavailable"], 1)
        self.assertEqual(out["third"]["monitor"]["known"], 1)
        self.assertEqual(out["third"]["original"]["unavailable"], 1)
        with self.assertRaises(ValueError):
            total([assess(row), assess(row)])

    def test_duplicate_branch_changed_caller_guard_or_grant_are_rejected(self):
        for key in ("duplicate", "missing", "horizon", "member", "guard", "later", "authority", "paid", "source"):
            row = measured()
            current = row["terminals"][0]
            r = row["reservation"]
            if key == "duplicate":
                row["terminals"].append(deepcopy(current))
            elif key == "missing":
                row["terminals"].pop()
            elif key == "horizon":
                current["second"]["cost"] = 1
            elif key == "member":
                current["second"]["members"]["hits"] = 0
            elif key == "guard":
                current["second"]["first_damage"] = 1
            elif key == "later":
                current["third"]["command"] = [2, -1, -1]
            elif key == "authority":
                r["authority"] = True
            elif key == "paid":
                r["permit"]["eligible"] = False
            elif key == "source":
                r["reply"]["monitor"]["single"] = "natural"
            with self.subTest(key=key), self.assertRaises(ValueError):
                arms(row)

    def test_a_repeated_endpoint_and_a_repeated_full_plan_are_distinct(self):
        early = assess(measured())
        late = dict(early, prefix="later", step=6)
        third = dict(early, prefix="latest", step=7, trailing=[4, -1, -1])
        result = total([early, late, third])
        self.assertEqual(result["counts"]["distinct_endpoint"], 1)
        self.assertEqual(result["second"]["repetitions"]["uniform_gain"], 1)
        self.assertEqual(result["third"]["repetitions"]["plans"], 2)
        self.assertEqual(result["third"]["repetitions"]["uniform_loss"], 1)
        self.assertEqual(result["third"]["repetitions"]["insufficient"], 1)

    def test_unknown_receipt_does_not_pay_either_side(self):
        row = measured()
        t = row["terminals"][0]
        t.update(second=dict(cost=2, progress=1, attained=None, earned=None, members=None, whole=None),
                 subsequent="boundary", third=None)
        out = total([assess(row)])
        self.assertEqual(out["second"]["original_monitor"]["unknown"], 1)
        self.assertEqual(out["second"]["monitor"]["progress"], 1)
        self.assertEqual(out["second"]["monitor"]["unknown"], 1)
        self.assertEqual(out["third"]["original_monitor"]["unavailable"], 1)


if __name__ == "__main__":
    unittest.main()
