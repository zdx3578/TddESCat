"""Pre-action constraints must never acquire a future label or count an extra vote."""
from copy import deepcopy
import unittest

from scripts.v22_generated_methods import MethodReview
from scripts.v22_finite_capabilities import executable, plan_for
from scripts.v22_revision_bounds import replacement, screen


def pair(x, y, event, cmd):
    p, definition = executable((1, 2, 3, 4, 5))
    return dict(proof=dict(program=p, definition=definition, question="shape"), before=str(event-1),
                command=cmd, edits=[[[i, v] for i, v in enumerate(r, 1) if v] for r in (x, y)],
                seal="s"+str(event), plan=plan_for([x, y], p["observed"]))


def series(group="3", cap_only=False):
    for i, (action, n, total) in enumerate(((1, 2, 2), (2, 0, 0), (1, 0, 0), (1, 0, 0)), 1):
        cmd = [action, -1, -1]
        x, y = [0, 0], [1]*n+[0]*(2-n)
        cap = pair(x, y, i, cmd)
        q = dict(event=str(i), before=str(i-1), seal=cap["seal"], definition=cap["proof"]["definition"],
                 status="open" if cap_only and i == 3 else "settled", values=dict(totals=[total, 0, 0]))
        yield (i, str(i-1), str(i), group if i == 3 else str(i), cmd, [[0, 0]], [[[0, 0]]],
               True, dict(capability=cap), dict(capability=q))


class BoundRevisionTests(unittest.TestCase):
    def test_suppression_is_not_a_vote_but_can_cause_real_repair(self):
        old, new = MethodReview(4), MethodReview(5)
        seq = list(series())
        for args in seq[:3]:
            raw, previous = old.simulate(*args)
            issued, paid = new.simulate(*args)
        self.assertEqual(raw["calls"][0]["expected"], 2)
        self.assertNotIn("challenges", previous)
        self.assertEqual((issued["calls"], paid["uses"]), ([], []))
        self.assertEqual(issued["challenges"][0]["answer"]["kind"], "forced")
        self.assertEqual(paid["challenges"][0]["status"], "refuted")
        self.assertEqual(paid["challenges"][0]["replacement"], "supported")
        self.assertEqual(paid["repairs"][0]["ports"], [1, 3])
        self.assertEqual(paid["withdrawn"][0]["members"], [1])
        post, proof = new.simulate(*seq[3])
        self.assertEqual(post["calls"][0]["id"], paid["repairs"][0]["id"])
        self.assertEqual(proof["uses"][0]["status"], "supported")

    def test_unknown_group_or_unpaid_measurement_does_not_revise(self):
        for seq in (series("2"), series(cap_only=True)):
            new = MethodReview(5)
            for args in list(seq)[:3]:
                plan, paid = new.simulate(*args)
            self.assertEqual(paid["challenges"][0]["status"], "unknown")
            self.assertEqual(paid["challenges"][0]["replacement"], "unknown")
            self.assertEqual(paid["repairs"], [])
            self.assertEqual(paid["withdrawn"], [])
            self.assertIn(plan["challenges"][0]["id"], new.active)

    def test_projection_is_held_out_until_its_own_settlement(self):
        item = dict(ports=[1], rows=[[10, 1, 1, 6], [10, 5, 2, 6]], target=[5, 1])
        actual = replacement(item, [10, 1, 2, 6], 0, 2)
        self.assertEqual((actual["kind"], actual["ports"], actual["expected"]), ("projection", [2], 1))
        self.assertEqual(replacement(item, [10, 1, 0, 6], 0, 2)["kind"], "open")
        item = dict(ports=[1], rows=[[10, 1, 1, 1], [10, 5, 2, 2], [10, 4, 3, 3]], target=[5, 1, 2])
        uncertain = replacement(item, [10, 1, 2, 3], 0, 2)
        self.assertEqual(uncertain["kind"], "open")
        self.assertEqual(uncertain["candidates"], [1, 2])

    def test_joint_refusal_does_not_blame_any_member_before_measurement(self):
        cap = pair([1, 0], [0, 0], 3, [1,-1,-1])
        calls = [dict(id="r", method=None, generation=0, purpose="aggregate", inputs=[2, 1],
                      expected=1, members=[1, 2])]
        live, denied = screen(cap, calls, {}, lambda *_: self.fail("no substitute should be guessed"))
        self.assertEqual(live, [])
        self.assertEqual([c["reason"] for c in denied], ["joint", "joint"])
        self.assertTrue(all(c["upper"] == 1 and c["subset"] == [1, 2] for c in denied))

    def test_tampering_drops_the_entire_payment(self):
        for key in ("upper", "replacement"):
            ledger = MethodReview(5)
            seq = list(series())
            for args in seq[:2]:
                ledger.simulate(*args)
            plan, paid = deepcopy(ledger).simulate(*seq[2])
            (plan if key == "upper" else paid)["challenges"][0][key] = 999
            self.assertRaises(ValueError, ledger.verify, *seq[2][:8], plan, paid, *seq[2][8:])

    def test_feedback_is_independent_of_mathematical_replacement(self):
        from tests.bench.v22_constraint_effects import assess, branch_without_payment, WithoutFeedback
        blocked = WithoutFeedback(5)
        active = MethodReview(5)
        for i, args in enumerate(series(), 1):
            alt = branch_without_payment(blocked, args)
            plan, paid = active.simulate(*args)
            if i == 3:
                self.assertEqual(alt, {1: (0, 0, "supported")})
                self.assertEqual(assess(plan, paid), alt)
                self.assertEqual(assess(plan, paid, omit=True), {})
                self.assertEqual(assess(plan, paid, projection=False), alt)
                self.assertNotIn(paid["repairs"][0]["id"], blocked.active)
                duplicate = deepcopy(paid)
                duplicate["uses"] = paid["challenges"]
                self.assertRaises(ValueError, assess, plan, duplicate)

    def test_aggregate_projection_has_no_future_query_input(self):
        from collections import Counter
        from tests.bench.v22_constraint_effects import verify_challenge
        from scripts.v22_generated_methods import observed_row
        from scripts.v22_method_clients import clients
        active = MethodReview(5)
        for args in list(series())[:2]:
            active.simulate(*args)
        args = list(series())[2]
        _, profile = clients(args[8], args[1], args[4], args[5])
        old = next(iter(active.active.values()))
        row = observed_row(args[5], 1, args[4], active.previous["command"], old, profile)
        issue, paid = deepcopy(active).simulate(*args)
        cap = args[8]["capability"]
        q, value = issue["challenges"][0], paid["challenges"][0]
        verify_challenge(q, value, old, cap, row, Counter())
        for name in ("expected", "upper", "inputs"):
            self.assertRaises(ValueError, verify_challenge, dict(q, **{name: 999}), value, old, cap, row, Counter())

    def test_nonleading_inputs_are_renamed_inside_the_visible_shape(self):
        from scripts.v22_revision_bounds import intervals
        from tests.bench.v22_projection_limits import envelope
        cap = deepcopy(pair([0], [0], 1, [1, -1, -1]))
        p = cap["proof"]["program"]
        p["sig"]["available"] = [1, 0, 0]
        # Visible inputs are the second estimate and the observed value.
        # Their equal orbit also includes [0,1,1] after nominal renaming.
        self.assertEqual(intervals(cap)([2]), (0, 1))
        self.assertEqual(envelope(cap, [2]), (0, 1))

    def test_retire_only_preserves_revocation_and_ordinary_conflicts(self):
        from tests.bench.v22_constraint_effects import RetireOnly
        baseline = RetireOnly()
        live = MethodReview(5)
        for args in list(series())[:3]:
            old, paid = baseline.simulate(*args)
            current, actual = live.simulate(*args)
            self.assertEqual(old, current)
        self.assertEqual(paid["withdrawn"], actual["withdrawn"])
        self.assertEqual(paid["challenges"], actual["challenges"])
        self.assertEqual(paid["repairs"], [])
        self.assertFalse(baseline.active)
        self.assertTrue(live.active)

    def test_math_constants_are_removed_from_every_learning_arm(self):
        from tests.bench.v22_constraint_effects import residual
        q = next(iter(series()))
        final = list(series())[-1]
        raw = {"active": {1: (0, 0, "supported")}, "inactive": {}}
        forced, uncertain = residual(final[8]["capability"], final[9]["capability"], raw)
        self.assertEqual(forced, {1: 0, 2: 0})
        self.assertEqual(uncertain, {"active": {}, "inactive": {}})
        other, both = residual(q[8]["capability"], q[9]["capability"], raw)
        self.assertEqual(other, {})
        self.assertEqual(both, raw)
