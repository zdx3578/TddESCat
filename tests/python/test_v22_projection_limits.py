"""Audit finite count ranges without opening subsequent observations."""
from copy import deepcopy
import unittest

from scripts.v22_finite_capabilities import executable, plan_for
from tests.bench.v22_projection_limits import envelope, inspect_bounds


def request(first, second, supported=(1, 2, 3, 4, 5)):
    program, _ = executable(supported)
    return dict(proof=dict(program=program), plan=plan_for([first, second], supported))


class BoundsTests(unittest.TestCase):
    def test_known_and_open_groups(self):
        self.assertEqual(envelope(request([0, 1], [0, 1]), [1]), (0, 0))
        a = request([0, 1], [0, 0])
        self.assertEqual(envelope(a, [1]), (0, 1))
        self.assertEqual(envelope(a, [2]), (0, 1))
        self.assertEqual(envelope(a, [3]), (0, 2))
        self.assertEqual(envelope(a, [1, 2]), (0, 1))
        self.assertEqual(envelope(a, [1, 2, 3]), (1, 2))
        self.assertEqual(envelope(request([0, 1], [0, 0], (1, 2)), [1, 2, 3]), (0, 1))

    def test_weighted_constants_and_root_order(self):
        a = request([0, 1, 2], [0, 1, 2])
        b = deepcopy(a)
        b["proof"]["program"]["roots"].reverse()
        self.assertEqual(envelope(a, [1]), (0, 0))
        self.assertEqual(envelope(b, [1]), (0, 3))
        self.assertRaises(ValueError, envelope, a, [4])
        self.assertRaises(ValueError, envelope, a, [1, 1])
        b["plan"]["groups"][0]["weights"] = -3
        self.assertRaises(ValueError, envelope, b, [1])

    def test_excluded_unknown_does_not_become_a_paid_refutation(self):
        a = request([0, 1], [0, 1])
        c = dict(id="r", expected=1, purpose="aggregate", members=[1], generation=2)
        p = dict(calls=[c])
        u = dict(c, actual=None, status="unknown")
        result = inspect_bounds(a, p, dict(uses=[u], event="e"))
        self.assertEqual(result["counts"]["excluded_unknown"], 1)
        self.assertNotIn("excluded_refuted", result["counts"])
        with self.assertRaises(ValueError):
            inspect_bounds(a, p, dict(uses=[dict(c, actual=1, status="supported")], event="e"))

    def test_joint_impossibility_and_reordered_outcomes(self):
        a = request([0, 1], [0, 0])
        calls = [dict(id=str(n), expected=1, purpose="aggregate", members=[n], generation=1) for n in (1, 2)]
        uses = [dict(c, actual=0, status="refuted") for c in reversed(calls)]
        result = inspect_bounds(a, dict(calls=calls), dict(uses=uses, event="e"))
        self.assertEqual(result["counts"]["joint_only_events"], 1)
        self.assertEqual(result["examples"]["joint_only"]["upper"], 1)
        self.assertNotIn("excluded", result["counts"])
        with self.assertRaises(ValueError):
            inspect_bounds(a, dict(calls=calls), dict(uses=uses[:1], event="e"))

    def test_nonboolean_tables_and_missing_bindings(self):
        from tests.bench.v22_projection_limits import contribution
        p = dict(sig=dict(sizes=[3], operations=[[2, 1, 0, 1, 1, 2, 0]]),
                 code=[[0, 1, 0, 1], [1, 1, 0, 1]], roots=[2])
        self.assertEqual(contribution(p, [1]), [2])
        p["code"][1][1] = 2
        self.assertRaises(ValueError, contribution, p, [1])
