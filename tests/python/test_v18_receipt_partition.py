"""Finite output classes and frozen comparison cutoffs."""

from itertools import permutations
import unittest

from scripts.v14_control_qualification import confirmed_goal_branch
from scripts.v14_public_validation import receipt_partition, receipt_partition_key, semantic_digest
from tests.bench.check_real_public import checked_projected_inputs, projection_guarantees


class ReceiptPartitionTest(unittest.TestCase):
    def test_joint_bindings_do_not_collapse_by_rule_or_visible_class(self):
        # Finite transition relation. Different labels may share a rule
        # and different rules may have the same label and value.
        action = (1, -1, -1)
        enabled = {1: {action}, 2: set(), 3: set(), 4: set()}
        views = [dict(id=i, frame=str(i), shape=[1], actions=[1, 2]) for i in enabled]
        menus = {v["id"]: [semantic_digest({k: v[k] for k in ("frame", "shape", "actions")})] for v in views}
        edges = [dict(rule=r, expected=dict(value=v), target=t)
                 for r, v, t in (("a", 1, 2), ("a", 1, 3), ("b", 1, 3), ("a", 2, 4))]
        row = dict(state=1, action=action, unresolved=[], refuted=[], edges=edges,
                   candidates=[dict(rule=r, mechanism=r, expected=dict(value=v))
                               for r, v in (("a", 1), ("b", 1), ("a", 2))])
        proof = dict(versions=dict(a="a", b="b"), projected_inputs=dict(views=views, frontier=[], bindings=[row]))
        transitions = {(1, action): dict(complete=True, successors=[2, 3, 4])}
        for order in permutations(edges):
            row["edges"] = order
            checked_projected_inputs(proof, enabled, menus, transitions, {1})
        row["edges"] = [e for e in edges if e["rule"] != "b"]
        with self.assertRaises(ValueError):
            checked_projected_inputs(proof, enabled, menus, transitions, {1})
        row["edges"] = [*edges[:-1], dict(edges[-1], expected=dict(value=1))]
        with self.assertRaises(ValueError):
            checked_projected_inputs(proof, enabled, menus, transitions, {1})

    def test_continuation_depends_on_the_observation(self):
        def edge(rule, output, menu, command):
            visible = dict(frame=output, shape=[1], actions=[menu], level=0)
            return dict(rank=2, rule=rule, successor=dict(visible, next_action=command),
                        next_belief=[menu], next_command=command)

        first, second = edge("a", 1, 2, 2), edge("a", 1, 3, 3)
        rows = [first, second, edge("b", 1, 3, 3), edge("a", 2, 4, 4)]
        for order in permutations(rows):
            self.assertEqual(confirmed_goal_branch(order, 2, first["successor"])["next_command"], 2)
            self.assertEqual(confirmed_goal_branch(order, 2, second["successor"])["next_command"], 3)
        with self.assertRaises(ValueError):
            confirmed_goal_branch([*rows, edge("c", 1, 3, 4)], 2, second["successor"])
        with self.assertRaises(ValueError):
            confirmed_goal_branch(rows, 2, dict(first["successor"], actions=[5]))

    def test_rank_counts_worst_visible_continuation(self):
        # Duplicate support for one alternative cannot outvote the longer path.
        enabled = {1: [1], 2: [1], 3: [], 4: [2], 5: [3], 6: []}
        relation = [(1, 1, [3, 4]), (2, 1, [3]), (4, 2, [5]), (5, 3, [6])]
        proof = dict(states=list(enabled), belief=[1, 2], goal=[3, 6], max_work=None, versions={},
                     enabled=[dict(state=i, actions=[[a] for a in actions]) for i, actions in enabled.items()],
                     observations=[dict(state=i, labels=[label]) for i, label in enumerate("aabcde", 1)],
                     transitions=[dict(state=i, action=[a], successors=children, reads=[], domain="proven",
                                       complete=True, failed=False) for i, a, children in relation])
        for roots in ([1], [1, 2], [2, 1]):
            successors, ranks, missing, interrupted = projection_guarantees(dict(proof, belief=roots))
            root = frozenset(roots)
            self.assertFalse(missing or interrupted)
            self.assertEqual(ranks[root], 3)
            self.assertEqual(set(successors(root, (1,))[0]), {"b", "c"})
        proof["transitions"][0]["complete"] = False
        _, ranks, missing, _ = projection_guarantees(proof)
        self.assertTrue(missing)
        self.assertNotIn(frozenset([1, 2]), ranks)

    def test_observable_classes(self):
        outputs = [dict(frame=f, shape=[1], actions=[a]) for f, a in ((4, 1), (4, 2), (4, 1), (5, 1))]
        for order in permutations(range(4)):
            rows = [(k, i, outputs[i]) for k, i in enumerate(order)]
            classes = receipt_partition(rows, 4)
            self.assertEqual(len(classes), 3)
            self.assertEqual([receipt_partition_key(g) for g in classes],
                             list(dict.fromkeys(receipt_partition_key(q) for _, _, q in rows)))
            self.assertEqual(next(g["sources"] for g in classes if len(g["sources"]) == 2),
                             [i for i in order if i in (0, 2)])
            self.assertEqual(receipt_partition([*rows, (4, 4, outputs[0])], 4), classes)
            for change in (dict(frame=6), dict(actions=[3]), dict(shape=[2])):
                with self.assertRaises(ValueError):
                    receipt_partition([*rows, (4, 4, dict(outputs[0], **change))], 4)


class PartitionSupportTest(unittest.TestCase):
    def test_declared_branch_keeps_all_partition_dependencies(self):
        from tests.bench.v14_policy_evidence import checked_comparison_partition

        def group(label, indices):
            return dict(frame=label, shape=[1,1], actions=[1], sources=[dict(before=i, event=i+1) for i in indices])

        partition = [group("x", [1, 3]), group("y", [5])]
        x, y = map(receipt_partition_key, partition)
        pairs = {(1,2):x, (3,4):x, (5,6):y}
        for predicted in ({x}, {y}, {x,y}):
            self.assertEqual(checked_comparison_partition(partition, pairs, predicted), predicted)
        for changed in (partition[:1], partition + partition, [group("x",[1,5]), group("y",[3])],
                        [group("x",[1,3]), group("y",[1,5])]):
            with self.assertRaises(ValueError):
                checked_comparison_partition(changed, pairs, {x})
        with self.assertRaises(ValueError):
            checked_comparison_partition(partition, pairs, {("z",(1,1),(1,))})

    def test_preparation_is_not_a_completed_distinction(self):
        from scripts.v14_public_validation import probe_settlement
        for result in ("confirmed", "refuted", "unread"):
            row = {"q": ("pending" if result == "unread" else "resolved", "experiment_preparation_" + result)}
            self.assertEqual(probe_settlement("preparation", row), dict(preparation=result, resolved=False))
            with self.assertRaises(ValueError):
                probe_settlement("intervention", row)
        for phase in ("direct", "prepared"):
            for observed in (False, True):
                row = {"q": ("resolved" if observed else "pending",
                             phase + "_distinction_" + ("observed" if observed else "unread"))}
                self.assertEqual(probe_settlement("intervention", row), dict(resolved=observed))
                with self.assertRaises(ValueError):
                    probe_settlement("preparation", row)
