"""Falsify the independently reconstructed finite actions, readouts and quotient."""
from copy import deepcopy
import unittest

from scripts.v21_projection import (
    ProjectionAudit, continuation_review, partition, project_exploration, verify_continuation, verify_endpoints,
)
from scripts.v14_public_prefix import map_effect_question_lists


class NativeProjectionChecks(unittest.TestCase):
    def test_different_successors_are_counterexamples(self):
        stats, indices, bad = partition([(1, 2, 3), (1, 2, 4), (1, 2, 3), (2, 3, 1)])
        self.assertEqual(stats, dict(blocks=2, classes=3, common=2, conflicts=1))
        self.assertEqual(indices, [1, 2, 1, 4])
        self.assertEqual(bad, {1})
        rows = [[2, -2], [3, -2], [0, -1], [5, -2], [6, -2], [0, -1], [7, -1], [7, 0]]
        reviewed = continuation_review(rows)
        self.assertEqual(reviewed["classes"], 5)
        self.assertGreater(len(reviewed["native_partition"]), 1)
        self.assertEqual(reviewed["native_partition"][0]["members"], 8)

    def test_pinned_legal_actions_and_ordered_transitions(self):
        # Exactly one occupied goal among two roles, one free site.
        plan = dict(sites=[1, 2, 3], moves=[[3, 2, 1], [1, 3, 2]],
                    question=dict(start=[1, 3], targets=[1, 2]),
                    purpose=dict(holding=continuation_review([[0, 1], [2, 0]])))
        verify_continuation(plan)
        changed = deepcopy(plan)
        changed["purpose"]["holding"]["native_partition"][0]["classes"] = 1
        with self.assertRaises(ValueError):
            verify_continuation(changed)
        changed = deepcopy(plan)
        changed["moves"][1] = [1, 1, 2]
        with self.assertRaises(ValueError):
            verify_continuation(changed)

    def test_history_uses_only_the_public_prefix_and_does_not_cancel_control(self):
        audit = ProjectionAudit()
        origin = dict(state="NOT_FINISHED", levels_completed=0, win_levels=1, available_actions=[1, 2])
        k, action = (1, -1, -1), dict(id=1)
        slot = ("game", 0, 1, bytes([1]), (1, 2), k)
        ticket = dict(reads=["a", "b"])
        event = dict(before_ref="before")
        arb = dict(revisits=None, endpoint_projections=[], candidates=[])
        audit.verify(arb, ticket, event, origin, slot, 3)
        audit.observe(slot, origin, origin, 1, (b"a", b"b"), "a")
        audit.observe(slot, origin, origin, 2, (b"a", b"b"), "b")
        proof = dict(version=1, before="before", sources=["a", "b"], blocks=1, classes=1, common=1,
                     conflicts=0, representative=[1, 1], failed=[0, 0], resolved=[list(k)])
        arb["revisits"] = proof
        audit.verify(arb, ticket, event, origin, slot, 3)
        old = dict(action=action, question="q", control=False, source="relation", reason="test_concrete_effect")
        fresh = dict(old, action=dict(id=2), question="fresh")
        ready = {"q", "fresh"}
        self.assertEqual(project_exploration([old, fresh], {"q"}, ready, arb), ([fresh], ready))
        new = dict(arb, revisits=dict(proof, version=2, reproduced=[list(k)]))
        audit.verify(new, dict(ticket, version=55), event, origin, slot, 3)
        with self.assertRaises(ValueError):
            audit.verify(new, ticket, event, origin, slot, 3)
        with self.assertRaises(ValueError):
            audit.verify(arb, dict(ticket, version=55), event, origin, slot, 3)
        history = dict(ticket="t", window=2, continuation=False, changed_action=False, answer="unknown")

        def start(**updates):
            subject = [1, 2, 3, 4, dict(history=dict(history, **updates))]
            return dict(old, source="relation", reason="test_history_response", subject=subject)

        self.assertEqual(project_exploration([start(), fresh], {"q"}, ready, new), ([fresh], ready))
        self.assertEqual(project_exploration([start(), fresh], {"q"}, ready, arb), ([start(), fresh], {"q"}))
        self.assertEqual(project_exploration([start()], {"q"}, ready, new), ([start()], {"q"}))
        for keep in (dict(continuation=True), dict(changed_action=True), dict(controlled_requirement="hold"),
                     dict(answer="known"), dict(ticket=None), dict(window=1)):
            offers = [start(**keep), fresh]
            self.assertEqual(project_exploration(offers, {"q"}, ready, new), (offers, {"q"}))
        for keep in (dict(control=True), dict(endpoint_repetition=True), dict(source="repeat_confirmation")):
            offers = [dict(old, **keep), fresh]
            self.assertEqual(project_exploration(offers, {"q"}, ready, arb), (offers, {"q"}))
        with self.assertRaises(ValueError):
            audit.verify(arb, dict(reads=["b"]), event, origin, slot, 3)
        # Same endpoint, a different intermediate frame. No command is resolved.
        audit.observe(slot, origin, origin, 3, (b"x", b"b"), "c")
        with self.assertRaises(ValueError):
            audit.verify(arb, ticket, event, origin, slot, 3)
        proof.update(sources=["a", "b", "c"], classes=2, representative=[1, 1, 3],
                     failed=[1, 1, 1], conflicts=1, resolved=[])
        audit.verify(arb, dict(reads=proof["sources"]), event, origin, slot, 3)

    def test_endpoint_work_sharing_and_codec(self):
        k = [6, 7, 8]
        rows = []
        for i, version in enumerate(("v", "v", "w")):
            var = ["edge", i]
            port = dict(endpoint_variable=var, models=[dict(definition="k", version=version)])
            rows.append(dict(source="endpoint", reason="test_endpoint_transform", action=dict(id=6, x=7, y=8),
                             comparison_domain=dict(target=[var, ["k"]]),
                             subject=["test_endpoint_transform", k, ["k", "other"], [], port]))
        proof = dict(action=k, questions=3, blocks=1, classes=2, common=2, conflicts=1,
                     trials=2, measurements=0, original=6, indexed=2, visited=2)
        arb = dict(endpoint_projections=[proof], candidates=rows)
        verify_endpoints(arb)
        for field in ("blocks", "classes", "conflicts", "indexed", "visited"):
            bad = dict(arb, endpoint_projections=[dict(proof, **{field: 9})])
            with self.assertRaises(ValueError):
                verify_endpoints(bad)
        packed = map_effect_question_lists(dict(task_arbitration=arb), lambda v: "id" if v == ["k", "other"] else v)
        self.assertEqual(packed["task_arbitration"]["candidates"][2]["subject"][2], "id")
        restored = map_effect_question_lists(packed, lambda x: ["k", "other"] if x == "id" else x)
        self.assertEqual(restored["task_arbitration"], arb)
