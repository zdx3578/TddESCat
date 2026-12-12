"""Finite predicates sharing one domain, without transport or game data."""
from itertools import permutations
import unittest

from scripts.v18_guard_attribution import group_verdict, guard_attributions


class AttributionTests(unittest.TestCase):
    def test_no_mixed_conclusions_in_any_order(self):
        yes = dict(actual=1, status="supported", eligible=True)
        no = dict(yes, status="refuted")
        self.assertEqual(group_verdict([]), "unresolved")
        self.assertEqual(group_verdict([yes, yes]), "supported")
        self.assertEqual(group_verdict([no, no]), "refuted")
        for other in (yes, dict(no, actual=2), dict(no, actual=None), dict(no, eligible=False), dict(no, status="unknown")):
            for rows in permutations([no, other, no]):
                self.assertEqual(group_verdict(rows), "unresolved")

    def test_attribution_does_not_cross_roles_or_read_scopes(self):
        origin = dict(scope="integers", ordering_reads=["bounds"])
        read = dict(port=1, truth="proven", methods=["parity"], method_origin=origin,
                    certificate="odd", definition="odd")
        q = dict(semantics="sufficient", port=1, definition_version="count", channel="total",
                 predicate="positive", operand=[2], guard="proven", relation_reads=[read],
                 holds=True, value=2, reads=["domain"], query_ref="two")
        rival = dict(q, value=3, query_ref="three")
        result = dict(actual=2, independent=True, observable=True, status="supported", joint_status="established")
        def assess(right, second, partition=None):
            table = dict(two=result, three=second)
            rows = guard_attributions([q, right], table, partition or {}, "target")
            return [r["verdict"] for r in rows.values()]
        no = dict(result, status="refuted")
        self.assertEqual(assess(rival, no), ["unresolved"] * 2)
        self.assertEqual(assess(dict(rival, operand=[4]), no), ["supported", "refuted"])
        self.assertEqual(assess(dict(rival, guard="disproven"), no), ["supported"])
        self.assertEqual(assess(dict(rival, guard="unknown_truth"), no), ["unresolved"] * 2)
        for change in (dict(observable=False), dict(independent=False), dict(joint_status="unresolved")):
            self.assertEqual(assess(dict(rival, value=2), dict(result, **change)), ["unresolved"] * 2)
        for source in ("domain", "bounds"):
            self.assertEqual(assess(dict(rival, operand=[4]), no, {"target": 1, source: 1}), ["unresolved"] * 2)
