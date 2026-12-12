"""Finite bound relations for the independent joint-goal checker."""

from itertools import product
import unittest

from scripts.v18_joint_goal import joint_source_queries, joint_terminals


class JointGoalTest(unittest.TestCase):
    def test_stop_is_uniform_on_the_visible_class(self):
        for labels in product(range(3), repeat=3):
            for flags in product((True, False), repeat=3):
                rows = list(zip(labels, flags, strict=True))
                expected = {v for v in labels if all(flag for w, flag in rows if v == w)}
                self.assertEqual(joint_terminals(True, rows), expected)
                self.assertFalse(joint_terminals(False, rows))

    def test_bound_outputs_never_mix_operands_or_rules(self):
        candidate = dict(rule="r", mechanism="m", bindings=[[0], [1]], expected={"u": 3, "v": 4})
        target = [dict(interface=k, operand=[i], value=i+3) for i, k in enumerate("xy")]
        inputs = [(dict(t, port=i+1, query=k, model="r"),
                   dict(channel=k, definition_version="m", before_ref="s", action="a"), True)
                  for i, (k, t) in enumerate(zip("uv", target, strict=True))]

        def solve(rows, query=target, contract=candidate):
            return joint_source_queries(query, rows, contract, "a", dict(before="s"))

        self.assertEqual(solve(inputs), ["u", "v"])
        self.assertEqual(solve(inputs[::-1]), ["u", "v"])
        self.assertFalse(solve(inputs, target[:1]*2))
        self.assertFalse(solve(inputs[:1]))
        self.assertFalse(solve(inputs+inputs))
        self.assertFalse(solve(inputs, contract=dict(candidate, bindings=[[1],[0]])))
        self.assertFalse(solve(inputs, contract=dict(candidate, expected={"u":3})))
        base, (o, q, _) = inputs
        for move in (dict(port=1), dict(model="z"), dict(query="u"), dict(value=9), dict(operand=[2])):
            self.assertFalse(solve([base, (dict(o, **move),q,True)]))
        for move in (dict(definition_version="p"), dict(before_ref="t"), dict(channel="u"), dict(action="b")):
            self.assertFalse(solve([base, (o,dict(q, **move),True)]))
        self.assertFalse(solve([base, (o,q,False)]))
