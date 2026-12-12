"""Whole-core failure with two nonpreferred commands and one shared answer."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_policy_conflict, minimal_distinction_cover


class FutureTests(unittest.TestCase):
    def setUp(self):
        menu = [[1, 4, 6], [2, 4, 6], [8], [9], []]
        edges = [(1, 1, 5), (2, 2, 5), (1, 4, 3), (2, 4, 4),
                 (1, 6, 3), (2, 6, 4), (3, 8, 5), (4, 9, 5)]
        proof = dict(states=list(range(1, 6)), max_work=None, goal=[5], belief=[1, 2], versions={},
                     enabled=[dict(state=i, actions=[[a] for a in actions]) for i, actions in enumerate(menu, 1)],
                     observations=[dict(state=i, labels=[(i+1)//2]) for i in range(1, 6)],
                     transitions=[dict(state=i, action=[a], successors=[j], reads=[], complete=True,
                                       failed=False, domain="proven") for i, a, j in edges])
        conflict = dict(status="conflict", core=[1, 2], cover=minimal_distinction_cover([[]], [[1, 2]]),
                        deletion=[dict(state=i, other=[3-i], action=[3-i], rank=1) for i in (1, 2)])
        starts = [dict(action=[a], answer=2, successors=[3, 4],
                       deletion=[dict(state=i, answer=2, successors=[5-i], rank=1) for i in (1, 2)]) for a in (4, 6)]
        self.case = dict(proof=proof, conflict=conflict, columns=[], future=starts)

    def test_forced_nonminimal_commands(self):
        checked_policy_conflict(self.case)
        for prop in (dict(rank=0), dict(rank=True), dict(successors=[3, 4]), dict(answer=4)):
            bad = deepcopy(self.case)
            bad["future"][1]["deletion"][0].update(prop)
            with self.subTest(prop), self.assertRaises(ValueError):
                checked_policy_conflict(bad)
        for subset in ([], self.case["future"][:1], self.case["future"][::-1]):
            with self.assertRaises(ValueError):
                checked_policy_conflict(dict(self.case, future=subset))

    def test_cannot_count_open_or_already_solvable_core(self):
        for key in ("unresolved", "visible", "unfinished"):
            case = deepcopy(self.case)
            if key == "unresolved":
                case["proof"]["transitions"][2]["complete"] = False
            elif key == "visible":
                case["proof"]["observations"][3]["labels"] = [4]
            else:
                case["proof"]["max_work"] = 1
            with self.subTest(key), self.assertRaises(ValueError):
                checked_policy_conflict(case)
