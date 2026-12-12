"""Finite algebra of original row positions, without environment or receipt inputs."""
from itertools import product
import unittest

from tests.bench.v14_program_process import three_join_paths


class ThreeJoinPaths(unittest.TestCase):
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
