import copy
import unittest
from types import SimpleNamespace

from scripts.v21_cardinality_gates import audit_refusals, failed_source, gate_version, verify_question
from tests.bench.v21_join_replay import digest


def stamped(row, **edits):
    data = {k: v for k, v in row.items() if k != "seal"}
    data.update(edits)
    return dict(data, seal=digest(data))


class Refusals(unittest.TestCase):
    def setUp(self):
        self.audit = SimpleNamespace(gates=1, history=[])
        self.event = dict(sequence=4, before_ref="a", event_id="b", completion="confirmed")
        self.sources = {"a": (None, 3)}
        self.first = stamped(dict(window="review", order=4, reason="ungrouped", ref="a",
                                  gate=[["a", "b"]], operands=[["a", "b"]] * 2,
                                  reader="distinct_count", indices=[2, 1], d=4, pigment=3, k=2, n=1, bindings=None))
        self.empty = dict(cardinality=dict(gate_version=1, refusals=[]), counters={})
        self.full = dict(cardinality=dict(gate_version=1, refusals=[self.first]),
                         counters=dict(profile_rejected_gates=2, profile_gate_ungrouped=2,
                                       profile_blocked=3, profile_split=3, profile_batches=4))

    def run_check(self, full, early=None):
        return audit_refusals(self.audit, self.event, self.empty if early is None else early, full, self.sources)

    def test_protocol(self):
        self.assertEqual(gate_version({}), 0)
        for session in (dict(cardinality_gate_version=True), dict(cardinality_gate_version=1),
                        dict(frozen=True, cardinality_gate_version=1, cardinality_request_version=1)):
            with self.assertRaises(ValueError):
                gate_version(session)

    def test_only_one_refusal_per_window(self):
        result, = self.run_check(self.full)
        self.assertEqual((result["origin"], result["scalar"], result["batches"]),
                         ("verified", "unmaterialized", 2))
        changed = copy.deepcopy(self.full)
        changed["cardinality"]["refusals"].append(self.first)
        with self.assertRaises(ValueError):
            self.run_check(changed)
        early = copy.deepcopy(self.full)
        early["cardinality"]["refusals"] = [stamped(self.first, window="dispatch")]
        with self.assertRaises(ValueError):
            self.run_check(self.full, early)
        self.assertEqual(self.run_check(early, early)[0]["window"], "dispatch")
        self.audit.gates = 0
        with self.assertRaises(ValueError):
            self.run_check(self.full)

    def test_resealed_changes(self):
        for changes in (dict(window="dispatch"), dict(order=3), dict(order=True),
                        dict(ref="b", reason="unseen"), dict(ref="b"), dict(d=True), dict(k=1), dict(indices=[1, 1]),
                        dict(gate=[["b", "a"]]), dict(operands=[["a", "b"]]), dict(reader="other")):
            changed = copy.deepcopy(self.full)
            changed["cardinality"]["refusals"] = [stamped(self.first, **changes)]
            if changes.get("reason") == "unseen":
                changed["counters"].pop("profile_gate_ungrouped")
                changed["counters"]["profile_gate_unseen"] = 2
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.run_check(changed)
        for charges in (dict(profile_rejected_gates=1), dict(profile_gate_unrelated=2),
                        dict(profile_gate_ungrouped=True), dict(profile_gate_ungrouped=0)):
            changed = copy.deepcopy(self.full)
            changed["counters"].update(charges)
            with self.assertRaises(ValueError):
                self.run_check(changed)

    def test_missing_source_changes_the_reason(self):
        self.sources["a"] = ("g", 3)
        with self.assertRaises(ValueError):
            self.run_check(self.full)
        self.assertEqual(failed_source([("a", "b")], self.sources, 4, []), ("unseen", "b"))
        self.sources["b"] = ("h", 4)
        self.assertEqual(failed_source([("a", "b")], self.sources, 4, []), ("nonpast", "b"))
        self.assertIsNone(failed_source([("a", "b")], self.sources, 5, []))
        prior = [dict(sample=dict(order=3, roots=[]))]
        self.assertEqual(failed_source([("a", "b")], self.sources, 5, prior), ("prior", "a"))
        prior = [dict(sample=dict(order=2, roots=[dict(group="h")]))]
        self.assertEqual(failed_source([("a", "b")], self.sources, 5, prior), ("overlap", "b"))

    def test_exact_count_is_rebuilt_for_both_roles(self):
        bindings = [dict(scope=["visible-frame", "a"], d=4, pigment=3, who=v) for v in ("x", "y")]
        for v, binding in enumerate(bindings):
            binding["scope"].append(v)

        def support(scope, d, pigment):
            return dict(operand=bindings[scope[2]], rows=dict(proofs=[{}] * (2 - scope[2])))

        self.audit.frames = SimpleNamespace(support=support)
        row = stamped(self.first, bindings=bindings)
        self.assertEqual(verify_question(self.audit, row), "verified")
        for edit in (dict(k=3), dict(bindings=bindings[::-1]), dict(bindings=bindings[:1])):
            with self.assertRaises(ValueError):
                verify_question(self.audit, stamped(row, **edit))


if __name__ == "__main__":
    unittest.main()
