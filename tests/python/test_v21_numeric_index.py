"""Geometry and evidence indexes must not change an independent public audit."""
from copy import deepcopy
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from scripts import v14_public_validation as audit
from scripts.v18_numeric_cover import role_supported, source_evidence_reader
from tests.bench import v14_numeric_process as numeric


class NumericIndex(TestCase):
    def test_every_two_by_three_binary_frame(self):
        templates = {(), ((0, 0, 0),), ((0, 0, 1), (1, 0, 1))}
        scenes = []
        for cells in product(range(2), repeat=6):
            groups = numeric.components([cells[:3], cells[3:]])
            scenes.append(groups)
            templates.update(numeric.shape(c, g) for c, g in groups)
        for groups in scenes:
            index = numeric.ComponentIndex(groups)
            for template in templates:
                expected = [g for c, g in groups if numeric.shape(c, g) == template]
                for choice in (groups, index, index):
                    self.assertEqual(expected, list(numeric.matching_components(template, choice)))

    def test_query_only_the_bound_color_and_size(self):
        groups = numeric.components([[5, 0, 5], [3, 3, 3]])
        index = numeric.ComponentIndex(groups)
        target = ((0, 0, 5),)
        with patch.object(numeric, "shape", wraps=numeric.shape) as shape:
            self.assertEqual(2, len(index.matching(target)))
            self.assertEqual(2, shape.call_count)
            self.assertEqual(2, len(index.matching(target)))
            self.assertFalse(index.matching(((0, 0, 3),)))
            self.assertEqual(2, shape.call_count)
            cell = [[2, 0, 5]]
            effect = dict(family="count", context=dict(before_members=[cell]))
            self.assertTrue(role_supported(effect, target, index))
            cell[0][0] = 1
            self.assertFalse(role_supported(effect, target, index))
            self.assertEqual(2, shape.call_count)

    def test_evidence_expires_and_never_crosses_audits(self):
        seen = []

        def read(ref):
            seen.append(ref)
            return dict(evidence=len(seen), other="not part of the cache")

        first = source_evidence_reader(read, maxsize=2)
        self.assertEqual([1, 2, 1, 3, 4], [first(k) for k in "abacb"])
        self.assertEqual(5, source_evidence_reader(read, maxsize=2)("a"))

    def test_revision_edges_are_checked_even_after_reuse(self):
        old, new = dict(x=1), dict(x=2)
        change = dict(parent_meaning=old, replacement_meaning=new, parent_semantics=audit.semantic_digest(old),
                      replacement_semantics=audit.semantic_digest(new), event_ref="x", domain_continuous=True,
                      withdrawn="parent", replacement="next", refuted_queries=["q", "r"])
        ports = [dict(version="parent", semantics=change["parent_semantics"], port=i, adopted=True, ref=q,
                      status="refuted", support=[], template=[]) for i, q in enumerate(("q", "r"), 1)]
        event = dict(event="x", action=1, verified_ports=ports, revisions=[change])
        with patch.object(audit, "semantic_digest", wraps=audit.semantic_digest) as digest:
            result = audit.revision_witnesses([event])
            self.assertEqual(2, len(result[2]))
            self.assertEqual(1, sum(c.args[0] is old for c in digest.call_args_list))
            self.assertEqual(1, sum(c.args[0] is new for c in digest.call_args_list))
        ports[1]["version"] = "substituted"
        with self.assertRaisesRegex(ValueError, "lineage"):
            audit.revision_witnesses([event])
        ports[1]["version"] = "parent"
        change["refuted_queries"] = ["q"]
        copy = deepcopy(change)
        copy.update(refuted_queries=["r"], replacement_meaning=dict(x=3))
        event["revisions"].append(copy)
        with self.assertRaisesRegex(ValueError, "lineage"):
            audit.revision_witnesses([event])
