import itertools
import unittest

from scripts.v21_operator_monitor import loss
from scripts.v21_operator_regulation import joint_keys, method_scores, regulate, settlement, verify_regulation


def forecast(i, *, ref=None, changed=True, history=None, previous=()):
    result = dict(before=str(i-1), event=str(i), command=[6, 1, 0], changed=changed,
                  ports=dict(status="forecast", emitted=[True], kinds=["write"], modes=["emit"], lengths=[1]),
                  history=history or dict(observations=3, changes=1), conditioned=None, projection=ref)
    plan = result["regulation"] = regulate(previous, result)
    if plan is not None:
        plan["price"] = dict(allocated=4, elapsed_ns=9)
    result["regulation_result"] = settlement(plan, changed, loss)
    return result


class RegulationTests(unittest.TestCase):
    def test_keep_all_jointly_eligible_methods(self):
        self.assertEqual(joint_keys([(1, 2), (2, 1), (1, 1)], [{1, 2}, {2, 3}, {1, 3}]), [[1], [2]])
        self.assertEqual(joint_keys([(1,), (1,), (1,)], [{1, 2}, {2, 3}, {1, 3}]), [])
        self.assertEqual(joint_keys([(0,), (1,)], [{1, 2}, {2, 3}]), [[]])

    def test_every_minimal_projection_against_exhaustion(self):
        options = [{1}, {2}, {3}, {1, 2}, {1, 3}, {2, 3}, {1, 2, 3}]
        profiles = [(0, 1, 2), (0, 0, 1), (1, 1, 2), (1, 1, 2)]
        for choices in itertools.product(options, repeat=4):
            minimal = []
            for n in range(4):
                for key in itertools.combinations(range(3), n):
                    if any(set(k) <= set(key) for k in minimal):
                        continue
                    blocks = {}
                    for profile, allowed in zip(profiles, choices, strict=True):
                        blocks.setdefault(tuple(profile[k] for k in key), {1, 2, 3}).intersection_update(allowed)
                    if all(blocks.values()):
                        minimal.append(key)
            self.assertEqual(joint_keys(profiles, choices), sorted([i+1 for i in k] for k in minimal))

    def test_switch_regression_and_unsupported_transfer(self):
        a = forecast(1)
        b = forecast(2, previous=[a], changed=False)
        c = forecast(3, previous=[a, b])
        self.assertEqual(a["regulation"]["reason"], "no_trial")
        self.assertEqual(b["regulation"]["policy"], "point")
        self.assertEqual(b["regulation_result"]["selected"], dict(numerator=1, denominator=1))
        self.assertEqual(c["regulation"]["reason"], "conflict")
        self.assertEqual(verify_regulation([a], b, b["regulation"]), b["regulation"])
        self.assertNotEqual(verify_regulation([], b, b["regulation"]), b["regulation"])
        with self.assertRaises(ValueError):
            verify_regulation([a], b, dict(price=dict(allocated=-1, elapsed_ns=9)))
        projected = dict(internal=dict(observations=1, changes=0), external=None)
        d = forecast(4, previous=[a], ref=projected, history=dict(observations=1, changes=1))
        self.assertEqual(d["regulation"]["events"], [])
        e = forecast(5, previous=[a, d], ref=projected)
        self.assertEqual(e["regulation"]["reason"], "ambiguous")
        boundary = forecast(6, previous=[d, e], changed=None)
        self.assertIsNone(boundary["regulation_result"])
        scores = method_scores([a, b, c, boundary])
        self.assertEqual((scores["trials"], scores["paired"], scores["worse"]), (4, 3, 1))
        self.assertEqual((scores["allocated"], scores["elapsed_ns"]), (16, 36))
