import unittest

from scripts.v19_count_demand_audit import proof_key
from tests.bench.v14_numeric_process import digest
from tests.bench.v19_mixed_guard_contrast import (
    IDENTITIES, Identities, check_identity, compare_ports, controls, mixed_proof,
)


class MixedGuardRecovery(unittest.TestCase):
    def setUp(self):
        # Interleave two true guards with two unknowns. Each retains two semantics.
        first = dict(kind="component_color", offsets=[[0, 0]], color=2, position=[0, 0])
        self.branches = [[], [first], [dict(first, position=[1, 0])], [dict(first, position=[2, 0])]]
        self.cells = {(1, 0): (2, ((0, 0),))}
        self.rule, self.cell = "model", ["state", 5]
        self.ledger = dict(active=8, withdrawn=0, demand=dict(
            guards=4, channel="count-x", partition=dict(branches=2, postponed=4, restored=4)))
        self.claims = []
        for i, branch in enumerate(self.branches):
            for semantic in ("sufficient", "total"):
                q = dict(channel="count-x", predicate=digest(branch), expression=dict(code="0", ports=[], guard=[]),
                         semantics=semantic, guard="proven" if i % 2 == 0 else "unknown_truth",
                         holds=True if i % 2 == 0 else None, value=0, semantic_digest="scope",
                         operand=dict(instance="x", support=[], count=0), context="c")
                q["definition"], q["qualification"] = proof_key(
                    self.rule, q["channel"], branch, q["expression"], semantic, q, self.cell)
                self.claims.append(q)

    def proof(self, claims):
        return mixed_proof(self.ledger, self.branches, claims, self.rule, self.cell, self.cells)

    def test_complete_mixed_sequence(self):
        self.assertEqual(self.proof(self.claims), 4)
        del self.ledger["demand"]["partition"]
        self.assertEqual(self.proof(self.claims), 0)

    def test_equal_values_cannot_replace_order_or_missing_total(self):
        q = self.claims
        for changed in (q[:-1], q[2:] + q[:2], q[:4] + q[:2] + q[6:],
                        q[:6] + [q[7], q[6]], q[:7] + [dict(q[7], holds=True)],
                        q[:7] + [dict(q[7], qualification=q[6]["qualification"])],
                        q[:7] + [dict(q[7], expression=dict(code="1", ports=[], guard=[]))]):
            with self.assertRaises(ValueError):
                self.proof(changed)
        self.ledger["demand"]["partition"]["restored"] = 0
        with self.assertRaises(ValueError):
            self.proof(q)

    def test_keys_are_verified_even_after_resealing_identical_invalid_copies(self):
        q = dict(self.claims[0], definition_version="v", reads=["f"], before_ref="f",
                 action={"id": 1}, window="final", phase=-1, port=1,
                 definition_reads=[], relation_reads=[], numeric_scope=digest(["v", 1, "count-x"]))
        q["query_ref"] = digest(dict(action=q["action"], before_ref="f", binding=q["operand"],
                                     context="c", definition_version="v",
                                     obligation=dict(definition=q["definition"], port=1), phase=-1, window="final"))

        def verify(x, cell):
            verdict = dict(x, event="g", status="refuted")
            unit = dict(guard=x["predicate"], semantics=x["semantics"], role=x["operand"],
                        pre_action_references=x["reads"], expected=x["value"], asserted=x["holds"],
                        verdict="refuted", **{k: x[k] for k in
                        ("definition", "query_ref", "definition_version", "channel", "context")})
            check_identity(x, dict(x, operand_digest=digest(x["operand"])), cell, verdict,
                           unit, dict(event_id="g", before_ref="f", action=x["action"]))

        verify(q, self.cell)
        for field in ("definition", "qualification", "semantic_digest", "query_ref", "numeric_scope"):
            with self.assertRaises(ValueError):
                verify(dict(q, **{field: "replaced"}), self.cell)
        with self.assertRaises(ValueError):
            verify(q, ["state", 0])

    def test_port_sequence_and_bijection(self):
        a = (b"a", tuple("a-" + k for k in IDENTITIES))
        b = (b"b", tuple("b-" + k for k in IDENTITIES))
        left = {"one": [a, b], "two": [b]}
        right = dict(reversed(left.items()))
        aligned = compare_ports(left, right, Identities(), strict_order=False)
        self.assertEqual((aligned["count_rows"], aligned["moved_port_positions"]), (3, 2))
        with self.assertRaises(ValueError):
            compare_ports(left, right, Identities(), strict_order=True)
        for seq in ([a], [b, a], [a, (b"b", a[1])]):
            with self.assertRaises(ValueError):
                compare_ports(left, dict(right, one=seq), Identities(), strict_order=False)
        mapping = Identities()
        mapping.pair("definition", "a", "b")
        with self.assertRaises(ValueError):
            mapping.pair("definition", "a", "c")
        with self.assertRaises(ValueError):
            mapping.pair("definition", "d", "b")

    def test_missing_control_receipt_or_changed_action(self):
        action = dict(id=6, x=3, y=2)
        event = dict(action=action)
        choice = dict(source="base", reason="uncovered", control=False, action=action)
        decision = dict(task_arbitration=dict(choice=choice), adopted_proofs=[], question_contracts=[])
        check = dict(coverage=dict(qualification="unresolved"), control_qualifications=[])
        self.assertEqual(controls(decision, check, {}, event, {}, "g")["receipts"], [])
        with self.assertRaises(ValueError):
            controls(decision, check, {}, dict(action=dict(action, x=4)), {}, "g")
        decision["question_contracts"].append(dict(question="q", control_use={}))
        with self.assertRaises(ValueError):
            controls(decision, check, {}, event, {}, "g")
