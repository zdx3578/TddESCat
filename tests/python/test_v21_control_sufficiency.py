"""Finite control checks independent of the external history corpus."""
from copy import deepcopy
from pathlib import Path
import unittest

from tests.bench.v21_control_prefixes import cases
from tests.bench.v21_control_sufficiency import bindings, continuations, projections


class ControlSufficiencyChecks(unittest.TestCase):
    def test_overlap_and_incomplete_plans(self):
        for starts in ([], [[2, 1, 2]], [[1, 2, 2], [2, 1, 1]], [[1, 0, 0]]):
            with self.assertRaises(ValueError):
                list(cases(Path("unused"), starts))

    def test_pullback_requires_matching_concrete_action(self):
        rows = [dict(game="g", ctrl=dict(before=str(i), issued=[6, i, 0]),
                     event=dict(before_ref=str(i), action=dict(id=6, x=i, y=0))) for i in [2, 0, 1]]
        result = bindings(rows)
        self.assertEqual(result, {((3, 1, 2), (1, 2, 3), (2, 3, 1)): 1})
        rows[1]["event"]["action"]["y"] += 1
        with self.assertRaises(ValueError):
            bindings(rows)

    def test_hold_requires_changed_values_and_legal_command(self):
        plan = dict(question=dict(targets=[1]), moves=[[1, 2, 3], [1, 3, 2], [1, 3, 2], [2, 3, 1]],
                    bindings=[[1, -1, -1], [6, 1, 2], [6, 1, 3], [2, -1, -1]],
                    steps=[dict(values=[1, 2, 3])], trace=[[1], [2]], extent=[3, 2], path=[1, 4])
        after = {"available_actions": [1, 6]}
        self.assertEqual(continuations(plan, 1, after, [1], True), (None, [[6, 1, 2]]))
        plan["steps"][0]["values"][1] = 3
        self.assertEqual(continuations(plan, 1, after, [1], True), (None, []))
        plan["question"]["targets"] = [2]
        self.assertEqual(continuations(plan, 1, after, [1], False), (False, None))
        after["available_actions"].append(2)
        self.assertEqual(continuations(plan, 1, after, [1], False), (True, None))
        plan["moves"][3] = [2, 2, 1]
        with self.assertRaises(ValueError):
            continuations(plan, 1, after, [1], False)

    def test_successors_and_scope_are_independent_of_command_numbers(self):
        s = dict(game="g", origin=1, role="x", key=[1, -1, -1], step=1, refs=True, intact=True,
                 projected=True, reached=True, ok=True, advanced=False, missed=0, progress=[0, 0],
                 next=None, hold=[[6, 1, 2]])
        plan = dict(path=[1], moves=[[1, 3, 2]], trace=[[1]])
        plans = {("g", 1): plan, ("g", 2): deepcopy(plan)}
        other = dict(s, origin=2, hold=[[2, -1, -1]])
        items = [(row, (3, 1, 1), (1,)) for row in [s, other]]
        posterior, prior = projections(items, plans)
        self.assertEqual(prior[2]["multiple_plans"], 1)
        self.assertTrue(all(p["classes"] == 1 for p in posterior + prior))
        other["hold"] = []
        posterior, prior = projections(items, plans)
        self.assertTrue(all(p["failed"] == [1, 1] for p in prior + posterior))
        plans[("g", 2)]["trace"] = [[2]]
        last = projections(items, plans)[1][-1]
        self.assertEqual((last["blocks"], last["classes"], last["multiple_plans"]), (2, 2, 0))
