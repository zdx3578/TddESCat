"""Finite policy graphs. No game, dispatch or receipt fixtures."""

from copy import deepcopy
import unittest

from scripts.v14_control_qualification import checked_joint_goal_trace, checked_joint_policy_edges, checked_public_branches
from scripts.v14_public_validation import semantic_digest
from tests.bench.check_real_public import projection_guarantees


class JointTraceTests(unittest.TestCase):
    def test_explicit_goals_and_confirmed_suffixes_do_not_need_new_graphs(self):
        for goal in (None, "explicit", {}, dict(preparation=None), dict(preparation=dict(kind="role_output"))):
            checked_joint_goal_trace(dict(policy=dict(goal=goal, goal_plan={})), None)
        goal = dict(preparation=dict(kind="joint_effect_values"))
        checked_joint_goal_trace(dict(policy=dict(goal=goal, goal_plan=dict(previous="parent"))), None)
        checked_joint_goal_trace(dict(program=dict(goal=goal)), None)

    def setUp(self):
        # A shared observation from 2 and 10 requires the same next command.
        # The two distinct rules in 2 also lead to one and the same target.
        first, second = [2, -1, -1], [1, -1, -1]
        goal = dict(goal_action=dict(id=3))
        labels = {1: "a", 2: "b", 10: "b", 3: "c"}
        views = {s: dict(frame=v, shape=[1, 1], actions=[1, 2, 3]) for s, v in labels.items()}
        versions = {"h": "h1", "k": "k1", "public-history-state-2": "past"}
        bindings, transitions, self.steps = [], [], []
        for state, action, edges in ((1, first, [(2, "h"), (10, "k")]),
                                     (2, second, [(3, "h"), (3, "k")]), (10, second, [(3, "k")])):
            final = state != 1
            relation = dict(state=state, action=action, candidates=[], edges=[], receipts=[],
                            unresolved=[], refuted=[])
            for target, rule in edges:
                joint = dict(sources=[], eligible=final, terminal=final, witness=None)
                relation["candidates"].append(dict(rule=rule, expected={"f": state}, mechanism=versions[rule]))
                relation["receipts"].append(dict(rule=rule, reads=[]))
                relation["edges"].append(dict(rule=rule, expected={"f": state}, target=target, joint_goal=joint))
                successor = dict(views[target], level=0, history_version="past" if target == 2 else None,
                                 next_action=dict(id=3 if final else 1), prepares=final)
                self.steps.append(dict(before=state, after=target, action=action, rule=rule, expected={"f": state},
                                       support_reads=[], joint_goal=deepcopy(joint), successor=successor,
                                       belief=[2, 10] if final else [1], label=semantic_digest(views[target]),
                                       next_belief=[3] if final else [2, 10], next_command=None if final else second,
                                       rank=1 if final else 2))
            bindings.append(relation)
            transitions.append(dict(state=state, action=action, successors=sorted({e[0] for e in edges}),
                                    complete=True, failed=False, domain="proven", reads=[]))
        inputs = dict(views=[dict(id=s, **v) for s, v in views.items()], bindings=bindings, frontier=[], joint_goal=goal)
        self.proof = dict(states=list(views), belief=[1], goal=[3], max_work=None, versions=versions,
                          observations=[dict(state=s, labels=[semantic_digest(v)]) for s, v in views.items()],
                          enabled=[dict(state=s, actions=[] if s == 3 else [first if s == 1 else second]) for s in views],
                          transitions=transitions, projected_inputs=inputs)
        self.successors = projection_guarantees(self.proof)[0]

    def test_nonroot_bindings_must_match_even_when_the_visible_graph_is_unchanged(self):
        checked_public_branches(self.steps, dict(id=3), 0, 2)
        checked_joint_policy_edges(self.steps, self.proof, self.successors)
        for replacement in (dict(rule="k"), dict(expected={"f": 10}), dict(support_reads=["extra"]),
                            dict(joint_goal=None), dict(control_proofs=[dict(definition_version="k1")])):
            changed = deepcopy(self.steps)
            changed[2].update(replacement)
            checked_public_branches(changed, dict(id=3), 0, 2)
            with self.assertRaises(ValueError):
                checked_joint_policy_edges(changed, self.proof, self.successors)
        for changed in (self.steps[:2] + self.steps[3:], self.steps + self.steps[-1:]):
            checked_public_branches(changed, dict(id=3), 0, 2)
            with self.assertRaisesRegex(ValueError, "binding"):
                checked_joint_policy_edges(changed, self.proof, self.successors)

    def test_terminal_action_and_history_follow_the_graph(self):
        for i, replacement in ((0, dict(history_version=None)), (2, dict(prepares=False)),
                               (3, dict(next_action=dict(id=1))), (4, dict(frame="b"))):
            changed = deepcopy(self.steps)
            changed[i]["successor"].update(replacement)
            with self.assertRaises(ValueError):
                checked_joint_policy_edges(changed, self.proof, self.successors)

    def test_self_consistent_early_stop_is_not_a_goal(self):
        shortened = deepcopy(self.steps[:2])
        for step in shortened:
            step.update(rank=1, next_command=None)
            step["successor"].update(next_action=dict(id=3), prepares=True)
        checked_public_branches(shortened, dict(id=3), 0, 1)
        with self.assertRaisesRegex(ValueError, "terminal"):
            checked_joint_policy_edges(shortened, self.proof, self.successors)
