"""Independent proof-column decoding and witness closure validation."""
from copy import deepcopy
import json
import unittest

from scripts.v18_numeric_dispatch import DispatchGraph
from tests.bench.v14_numeric_process import check_guard_witness_closure, digest


def view(rows):
    schema = [["type", name] for name in ("String", "Int64", "Tuple", "NamedTuple")]
    graph = dict(root=["ref", 1], types="types", pages=["page"], nodes=len(rows), page_size=128)
    reader = DispatchGraph(graph, lambda _: json.dumps(schema).encode())
    reader.pages[0] = rows
    return reader


class SharedProof(unittest.TestCase):
    def test_proof_column_types(self):
        rows = [["proof_column", 4, [["ref", 2]]],
                ["named", ["source", "columns"], ["event", ["ref", 3]]],
                ["proof_column", 2, [1]],
                ["proof_column", 3, [["ref", 5]]],
                ["tuple", ["literal", 0]],
                ["proof_column", 1, ["event"]]]
        data = view(rows)
        self.assertEqual(data.value(data.root), [dict(source="event", columns=[1])])
        self.assertEqual(data.value(["ref", 4]), [["literal", 0]])
        self.assertEqual(data.value(["ref", 6]), ["event"])
        for pos, replacement in ((2, ["proof_column", 2, [True]]), (2, ["tuple", [1]]),
                                 (1, ["named", ["source", "columns"], [3, ["ref", 3]]]),
                                 (0, ["proof_column", 3, [["ref", 2]]])):
            broken = deepcopy(rows)
            broken[pos] = replacement
            with self.assertRaises(ValueError):
                view(broken).value(data.root)

    def test_complete_rejected_and_alternative_witnesses(self):
        dag = {}

        def node(source, *parents):
            record = dict(kind="or" if parents else "atom", event_reads=[source], parents=sorted(parents))
            ref = "witness-" + digest(record)
            dag[ref] = record
            return ref

        first, second, unknown = node("a"), node("b"), node("u")
        root, failure = node("ok", first, second), node("counter", second)
        proposal = dict(counterexample=dict(index=1, witness=failure), unknown=dict(index=1, witness=unknown))
        packet = dict(candidates=[{}], comparison=[dict(witnesses=[root], dag=dag)],
                      guard_generation=dict(proposals=[proposal]),
                      witness_closure=dict(version=1, offered=7, retained=5))
        check_guard_witness_closure(packet)
        for ref in list(dag):
            with self.subTest(removed=ref):
                saved = dag.pop(ref)
                with self.assertRaises(ValueError):
                    check_guard_witness_closure(packet)
                dag[ref] = saved
        extra = node("unused")
        with self.assertRaises(ValueError):
            check_guard_witness_closure(packet)
        dag.pop(extra)
        dag[first]["event_reads"][0] = "other"
        with self.assertRaises(ValueError):
            check_guard_witness_closure(packet)
        # Historical packets predate this format and keep full evaluation tables.
        packet.pop("witness_closure")
        check_guard_witness_closure(packet)
