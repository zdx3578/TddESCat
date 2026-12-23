from copy import deepcopy
from itertools import product
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_invention import digest
from scripts.v21_generator_edits import (
    assessment, compare, oracle, patch, priority, reconstruct, unpack, verify_derivation, verify_example,
)


def graph(*nodes):
    body = dict(version=1, nodes=list(nodes))
    return dict(**body, definition=digest(body))


def op(name, kind, args, value=0):
    return dict(op=name, sort=kind, args=args, value=value)


class ReadGeneratorEdits(unittest.TestCase):
    def test_typed_rewiring_and_ancestry(self):
        first = op("input", "residual", [])
        pivot = op("pivot", "ports", [1])
        exit_node = op("expand", "children", [2])
        old = graph(first, pivot, exit_node)
        edge = [op("bind", "pair", [1, 2], 6), op("test", "bits", [3], 1),
                op("rewrite", "ports", [2, 3, 4])]
        exit2 = op("expand", "children", [5])
        new = graph(first, pivot, *edge, exit2)
        item = dict(parent=old["definition"], child=new["definition"], entry=1, boundary=2,
                    removed=exit_node, inserted=edge, exit=exit2)
        self.assertEqual(patch(old, item, new), (6, (1,)))
        for edit in (dict(entry=2), dict(boundary=1), dict(inserted=edge[:-1]), dict(child="missing")):
            with self.assertRaises(ValueError):
                patch(old, {**item, **edit}, new)
        for node in (op("input", "roles", []), op("rewrite", "ports", [2, 3]), op("bind", "pair", [2], 1),
                     op("publish", "children", [2])):
            with self.assertRaises(ValueError):
                unpack(graph(first, pivot, node))
        with self.assertRaises(ValueError):
            unpack(graph(first, pivot))
        with self.assertRaises(ValueError):
            unpack({**new, "definition": old["definition"]})
        q = dict(rows=[[1, 2, 3], [1, 3]], resources=[[], [], []], costs=[1, 1, 1], prices=[])
        before, after = reconstruct(q, unpack(old)), reconstruct(q, unpack(new))
        self.assertEqual(compare(before, after), dict(complete=True, first=1, states=1, extensions=1))
        body = dict(parent=new["definition"], q=q, order=1, root="a", trace=after, limit=100)
        verify_example(new, dict(**body, id=digest(body)))
        after["forks"][0]["proof"][0]["bound"] += 1
        with self.assertRaises(ValueError):
            verify_example(new, dict(**body, id=digest(body)))

    def test_budget_and_all_shared_columns(self):
        rules = [(i, ()) for i in range(1, 8)]
        for rows in ([[1, 2], [2, 3]], [[1, 2, 3], [1, 2, 4], [2, 3, 4]]):
            for cost in product(range(3), repeat=4):
                q = dict(rows=rows, resources=[[1], [2], [1, 2], []], costs=list(cost), prices=[3, 1])
                expected = min(priority(q, chosen) for bits in product([0, 1], repeat=4)
                               if all(any(bits[i-1] for i in row) for row in rows)
                               for chosen in [[i+1 for i in range(4) if bits[i]]])
                self.assertEqual(oracle(q), list(expected[2]))
                self.assertEqual(reconstruct(q, rules)["selected"], list(expected[2]))
                self.assertEqual(reconstruct(q, rules, 1)["status"], "work_limit")
                both = [(-6, (9,)), *rules, (-4, ()), (-1, (15,))]
                self.assertEqual(reconstruct(q, both)["selected"], list(expected[2]))

    def test_terminal_rewrites_need_global_bounds(self):
        q = dict(rows=[[1, 2], [1, 3]], costs=[3, 0, 0], resources=[[], [1], [1]], prices=[2])
        outcome = reconstruct(q, [(-6, (9,))])
        self.assertEqual(outcome["selected"], [2, 3])
        self.assertGreater(outcome["refused"], 0)
        covered = {**q, "costs": [2, 0, 0]}
        stopped = reconstruct(covered, [(-4, ())], 1)
        self.assertEqual(stopped["selected"], [1])
        self.assertEqual(stopped["forks"][0]["conclusion"],
                         dict(port=1, rule=1, alternatives=2, covered=2, charge=2))

    @unittest.skipUnless(os.environ.get("TDDE_CONCLUSION"), "Requires actual self-editing traces")
    def test_learned_child_finds_its_own_return(self):
        material = json.loads(Path(os.environ["TDDE_CONCLUSION"]).read_bytes())
        parent = material["learned"]["child"]
        result = material["second"]
        verify_derivation(material["parent"], material["learned"], material["train"])
        verify_derivation(parent, result, material["fresh"])
        expected = assessment(unpack(result["child"]), material["held"])
        self.assertEqual(material["grant"]["proof"], expected)
        self.assertEqual(material["grant"]["grant"]["prior"], material["first"]["grant"]["definition"])
        for mutate in (lambda v: v["work"]["selection"]["obligations"].clear(),
                       lambda v: v["proposal"]["selection"]["attempt"].update(removed=0),
                       lambda v: v["proposal"]["edit"]["history"][0].update(plan="forged"),
                       lambda v: v["child"]["nodes"][-2].update(op="rewrite"),
                       lambda v: v["comparison"]["changes"][0]["challenger"]["forks"][0]["conclusion"].update(charge=7)):
            bad = deepcopy(result)
            mutate(bad)
            bad["proposal"]["definition"] = digest({k: v for k, v in bad["proposal"].items() if k != "definition"})
            with self.assertRaises(ValueError):
                verify_derivation(parent, bad, material["fresh"])

    def test_forged_obligations(self):
        q = dict(rows=[[1]], resources=[[]], costs=[1], prices=[])
        for bad in (dict(rows=[[True]]), dict(costs=[True]), dict(rows=[[]]), dict(resources=[[1]]),
                    dict(costs=[1 << 63]), dict(rows=[[1, 1]])):
            with self.assertRaises(ValueError):
                oracle({**q, **bad})


if __name__ == "__main__":
    unittest.main()
