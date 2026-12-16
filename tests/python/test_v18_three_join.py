"""Finite algebra of original row positions, without environment or receipt inputs."""
from itertools import product
import unittest

from tests.bench.v14_program_process import checked_three_join_routes, three_join_output_digest, three_join_paths


class ThreeJoinPaths(unittest.TestCase):
    def test_output_commitment(self):
        table = dict(columns=[["Integer","before"]], rows=[dict(values=[2],witness="b"),dict(values=[10],witness="a")],
                     enumerated=True, domain_complete=True, witnesses_complete=True, completion_ref="c")
        output = three_join_output_digest(table)
        self.assertEqual(output, "a655c3219d85eee8ac6b9c3c4630b8d0b324058c2fba868e848a3482b97e39be")
        table["rows"].reverse()
        self.assertEqual(output, three_join_output_digest(table))
        self.assertNotEqual(output, three_join_output_digest(dict(table, completion_ref="d")))
        table["rows"][0]["witness"] = "b"
        self.assertNotEqual(output, three_join_output_digest(table))

    def test_route_constraints(self):
        # A comparison executes both arms. A reuse executes just the selected arm.
        sizes = (36, 1, 5, 3)
        for paired, backend in product((True, False), ("binary","galley")):
            contracted = paired or backend == "galley"
            binary = ["galley","index"] if paired or backend == "binary" else []
            outputs = dict(direct=dict(sha256="a"),alternative=dict(sha256="a")) if paired else None
            plan = dict(ordinal=1 if paired else 3,paired=paired,binary=binary,operands=outputs,output="a")
            checked_three_join_routes(plan, backend, sizes, contracted, "a")
            if paired:
                small = dict(plan, binary=["index", "index"])
                checked_three_join_routes(small, backend, sizes, contracted, "a", "exact-row-pairs/v2")
                with self.assertRaises(ValueError):
                    checked_three_join_routes(plan, backend, sizes, contracted, "a", "exact-row-pairs/v2")
                with self.assertRaises(ValueError):
                    checked_three_join_routes(small, backend, sizes, contracted, "a")
            for invalid in (dict(plan, ordinal=0), dict(plan, binary=["index"]), dict(plan, output="b")):
                with self.assertRaises(ValueError):
                    checked_three_join_routes(invalid, backend, sizes, contracted, "a")
            with self.assertRaises(ValueError):
                checked_three_join_routes(plan, backend, sizes, not contracted, "a")
            if paired:
                with self.assertRaises(ValueError):
                    checked_three_join_routes(dict(plan,binary=["index","index"]), backend, sizes, contracted, "a")
                outputs["direct" if backend=="binary" else "alternative"]["sha256"]="b"
                with self.assertRaises(ValueError):
                    checked_three_join_routes(plan, backend, sizes, contracted, "a")

    def test_projected_origins(self):
        domain = list(product(range(2), repeat=2))
        inner = dict(shared=[(1, 0)], output=[0, 3], distinct=[])
        for mask, bridge, trim in product(range(16), range(2), (False, True)):
            b = [row for i, row in enumerate(domain) if mask & (1 << i)]
            c = [(0, 1), (1, 1), (0, 0)]
            outer = dict(shared=[(bridge, 0)], output=[0, 3], distinct=[(0, 1)] if trim else [])
            size, triples, groups, matched = three_join_paths((domain, b, c), inner, outer)
            expected = []
            projected = set()
            for (i, left), (j, center), (k, right) in product(enumerate(domain,1), enumerate(b,1), enumerate(c,1)):
                p = left[0], center[1]
                if left[1] != center[0] or p[bridge] != right[0]:
                    continue
                expected.append([i,j,k])
                if not trim or p[0] != p[1]:
                    projected.add(((p[0],right[1]),i,j,k))
            self.assertEqual(size, 2*len(b))
            self.assertEqual(triples, expected)
            self.assertEqual(projected, {(out,i,j,k) for out,paths in matched.items()
                                         for p,k in paths for i,j in groups[p]})

    def test_rejects_oversized_materialization(self):
        values = [(i,0) for i in range(65)]
        plan = dict(shared=[(1,1)], output=[0,1], distinct=[])
        with self.assertRaisesRegex(ValueError, "budget"):
            three_join_paths((values, values, [(0,0)]), plan, plan)
