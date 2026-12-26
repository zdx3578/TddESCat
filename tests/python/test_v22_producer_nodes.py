"""The checker sees topology and live receipt hashes, never producer internals."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v21_reuse_analysis import audit_reuse
from scripts.v22_producer_nodes import check_nodes, expand_table
from tddesc_tools.reuse_analysis import inspect_reuse


class NodeTests(TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        (self.root / "learning").mkdir()
        self.f = self.root / "learning/execution.jsonl"
        self.group = dict(scopes=4, requests=18, first=6, same=10, eligible=8, reused=4, compared=2, declined=2,
                          unlicensed=2, unbound=2, invalidations=2, executions=14,
                          largest=dict(scope=1, source=2, last_use=5, uses=3))
        self.a = dict(generation="j", command="c", before="e", sequence=1, stage="startup", counters={},
                      reuse_nodes_version=1, reuse_version=1, reuse={}, reuse_nodes={})
        self.proof = dict(patterns=[[0, 0, 9, 6, 8, 7, 1, -1, 0, 4]], runs=[[1, 2]],
                          native=[[2, 9, 3, 2, 1, 1, 1, 1, 1, 2, 5, 3, 3]])
        self.b = dict(self.a, sequence=2, stage="programs", reuse_nodes={"method_cover": self.proof},
                      reuse={"method_cover": self.group})
        self.log = [dict(kind="start", reuse_version=1),
                    dict(kind="reuse_analysis", **inspect_reuse(self.a, self.b)[0])]

    def audit(self, witness=True):
        self.f.write_text("".join(json.dumps(r) + "\n" for r in (self.a, self.b)))
        return audit_reuse(self.root, self.log, True, node_witness=witness)

    def test_consumers_are_disjoint_even_with_identical_shapes(self):
        report = self.audit()
        self.assertEqual(report["consumer_graphs"]["method_cover"],
                         dict(tables=2, nodes=6, repeated_nodes=6, consumers=16, shared_uses=4, physical=14, unknown=2))
        self.assertIsNone(report["saved_ns"])
        self.assertRaises(ValueError, self.audit, False)
        self.b.pop("reuse_nodes")
        self.assertRaises(ValueError, self.audit)
        self.assertRaises(ValueError, inspect_reuse, self.a, self.b)

    def test_malformed_scope_and_binding(self):
        for bad in ([4], [0, 8], [0, 4, 8], [0, -1, 4], [0, -2], [-1], [False], [1, 4]):
            self.assertRaises(ValueError, expand_table, bad)
        for broken in (dict(runs=[[1, 1], [1, 1]]), dict(runs=[[1, 1]]), dict(runs=[[2, 1]]),
                       dict(native=None), dict(patterns=[[0], [0]]), dict(runs=[[1, True]])):
            self.assertRaises(ValueError, check_nodes, dict(self.proof, **broken), self.group)
        false_claim = deepcopy(self.proof)
        false_claim["native"][0][-1] = 2
        self.assertRaises(ValueError, check_nodes, false_claim, self.group)

    def test_order_bound_after_report_even_when_totals_match(self):
        self.proof["patterns"][0][2:4] = [6, 9]
        check_nodes(self.proof, self.group)
        self.assertRaises(ValueError, self.audit)
