"""Finite policy certificates only. No public environment or receipt fixtures."""

from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_policy_conflict, minimal_distinction_cover
from tests.bench.check_real_public import projection_guarantees


class CommonPolicyTest(unittest.TestCase):
    def setUp(self):
        commands = {1: [1], 2: [1], 3: [2], 4: [3], 5: []}
        self.proof = dict(
            states=list(commands), max_work=None, goal=[5], belief=[1, 2], versions={},
            enabled=[dict(state=i, actions=[[a] for a in actions]) for i, actions in commands.items()],
            observations=[dict(state=i, labels=[label]) for i, label in enumerate("aabbc", 1)],
            transitions=[dict(state=i, action=[a], successors=[j], domain="proven", complete=True,
                              failed=False, reads=[]) for i, a, j in ((1, 1, 3), (2, 1, 4), (3, 2, 5), (4, 3, 5))])
        deletion = [dict(state=i, other=[3-i], action=[1], rank=2) for i in (1, 2)]
        self.query = dict(proof=self.proof, columns=[[True, False]], conflict=dict(
            status="conflict", core=[1, 2], deletion=deletion, cover=minimal_distinction_cover([[1]], [[1, 2]])))

    def test_same_visible_output_needs_a_distinction(self):
        checked_policy_conflict(self.query)
        broken = deepcopy(self.query)
        broken["conflict"]["deletion"][1]["rank"] = 1
        with self.assertRaises(ValueError):
            checked_policy_conflict(broken)

    def test_distinct_observations_allow_common_control(self):
        self.proof["observations"][3]["labels"] = ["different"]
        _, ranks, missing, interrupted = projection_guarantees(self.proof)
        self.assertEqual(ranks[frozenset([1, 2])], 2)
        self.assertFalse(missing or interrupted)
        with self.assertRaises(ValueError):
            checked_policy_conflict(self.query)

    def test_unfinished_search_is_not_a_conflict(self):
        self.proof["transitions"][1]["complete"] = False
        with self.assertRaises(ValueError):
            checked_policy_conflict(self.query)

    def test_revisited_belief_does_not_replay_the_first_command(self):
        from scripts.v14_control_qualification import checked_public_branches, policy_suffix
        from scripts.v14_public_validation import semantic_digest

        visible = dict(frame="symbol", shape=[1, 1], actions=[1, 2])
        label = semantic_digest(visible)
        first, second = [1, -1, -1], [2, -1, -1]
        steps = [dict(before=1, after=1, belief=[1], next_belief=[1], action=first, label=label,
                      rank=2, next_command=second, successor=dict(visible, level=0, next_action=dict(id=2), prepares=False)),
                 dict(before=1, after=2, belief=[1], next_belief=[2], action=second, label=label,
                      rank=1, next_command=None, successor=dict(visible, level=0, next_action=dict(id=1), prepares=True))]
        checked_public_branches(steps, dict(id=1), 0, 2)
        self.assertEqual(policy_suffix(steps, [1], second), steps[1:])
        steps[1]["label"] = "hidden"
        with self.assertRaises(ValueError):
            checked_public_branches(steps, dict(id=1), 0, 2)
