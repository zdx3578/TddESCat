from copy import deepcopy
import unittest

from tests.bench.v14_numeric_process import digest
from tests.bench.v19_refutation_projection import (
    changed_pairs, correspondence, count_expression, validate_reading,
)


class RefutationProjectionTests(unittest.TestCase):
    def setUp(self):
        self.q = dict(definition="rule", definition_version="version", qualification="test", semantic_digest="hash",
                      channel="count-operand", context="context", query_ref="query", phase=-1, window="final",
                      predicate="guard", port=1, relation_reads=[], definition_reads=[], source_slice=None,
                      reads=["first", "second"], operand={"count": 1},
                      expression=dict(code="3", ports=[], guard=[["role-members", 1]]),
                      guard="proven", holds=True, semantics="sufficient", value=1)
        self.q["numeric_scope"] = digest(["version", 1, "count-operand"])
        self.verdict = dict(self.q, actual=0, raw_value=0, raw_effect=False, observable=True,
                            agreement="refuted", status="refuted")
        self.indices = {"first": 0, "second": 1}
        self.scope = dict(family="count", unit="discrete-component", language={})
        self.state = dict(features={"value": 1, "role-members": 1}, slots={})

    def row(self, **kw):
        return ("same", "refuted"), dict(self.q, **kw), self.verdict, self.scope

    def test_many_to_one_preserves_counterexample_but_not_identity(self):
        before = {code: self.row(expression=dict(self.q["expression"], code=code)) for code in ("3", "7", "8")}
        representative = self.row(expression=count_expression(self.q["expression"]), definition="new",
                                  qualification="different")
        self.assertEqual(changed_pairs(before, {"0": representative}, self.indices, self.indices),
                         [("3", "0"), ("7", "0"), ("8", "0")])
        for after in ({}, {"0": representative, "another": representative},
                      {"0": representative, "unmatched": self.row(predicate="other")}):
            with self.assertRaises(ValueError):
                changed_pairs(before, after, self.indices, self.indices)

    def test_equal_numeric_answer_cannot_hide_read_or_qualification_changes(self):
        original = correspondence(self.row(), self.indices)
        for change in (dict(predicate="x"), dict(relation_reads=["r"]), dict(definition_reads=["d"]),
                       dict(source_slice="y"), dict(reads=["first"]), dict(reads=["second", "first"])):
            self.assertNotEqual(original, correspondence(self.row(**change), self.indices))
        for change in (dict(port=2), dict(reads=["first", "first"])):
            with self.assertRaises(ValueError):
                correspondence(self.row(**change), self.indices)
        with self.assertRaises(ValueError):
            validate_reading(self.q, dict(self.verdict, qualification="other"), 1, self.state, 0)

    def test_role_evidence_and_joint_guards_remain_distinct(self):
        role = "definition-role/a/b"
        expr = dict(code="3", ports=[role], guard=[])
        self.assertEqual(count_expression(expr), expr)
        self.scope["language"][role] = dict(template=[[0, 0, 1]], observed_at="first", reads=["first"])
        row = self.row(expression=expr)
        original = correspondence(row, self.indices)
        for field, value in (("observed_at", "second"), ("reads", ["second"]), ("template", [[0, 0, 3]])):
            other = deepcopy(row)
            other[-1]["language"][role][field] = value
            self.assertNotEqual(original, correspondence(other, self.indices))
        guard = [["role-members", 1], ["command", 2]]
        self.assertEqual(count_expression(dict(expr, ports=[], guard=guard))["guard"], guard)

    def test_unreadable_or_mislabeled_refutation_is_not_a_witness(self):
        validate_reading(self.q, self.verdict, 1, self.state, 0)
        for bad in (dict(raw_value=False), dict(raw_effect=True), dict(actual=1), dict(observable=0),
                    dict(agreement="supported"), dict(status="unknown")):
            with self.assertRaises(ValueError):
                validate_reading(self.q, dict(self.verdict, **bad), 1, self.state, 0)
        for bad in (None, 0, True):
            with self.assertRaises(ValueError):
                validate_reading(self.q, self.verdict, bad, self.state, 0)
        with self.assertRaises(ValueError):
            validate_reading(self.q, self.verdict, 1, dict(self.state, features={"role-members": 0, "value": 1}), 0)
        with self.assertRaises(ValueError):
            validate_reading(dict(self.q, value=0), self.verdict, 1, self.state, 0)

    def test_disproven_total_predicts_nonoccurrence(self):
        q = dict(self.q, guard="disproven", holds=False, semantics="total", operand={"count": 0}, value=0,
                 expression=dict(code="13", ports=[], guard=[["value", 0]]))
        verdict = dict(self.verdict, raw_effect=True)
        state = dict(features={"value": 0, "role-members": 0}, slots={})
        validate_reading(q, verdict, 0, state, 0)
        for change in (dict(semantics="sufficient"), dict(holds=True), dict(guard="proven")):
            with self.assertRaises(ValueError):
                validate_reading(dict(q, **change), verdict, 0, state, 0)
